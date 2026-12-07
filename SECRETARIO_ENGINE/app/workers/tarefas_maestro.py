"""Tarefas do Maestro (Fluxo B do FLUXO.md: "P1 de projeto", plano aprovado uma vez).

`maestro_planejar` (P1): o Maestro lê o Vault e devolve um plano. O Python valida e cria um pedido
    `maestro_executar` filho com o plano EXATO no payload.
`maestro_executar` (P2): por ser P2, o motor pede a sua aprovação mostrando o plano (a aprovação fica
    presa ao hash desse conteúdo). Aprovado: cada tarefa vira um pedido `claude_local` (Haiku) filho,
    com permissões dadas pelo Python ao classificar. No fim, o Maestro revisa o conteúdo real que o
    Python leu, e o Python confere as provas de todos os filhos.
Recuperação: criar filhos usa chave de idempotência (nunca duplica); a revisão só repete se o
    programa cair no meio dela (é só uma leitura do modelo, sem efeito fora).
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.agents.maestro import Maestro, Plano
from app.core.contracts import TERMINAIS, Evidence, Status, TaskRequest, TaskType
from app.workers.executor import Contexto

LIMITE_CONTEUDO = 6000
LIMITE_TEXTO_FINAL = 3500  # cabe numa mensagem do Telegram e no chat do painel


class _PayloadPlanejar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pedido: str = Field(min_length=3, max_length=8000)


class _PayloadExecutar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pedido: str = Field(min_length=3, max_length=8000)
    plano: Plano


def _passo(andamento, rid: str, texto: str, **kw) -> None:
    """Etapa 4 da planta: o passo vai para o diário de andamento (painel) e, com Telegram, vira aviso."""
    if andamento is not None:
        andamento.registrar(rid, texto, **kw)


class TarefaPlanejar:
    def __init__(self, maestro: Maestro, andamento=None):
        self.maestro = maestro
        self.andamento = andamento

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = _PayloadPlanejar.model_validate(req.payload)
        _passo(self.andamento, req.request_id, f"🧠 Maestro: comecei a montar o plano de \"{p.pedido[:80]}\".",
               titulo=f"Plano: {p.pedido[:120]}")

        def planejar() -> dict:
            plano, info = self.maestro.planejar(p.pedido)
            return {"plano": plano.model_dump(mode="json"), "info": info}

        feito = ctx.diario.passo("plano", planejar, verificar=lambda: None)  # repetir o plano é inofensivo
        plano = Plano.model_validate(feito["plano"])

        def criar_execucao() -> str:
            filho = ctx.estado.criar(TaskType.MAESTRO_EXECUTAR, {"pedido": p.pedido, "plano": feito["plano"]},
                                     origem="maestro", quando=ctx.relogio(), parent_id=req.request_id,
                                     chave_idempotencia=f"{req.request_id}:execucao")
            return filho.request_id

        execucao = ctx.diario.passo("criar_execucao", criar_execucao, verificar=criar_execucao)
        n = len(plano.tarefas)
        _passo(self.andamento, req.request_id, f"📋 Plano pronto ({n} tarefa(s)). Esperando o seu OK.", fim=True,
               avisar=False)  # o pedido de aprovação já chega com o plano
        return {"message": f"Plano pronto ({n} tarefa(s)). Para executar, aprove o pedido {execucao}",
                "plano": feito["plano"], "maestro": feito["info"], "execucao": execucao}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        try:
            Plano.model_validate(resultado.get("plano"))
            filho = ctx.estado.carregar(resultado["execucao"])
            ok = filho.parent_id == req.request_id and filho.task_type is TaskType.MAESTRO_EXECUTAR
        except Exception as e:  # noqa: BLE001
            return Evidence(verified=False, verification_method="plano_validado_pelo_python",
                            details={"erro": str(e)[:300]})
        return Evidence(verified=ok, verification_method="plano_validado_pelo_python",
                        details={"execucao": resultado["execucao"], "tarefas": len(resultado["plano"]["tarefas"])})


class TarefaExecutarPlano:
    """`rodar_filho(request_id)` leva um filho até o fim (é o orquestrador; ligado em motor.montar)."""

    def __init__(self, maestro: Maestro, rodar_filho: Optional[Callable[[str], TaskRequest]] = None,
                 andamento=None):
        self.maestro = maestro
        self.rodar_filho = rodar_filho
        self.andamento = andamento

    def _pasta_filho(self, ctx: Contexto, rid: str):
        return ctx.pasta_trabalho / "claude" / rid

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        if self.rodar_filho is None:
            raise RuntimeError("executor de filhos não ligado")
        p = _PayloadExecutar.model_validate(req.payload)
        entregas, filhos = [], []
        n = len(p.plano.tarefas)
        rid_pai = req.request_id
        _passo(self.andamento, rid_pai, f"▶️ Maestro: comecei \"{p.pedido[:80]}\" ({n} tarefa(s)).",
               titulo=f"Execução: {p.pedido[:120]}")
        for i, t in enumerate(p.plano.tarefas):
            _passo(self.andamento, rid_pai, f"⏳ Tarefa {i + 1} de {n}: {t.instrucao[:120]}", avisar=n > 1)
            def criar(i=i, t=t) -> str:
                payload = {"instrucao": t.instrucao, "modelo": "haiku", "arquivo_esperado": t.arquivo_esperado}
                if t.conteudo_esperado:
                    payload["conteudo_esperado"] = t.conteudo_esperado
                return ctx.estado.criar(TaskType.CLAUDE_LOCAL, payload, origem="maestro", quando=ctx.relogio(),
                                        parent_id=req.request_id,
                                        chave_idempotencia=f"{req.request_id}:filho:{i}").request_id

            rid = ctx.diario.passo(f"filho_{i}", criar, verificar=criar)
            filho = self.rodar_filho(rid)
            filhos.append(rid)
            entregas.append(self._entrega(ctx, filho, t.arquivo_esperado))
            if filho.status is not Status.COMPLETED:
                _passo(self.andamento, rid_pai, f"⚠️ Tarefa {i + 1} de {n} não terminou ({filho.status.value}).")

        def revisar() -> dict:
            rev, info = self.maestro.revisar(p.pedido, p.plano, entregas, ctx.pasta_trabalho / "claude" / req.request_id)
            return {"revisao": rev.model_dump(mode="json"), "info": info}

        _passo(self.andamento, rid_pai, "🔎 Maestro: revisando o que foi feito.", avisar=False)
        feito = ctx.diario.passo("revisao", revisar, verificar=lambda: None)
        rev = feito["revisao"]
        _passo(self.andamento, rid_pai, "🏁 Maestro: terminei. " + ("Revisão aprovada." if rev.get("aprovado")
               else "A revisão apontou problema."), fim=True, avisar=False)  # o resultado chega logo depois
        # o que foi produzido vai junto na resposta final (antes só ia o comentário da revisão)
        texto = "\n\n".join(e["conteudo"].strip() for e in entregas if e.get("conteudo", "").strip())
        return {"message": rev["comentario"][:300] or ("aprovado" if rev["aprovado"] else "reprovado"),
                "texto": texto[:LIMITE_TEXTO_FINAL], "filhos": filhos, "revisao": rev, "maestro": feito["info"],
                "entregas": [{k: v for k, v in e.items() if k != "conteudo"} for e in entregas]}

    def _entrega(self, ctx: Contexto, filho: TaskRequest, arquivo: str) -> dict:
        arq = self._pasta_filho(ctx, filho.request_id) / arquivo
        conteudo = arq.read_text(encoding="utf-8", errors="replace")[:LIMITE_CONTEUDO] if arq.is_file() else ""
        prova = filho.evidence.verification_method if filho.evidence and filho.evidence.verified else None
        return {"request_id": filho.request_id, "status": filho.status.value, "prova": prova,
                "arquivo": str(arq), "conteudo": conteudo}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        problemas = []
        for rid in resultado.get("filhos", []):
            f = ctx.estado.carregar(rid)
            if f.status is not Status.COMPLETED or not (f.evidence and f.evidence.verified):
                problemas.append(f"{rid}: {f.status.value}")
        rev = resultado.get("revisao") or {}
        if not rev.get("aprovado"):
            problemas.append(f"o Maestro não aprovou: {str(rev.get('comentario', ''))[:300]}")
        return Evidence(verified=not problemas and bool(resultado.get("filhos")),
                        verification_method="filhos_conferidos_pelo_python_e_revisao_do_maestro",
                        details={"filhos": resultado.get("filhos", []), "problemas": problemas})


def fazer_rodar_filho(orquestrador) -> Callable[[str], TaskRequest]:
    """Leva um filho adiante dentro da execução do pai (um só processo: sem disputa).
    Filho que pede ajuda (AWAITING_APPROVAL) ou falha devolve como está; o pai registra."""
    def rodar(rid: str) -> TaskRequest:
        for _ in range(20):
            filho = orquestrador.estado.carregar(rid)
            if filho.status in TERMINAIS or filho.status is Status.AWAITING_APPROVAL:
                return filho
            if filho.status is Status.QUEUED:
                orquestrador.executor.rodar(filho)
            elif filho.status in (Status.RUNNING, Status.VERIFYING):
                return filho  # outro passo está com ele (não deveria acontecer num processo só)
            else:
                orquestrador.avancar(filho)
        return orquestrador.estado.carregar(rid)
    return rodar
