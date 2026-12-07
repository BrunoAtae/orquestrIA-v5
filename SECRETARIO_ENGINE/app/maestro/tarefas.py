"""Tarefas do Maestro em equipe (F6, Tarefas 3, 7 e 8). Os tipos são os de sempre: `maestro_planejar` (P1) e
`maestro_executar` (P2, o OK preso ao hash do plano). O significado de P0/P1/P2 não muda (regra 11).

Planejar: planeja pelo Gateway → estima pela fórmula → `gateway.estimar_maestro` (% da cota).
  Cabe: cria o `maestro_executar` com o plano e a %. Não cabe: NÃO pede OK; oferece a versão simples ou esperar.
Executar: a equipe roda; o resultado guarda as entregas; parou por cota ou faltou parte → falha com o parcial.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest, TaskType
from app.gateway import Gateway, GatewayErro
from app.maestro.equipe import Equipe, PlanoInvalido, Quem
from app.maestro.estimativa import ParametrosEstimativa, estimar
from app.maestro.plano import PlanoEquipe, hash_plano
from app.workers.executor import Contexto

log = logging.getLogger("secretario.maestro")
LIMITE_TEXTO_FINAL = 3500
ESPACO_PADRAO_PC = "00000000-0000-4000-8000-000000000000"  # o PC do dono não tem espaço no banco (modo arquivos)


class _PayloadPlanejar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pedido: str = Field(min_length=3, max_length=8000)
    simples_de: Optional[str] = Field(default=None, pattern=r"^REQ-\d{8}-\d{4,}$")  # usar a versão simples daquele plano


class _PayloadExecutar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pedido: str = Field(min_length=3, max_length=8000)
    plano: PlanoEquipe
    dono: str
    espaco: str
    custo_pct: int = Field(ge=0)


def _quem(req: TaskRequest, dono_padrao: Optional[str]) -> Quem:
    ctx = req.context
    dono = getattr(ctx, "dono", None) or dono_padrao
    espaco = getattr(ctx, "espaco", None) or ESPACO_PADRAO_PC
    if not dono:
        raise RuntimeError("O Maestro em equipe precisa saber de quem é o pedido (dono). No PC: ORQUESTRIA_ADMIN_ID.")
    return Quem(dono=str(dono).lower(), espaco=str(espaco).lower(), op_id=req.request_id)


def dono_do(req: TaskRequest) -> dict[str, str]:
    """Na nuvem, o filho herda o dono e o espaço do pai (o Supabase recusa pedido sem dono). No PC: nada muda."""
    ctx = req.context
    if getattr(ctx, "dono", None) and getattr(ctx, "espaco", None):
        return {"dono": ctx.dono, "espaco": ctx.espaco}
    return {}


def texto_do_plano(plano: PlanoEquipe, custo_pct: int) -> str:
    linhas = [plano.resumo, ""]
    linhas += [f"{p.indice + 1}. {p.briefing.splitlines()[0][:160]}" for p in plano.partes]
    pc = [p for p in plano.partes if p.tipo == "pc"]
    if pc:
        linhas += ["", "No seu PC, será feito:"] + [f"• {p.briefing[:200]}" for p in pc]
    linhas += ["", f"Deve usar ~{custo_pct}% da sua cota do mês."]
    return "\n".join(linhas)


class TarefaPlanejarEquipe:
    def __init__(self, equipe: Equipe, gateway: Gateway, parametros: ParametrosEstimativa,
                 dono_padrao: Optional[str] = None, andamento=None,
                 contexto: Optional[Callable[[str, str, str], str]] = None):
        self.equipe, self.gateway, self.parametros = equipe, gateway, parametros
        self.dono_padrao = dono_padrao
        self.andamento = andamento
        self.contexto = contexto  # F8 na nuvem: MemoriaNuvem.contexto(dono, espaco, pedido) → texto (dado, não ordem)

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = _PayloadPlanejar.model_validate(req.payload)
        quem = _quem(req, self.dono_padrao)

        def planejar() -> dict:
            if p.simples_de:  # o usuário escolheu a versão simples de um plano que não coube (ainda pede OK)
                antigo = ctx.estado.carregar(p.simples_de)
                if (antigo.task_type is not TaskType.MAESTRO_PLANEJAR or not antigo.result
                        or not antigo.result.get("plano_simples")
                        or (_quem(antigo, self.dono_padrao).dono != quem.dono)):
                    raise RuntimeError(f"Não achei uma versão simples no pedido {p.simples_de}.")
                return antigo.result["plano_simples"]
            memoria = self.contexto(quem.dono, quem.espaco, p.pedido) if self.contexto is not None else ""
            return self.equipe.planejar(p.pedido, quem, contexto=memoria).model_dump(mode="json")
        try:
            plano = PlanoEquipe.model_validate(ctx.diario.passo("plano", planejar, verificar=lambda: None))
        except GatewayErro as e:
            raise RuntimeError(e.frase) from None
        except PlanoInvalido as e:
            raise RuntimeError(str(e)) from None
        est = self.gateway.estimar_maestro(quem.dono, estimar(plano, self.parametros))
        simples = plano.simples()
        est_simples = self.gateway.estimar_maestro(quem.dono, estimar(simples, self.parametros)) if simples else None
        resumo = {"resumo": plano.resumo, "passos": [x.briefing.splitlines()[0][:160] for x in plano.partes]}
        if not est.cabe:
            opcoes = []
            if est_simples is not None and est_simples.cabe:
                opcoes.append(f"Fazer a versão mais simples (~{est_simples.custo_pct}% da cota): "
                              f"/maestro simples {req.request_id}")
            opcoes.append("Esperar o próximo mês, quando a cota volta.")
            return {"message": (f"Este trabalho deve usar ~{est.custo_pct}% da sua cota, e não cabe no que sobrou "
                                "este mês.\n" + "\n".join(f"• {o}" for o in opcoes)),
                    "plano": resumo, "cota": {"custo_pct": est.custo_pct, "cabe": False, "opcoes": opcoes},
                    "plano_completo": plano.model_dump(mode="json"),
                    "plano_simples": simples.model_dump(mode="json") if simples else None, "execucao": None}

        def criar_execucao() -> str:
            return ctx.estado.criar(TaskType.MAESTRO_EXECUTAR, {
                "pedido": p.pedido, "plano": plano.model_dump(mode="json"), "dono": quem.dono, "espaco": quem.espaco,
                "custo_pct": est.custo_pct}, origem="maestro", quando=ctx.relogio(), parent_id=req.request_id,
                chave_idempotencia=f"{req.request_id}:execucao", **dono_do(req)).request_id
        execucao = ctx.diario.passo("criar_execucao", criar_execucao, verificar=criar_execucao)
        return {"message": texto_do_plano(plano, est.custo_pct) + f"\n\nPara executar, aprove o pedido {execucao}.",
                "plano": resumo, "cota": {"custo_pct": est.custo_pct, "cabe": True, "opcoes": []},
                "plano_completo": plano.model_dump(mode="json"), "hash_plano": hash_plano(plano),
                "execucao": execucao}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        try:
            PlanoEquipe.model_validate(resultado.get("plano_completo"))
            if resultado.get("execucao") is None:  # não coube: a prova é a mensagem com as opções, sem pedido de OK
                ok = resultado.get("cota", {}).get("cabe") is False and bool(resultado.get("cota", {}).get("opcoes"))
                return Evidence(verified=ok, verification_method="plano_nao_cabe_na_cota_sem_pedido_de_ok")
            filho = ctx.estado.carregar(resultado["execucao"])
            ok = filho.parent_id == req.request_id and filho.task_type is TaskType.MAESTRO_EXECUTAR
            return Evidence(verified=ok, verification_method="plano_da_equipe_validado_pelo_python",
                            details={"execucao": resultado["execucao"]})
        except Exception as e:  # noqa: BLE001
            return Evidence(verified=False, verification_method="plano_da_equipe_validado_pelo_python",
                            details={"erro": str(e)[:300]})


class TarefaExecutarEquipe:
    def __init__(self, equipe: Equipe, registros: Any = None, andamento=None):
        self.equipe = equipe
        self.registros = registros  # F1: Registros.operacao(...); no PC, None
        self.andamento = andamento

    def _avisar(self, rid: str) -> Callable[[str], None]:
        def avisar(texto: str) -> None:
            if self.andamento is not None:
                self.andamento.registrar(rid, texto, avisar=False)
        return avisar

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = _PayloadExecutar.model_validate(req.payload)
        quem = Quem(dono=p.dono, espaco=p.espaco, op_id=req.request_id)
        inicio = ctx.relogio()
        r = self.equipe.executar(p.plano, quem, ctx.diario, ctx.deve_parar, self._avisar(req.request_id))
        segundos = int((ctx.relogio() - inicio).total_seconds())
        ok_n = sum(1 for x in r["partes"] if x["ok"])
        if r["parou_por_cota"]:
            msg = f"Parei porque a cota do mês acabou. Ficaram prontas {ok_n} de {len(r['partes'])} partes."
        elif r["parcial"]:
            msg = f"Não terminei tudo: ficaram prontas {ok_n} de {len(r['partes'])} partes."
        else:
            msg = f"Pronto. O Maestro terminou as {len(r['partes'])} partes, todas conferidas pelo revisor."
        texto = "\n\n".join(c.strip() for c in r["textos"].values() if c.strip())
        resultado = {"message": msg, "texto": texto[:LIMITE_TEXTO_FINAL], "entregas": r["entregas"],
                     "partes": r["partes"], "parcial": r["parcial"], "parou_por_cota": r["parou_por_cota"],
                     "custo_pct_estimado": p.custo_pct}
        if self.registros is not None:
            try:
                self.registros.operacao(req.request_id, quem.dono, quem.espaco, "maestro",
                                        "falhou" if r["parcial"] else "ok", msg[:300],
                                        {"etapas": ["plano", "execucao", "revisao", "entrega"],
                                         "agentes": min(self.equipe.max_agentes, len(r["partes"])),
                                         "partes": r["partes"], "tempo_s": segundos, "custo_pct": p.custo_pct})
            except Exception:  # noqa: BLE001 - o registro nunca derruba o trabalho
                log.exception("não consegui gravar a atividade do Maestro")
        return resultado

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        partes = resultado.get("partes") or []
        problemas = [f"parte {x['indice'] + 1}: {x['motivo']}" for x in partes if not x.get("ok")]
        ok = bool(partes) and not problemas and not resultado.get("parcial")
        return Evidence(verified=ok, verification_method="partes_revisadas_e_entregas_guardadas",
                        details={"entregas": resultado.get("entregas", []), "problemas": problemas[:10]})


__all__ = ["TarefaPlanejarEquipe", "TarefaExecutarEquipe", "texto_do_plano"]
