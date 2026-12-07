"""F3: mãos locais. O servidor da nuvem deixa trabalho numa fila; o PC do usuário (app Windows) busca a cada 15 s.
A nuvem NUNCA chama o PC.

Quem recebe trabalho: o PC tem que ser do `dono` do login, estar `permitido` (o botão no app) e o dono ser o admin
(ORQUESTRIA_ADMIN_ID) ou a chave geral `maos_locais_todos` estar ligada. Se qualquer uma falhar, o PC não recebe nada.

    motor ──criar_trabalho_pc──> trabalhos_pc ('aguardando')
    PC ──GET /v1/pcs/{id}/trabalho──> RPC pegar_trabalho_pc (um por vez; 'entregue') ──> PC faz
    PC ──POST …/resultado──> 'feito'/'falhou' + Central de Atividades + auditoria

Esta frente NÃO muda os módulos de PC: só deixa a fila pronta. Ação perigosa pede o OK no motor ANTES de virar
trabalho. Trabalho esperando há mais de 10 min = "Seu PC parece desligado" (um aviso por trabalho).
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, Response

from app.api.modelos_nuvem import PC, ConfigAdmin, NovoPC, PermissaoPC, ResultadoPC, TrabalhoPC

log = logging.getLogger("secretario.nuvem")

PAYLOAD_MAX = 16 * 1024
ESPERA_DESLIGADO = timedelta(minutes=10)
TITULO_DESLIGADO = "Seu PC parece desligado"
TEXTO_DESLIGADO = "O pedido espera na fila até o PC ligar."
CHAVE_GERAL = "maos_locais_todos"


class MaosErro(Exception):
    """Trabalho que não pode ir para o PC (sem PC habilitado, payload grande…). Frase curta, em português."""


class MaosLocais:
    def __init__(self, cliente, registros, admin_id: str, relogio: Callable[[], datetime]):
        self.cliente, self.registros = cliente, registros
        self.admin_id = (admin_id or "").strip().lower()
        self.relogio = relogio

    # ------------------------------------------------------------ regras
    def chave_geral(self) -> bool:
        linhas = self.cliente.selecionar("config_admin", {"chave": CHAVE_GERAL}, limite=1)
        return bool(linhas) and linhas[0].get("valor") is True

    def eh_admin(self, dono: str) -> bool:
        return bool(self.admin_id) and dono == self.admin_id

    def habilitado(self, pc: dict, chave_geral: Optional[bool] = None) -> bool:
        if not pc.get("permitido"):
            return False
        if self.eh_admin(str(pc["dono"])):
            return True
        return self.chave_geral() if chave_geral is None else chave_geral

    def pc_do_dono(self, dono: str, pc_id: str) -> Optional[dict]:
        try:
            uuid.UUID(pc_id)
        except ValueError:
            return None
        achados = self.cliente.selecionar("pcs", {"pc_id": pc_id, "dono": dono}, limite=1)
        return achados[0] if achados else None

    def como_pc(self, pc: dict) -> PC:
        return PC(pc_id=str(pc["pc_id"]), nome=pc["nome"], permitido=bool(pc.get("permitido")),
                  habilitado=self.habilitado(pc))

    # ------------------------------------------------------------ para o motor
    def criar_trabalho_pc(self, dono: str, espaco: str, request_id: Optional[str], tipo: str,
                          payload: dict[str, Any], pc_id: Optional[str] = None) -> int:
        """Põe um trabalho na fila do PC do `dono` (o indicado, ou o permitido visto por último). Devolve o id."""
        if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > PAYLOAD_MAX:
            raise MaosErro("o trabalho para o PC passou de 16 KB")
        if pc_id:
            pc = self.pc_do_dono(dono, pc_id)
            candidatos = [pc] if pc else []
        else:
            candidatos = self.cliente.selecionar("pcs", {"dono": dono, "permitido": True},
                                                 ordem="visto_em.desc.nullslast,criado_em.desc")
        geral = None if self.eh_admin(dono) else self.chave_geral()
        habilitados = [p for p in candidatos if self.habilitado(p, geral)]
        if not habilitados:
            raise MaosErro("você não tem PC habilitado para receber trabalho (permita no app do PC; se você não é o "
                           "administrador, ele precisa ligar as mãos locais para todos)")
        linha = self.cliente.inserir("trabalhos_pc", {
            "pc_id": str(habilitados[0]["pc_id"]), "dono": dono, "espaco": espaco, "request_id": request_id,
            "tipo": tipo, "payload": payload, "estado": "aguardando"})
        return int(linha[0]["id"])

    # ------------------------------------------------------------ PC desligado
    def rodada_pc_desligado(self, avisador=None) -> int:
        """Trabalho aguardando há mais de 10 min: avisa o dono uma vez por trabalho. Devolve quantos avisou."""
        limite = (self.relogio() - ESPERA_DESLIGADO).isoformat()
        parados = self.cliente.selecionar("trabalhos_pc", {"estado": "aguardando", "avisado_em": ("is", None),
                                                           "criado_em": ("lt", limite)}, limite=50)
        avisados = 0
        for t in parados:
            marcou = self.cliente.atualizar("trabalhos_pc", {"id": t["id"], "avisado_em": ("is", None)},
                                            {"avisado_em": self.relogio().isoformat()})
            if not marcou:
                continue  # outra cópia do servidor já avisou
            avisados += 1
            try:
                self.registros.operacao(t.get("request_id") or f"pc-{t['id']}", str(t["dono"]), str(t["espaco"]),
                                        "maos_locais", "andamento", f"{TITULO_DESLIGADO}; o pedido espera na fila.",
                                        {"trabalho": t["id"]})
            except Exception:  # noqa: BLE001 - anotar nunca derruba a rodada
                log.exception("mãos locais: falha ao anotar PC desligado")
            if avisador is not None:
                try:
                    avisador.avisar(str(t["dono"]), TITULO_DESLIGADO, TEXTO_DESLIGADO)
                except Exception as e:  # noqa: BLE001 - push fora não derruba a rodada
                    log.warning("mãos locais: aviso de PC desligado não saiu (%s)", type(e).__name__)
        return avisados


def maos_de(app) -> MaosLocais:
    return app.state.ctx.extras["maos"]


# ---------------------------------------------------------------- rotas
def rotas_maos(ctx) -> APIRouter:
    from app.api.nuvem import ApiErro, dono_logado
    maos = ctx.extras.setdefault("maos", MaosLocais(ctx.armazem.cliente, ctx.armazem.registros, ctx.admin_id,
                                                    ctx.relogio))
    r = APIRouter(prefix="/v1")
    nao_existe = ApiErro(404, "nao_existe", "Esse PC não existe.")

    def _pc(dono: str, pc_id: str) -> dict:
        pc = maos.pc_do_dono(dono, pc_id)
        if pc is None:
            raise nao_existe
        return pc

    def _auditar(dono: str, espaco: str, acao: str, alvo: str, detalhes: dict) -> None:
        maos.registros.auditoria(dono, espaco, f"usuario:{dono}", acao, alvo, detalhes)

    @r.post("/pcs", status_code=201, response_model=PC)
    def cadastrar(corpo: NovoPC, dono: str = Depends(dono_logado)):
        ctx.conferir_limite(dono)
        espaco = ctx.espaco_pessoal(dono)
        linha = ctx.armazem.cliente.inserir("pcs", {"pc_id": str(uuid.uuid4()), "dono": dono, "espaco": espaco,
                                                    "nome": corpo.nome.strip(), "permitido": False})[0]
        _auditar(dono, espaco, "maos_locais", f"pc:{linha['pc_id']}", {"cadastrou": corpo.nome.strip()})
        return maos.como_pc(linha)

    @r.put("/pcs/{pc_id}/permissao", response_model=PC)
    def permissao(pc_id: str, corpo: PermissaoPC, dono: str = Depends(dono_logado)):
        pc = _pc(dono, pc_id)
        mudou = ctx.armazem.cliente.atualizar("pcs", {"pc_id": pc_id, "dono": dono}, {"permitido": corpo.permitido})
        if not mudou:
            raise nao_existe
        _auditar(dono, str(pc["espaco"]), "maos_locais", f"pc:{pc_id}", {"permitido": corpo.permitido})
        return maos.como_pc(mudou[0])

    @r.get("/pcs/{pc_id}/trabalho", response_model=Optional[TrabalhoPC])
    def trabalho(pc_id: str, dono: str = Depends(dono_logado)):
        pc = _pc(dono, pc_id)
        if not maos.habilitado(pc):
            return None  # PC não habilitado não recebe nada (o app sabe pelo campo `habilitado`)
        dados = ctx.armazem.cliente.rpc("pegar_trabalho_pc", {"p_pc": pc_id, "p_dono": dono})
        return TrabalhoPC(**dados) if dados else None

    @r.post("/pcs/{pc_id}/trabalho/{trabalho_id}/resultado", status_code=204)
    def resultado(pc_id: str, trabalho_id: int, corpo: ResultadoPC, dono: str = Depends(dono_logado)):
        _pc(dono, pc_id)
        estado = "feito" if corpo.ok else "falhou"
        mudou = ctx.armazem.cliente.atualizar(
            "trabalhos_pc", {"id": trabalho_id, "pc_id": pc_id, "dono": dono, "estado": "entregue"},
            {"estado": estado, "resumo": corpo.resumo, "feito_em": ctx.relogio().isoformat()})
        if not mudou:
            raise ApiErro(404, "nao_existe", "Esse trabalho não existe ou já foi respondido.")
        t = mudou[0]
        op = t.get("request_id") or f"pc-{trabalho_id}"
        ctx.armazem.registros.operacao(op, dono, str(t["espaco"]), "maos_locais", "ok" if corpo.ok else "falhou",
                                       corpo.resumo[:300], {"tipo": t["tipo"], **corpo.detalhes})
        _auditar(dono, str(t["espaco"]), "maos_locais", f"trabalho:{trabalho_id}", {"estado": estado})
        return Response(status_code=204)

    def _so_admin(dono: str) -> None:
        if not maos.eh_admin(dono):
            raise ApiErro(403, "sem_permissao", "Só o administrador pode mexer nisso.")

    @r.get("/admin/config")
    def ver_config(dono: str = Depends(dono_logado)):
        _so_admin(dono)
        return ConfigAdmin(maos_locais_todos=maos.chave_geral()).model_dump()

    @r.put("/admin/config")
    def mudar_config(corpo: ConfigAdmin, dono: str = Depends(dono_logado)):
        _so_admin(dono)
        ctx.armazem.cliente.inserir("config_admin", {"chave": CHAVE_GERAL, "valor": corpo.maos_locais_todos},
                                    on_conflict="chave", mesclar=True)
        _auditar(dono, ctx.espaco_pessoal(dono), "config_admin", CHAVE_GERAL,
                 {"maos_locais_todos": corpo.maos_locais_todos})
        return ConfigAdmin(maos_locais_todos=corpo.maos_locais_todos).model_dump()

    return r


__all__ = ["MaosLocais", "MaosErro", "maos_de", "rotas_maos", "TITULO_DESLIGADO"]
