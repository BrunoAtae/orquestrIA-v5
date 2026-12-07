"""Rotas do aprendizado da noite (05/12/2026). Tudo preso ao dono do login; nada de dono/espaço na resposta.

- `GET  /v1/aprendizado?situacao=pendente`: as sugestões (presets e iniciativas) para a pessoa decidir.
- `POST /v1/aprendizado/{id}` `{"aprovar": true|false}`: decide. Preset aprovado passa a valer na hora.
- `POST /v1/aprendizado/{id}/parar`: desliga uma iniciativa que a pessoa tinha aprovado.
- `GET  /v1/aprendizado/perfil` e `DELETE /v1/aprendizado/perfil`: o que o sistema aprendeu do jeito da pessoa
  (transparência) e o "esquece isso" (some do contexto na hora; a próxima noite recomeça do zero).
- `GET  /v1/aprendizado/presets` e `DELETE /v1/aprendizado/presets/{id}`: os atalhos que valem e o desfazer.
- Só o ADMINISTRADOR: `GET /v1/aprendizado/licoes?situacao=pendente` e `POST /v1/aprendizado/licoes/{id}`
  `{"aprovar": bool}`: as lições do Maestro, compartilhadas entre todos (019). Quem não é admin recebe 403.
Cada decisão e cada "esquece" ficam na auditoria (sem o conteúdo).
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict

from app.api.nuvem import ApiErro, Ctx, dono_logado
from app.aprendizado.licoes import LicaoErro
from app.aprendizado.propostas import PropostaErro, decidir, listar, parar, perfil_de

SEM_TABELA = ("O aprendizado ainda não está pronto neste servidor (falta rodar o 018_aprendizado.sql no "
              "Supabase).")
STATUS = {"nao_encontrada": 404, "ja_decidida": 409, "invalida": 409, "situacao_invalida": 400}


class Decisao(BaseModel):
    model_config = ConfigDict(extra="forbid")
    aprovar: bool


def _auditar(ctx: Ctx, dono: str, acao: str, alvo: str) -> None:
    reg = getattr(ctx.armazem, "registros", None)
    if reg is None:
        return
    try:
        reg.auditoria(dono, ctx.espaco_pessoal(dono), "usuario", acao, alvo)
    except Exception:  # noqa: BLE001 - auditoria nunca derruba a rota
        pass


def rotas_aprendizado(ctx: Ctx) -> APIRouter:
    r = APIRouter(prefix="/v1/aprendizado")
    cliente = ctx.armazem.cliente

    def _banco(fazer):
        try:
            return fazer()
        except (PropostaErro, LicaoErro) as e:
            raise ApiErro(STATUS.get(e.codigo, 400), e.codigo, str(e)) from None
        except ApiErro:
            raise
        except Exception:  # noqa: BLE001 - tabela que não existe ou banco fora: frase clara
            raise ApiErro(503, "aprendizado_indisponivel", SEM_TABELA) from None

    @r.get("")
    def sugestoes(situacao: Literal["pendente", "aprovada", "recusada"] = "pendente",
                  dono: str = Depends(dono_logado)):
        return {"propostas": _banco(lambda: listar(cliente, dono, situacao))}

    @r.get("/perfil")
    def ver_perfil(dono: str = Depends(dono_logado)):
        return {"perfil": _banco(lambda: perfil_de(cliente, dono))}

    @r.delete("/perfil")
    def esquecer_perfil(dono: str = Depends(dono_logado)):
        apagados = _banco(lambda: cliente.apagar("perfil_aprendido", {"dono": dono}))
        _auditar(ctx, dono, "aprendizado_esquecer_perfil", "perfil")
        return {"apagado": bool(apagados)}

    @r.get("/presets")
    def presets(dono: str = Depends(dono_logado)):
        linhas = _banco(lambda: cliente.selecionar("presets", {"dono": dono}, ordem="id.desc", limite=200))
        return {"presets": [{"id": x["id"], "frase": x["gatilho"], "acao": x["task_type"],
                             "criado_em": x.get("criado_em")} for x in linhas]}

    @r.delete("/presets/{preset_id}")
    def tirar_preset(preset_id: int, dono: str = Depends(dono_logado)):
        apagados = _banco(lambda: cliente.apagar("presets", {"dono": dono, "id": int(preset_id)}))
        if not apagados:
            raise ApiErro(404, "nao_encontrado", "Não achei esse atalho.")
        _auditar(ctx, dono, "aprendizado_tirar_preset", f"preset {int(preset_id)}")
        return {"apagado": True}

    def _licoes(request: Request, dono: str):
        if not ctx.admin(dono):
            raise ApiErro(403, "sem_permissao", "Só o administrador pode ver isso.")
        licoes = getattr(getattr(request.app.state, "memoria", None), "licoes", None)
        if licoes is None:
            raise ApiErro(503, "licoes_desligadas", "As lições do Maestro precisam da memória ligada no servidor "
                                                    "(ORQUESTRIA_MEMORIA=ligada e o 019_licoes_maestro.sql).")
        return licoes

    @r.get("/licoes")
    def ver_licoes(request: Request, situacao: Literal["pendente", "aprovada", "recusada"] = "pendente",
                   dono: str = Depends(dono_logado)):
        licoes = _licoes(request, dono)
        return {"licoes": _banco(lambda: licoes.listar(situacao))}

    @r.post("/licoes/{licao_id}")
    def decidir_licao(licao_id: int, corpo: Decisao, request: Request, dono: str = Depends(dono_logado)):
        licoes = _licoes(request, dono)
        feito = _banco(lambda: licoes.decidir(licao_id, corpo.aprovar, ctx.relogio()))
        _auditar(ctx, dono, "licao_decidir", f"licao {feito['id']}: {feito['situacao']}")
        return feito

    @r.post("/{proposta_id}")
    def decidir_rota(proposta_id: int, corpo: Decisao, request: Request, dono: str = Depends(dono_logado)):
        feito = _banco(lambda: decidir(cliente, dono, proposta_id, corpo.aprovar, ctx.relogio()))
        _auditar(ctx, dono, "aprendizado_decidir", f"proposta {feito['id']}: {feito['situacao']}")
        return feito

    @r.post("/{proposta_id}/parar")
    def parar_rota(proposta_id: int, dono: str = Depends(dono_logado)):
        feito = _banco(lambda: parar(cliente, dono, proposta_id, ctx.relogio()))
        _auditar(ctx, dono, "aprendizado_parar_iniciativa", f"proposta {feito['id']}")
        return feito

    return r


__all__ = ["rotas_aprendizado"]
