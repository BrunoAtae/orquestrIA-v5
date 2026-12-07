"""F7: rotas /v1/integracoes (conectar, retorno do navegador, listar, desconectar). Contrato: docs/api/CONTRATO.md.

- `POST /v1/integracoes/{provedor}/conectar` (login) → `{"url"}` para o app abrir no navegador.
- `GET /v1/integracoes/{provedor}/retorno` (SEM login: quem chega é o navegador) → página simples "Pronto!" ou
  "Não deu certo: <frase>". O dono vem do state assinado, nunca da URL.
- `GET /v1/integracoes` (login) → as conexões do próprio usuário (nada de token).
- `DELETE /v1/integracoes/{provedor}` (login) → revoga/apaga e audita.
"""
from __future__ import annotations

import html
import logging

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse

from app.api.nuvem import ApiErro, Ctx, dono_logado
from app.integrations.oauth_web import PROVEDORES, ConectorOAuth, OAuthErro

log = logging.getLogger("secretario.api_integracoes")

PAGINA = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>OrquestrIA</title>
<style>body{{font-family:system-ui,sans-serif;max-width:28rem;margin:4rem auto;padding:0 1rem;text-align:center}}
h1{{font-size:1.4rem}}</style></head><body><h1>{titulo}</h1><p>{texto}</p></body></html>"""


def _pagina(titulo: str, texto: str, status: int) -> HTMLResponse:
    return HTMLResponse(PAGINA.format(titulo=html.escape(titulo), texto=html.escape(texto)), status_code=status,
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def rotas_integracoes(conector: ConectorOAuth):
    def fabrica(ctx: Ctx) -> APIRouter:
        r = APIRouter(prefix="/v1/integracoes")

        def _provedor(provedor: str) -> str:
            if provedor not in PROVEDORES:
                raise ApiErro(404, "nao_existe", "Esse serviço não existe.")
            return provedor

        @r.get("")
        def listar(dono: str = Depends(dono_logado)):
            linhas = ctx.armazem.cliente.selecionar("conexoes", {"dono": dono}, ordem="provedor.asc")
            return [{"provedor": x["provedor"], "conta_exibicao": x.get("conta_exibicao"),
                     "escopos": list(x.get("escopos") or []), "conectado_em": str(x.get("conectado_em") or ""),
                     "situacao": x.get("situacao", "ok")} for x in linhas]

        @r.post("/{provedor}/conectar")
        def conectar(provedor: str, dono: str = Depends(dono_logado)):
            nome = _provedor(provedor)
            ctx.conferir_limite(dono)
            if not conector.ligado(nome):
                raise ApiErro(503, "integracao_desligada", f"O {PROVEDORES[nome].nome_bonito} ainda não foi "
                              "configurado no servidor. Avise o administrador.")
            try:
                return {"url": conector.url_conectar(dono, ctx.espaco_pessoal(dono), nome)}
            except OAuthErro as e:
                raise ApiErro(503, "integracao_desligada", str(e)) from None

        @r.get("/{provedor}/retorno", include_in_schema=False)
        def retorno(provedor: str, code: str = "", state: str = "", error: str = ""):
            if provedor not in PROVEDORES:
                return _pagina("Não deu certo", "Esse serviço não existe.", 404)
            if error:
                return _pagina("Não deu certo", "A conexão foi cancelada. Pode tentar de novo pelo app.", 400)
            try:
                dono = conector.retorno(provedor, code, state)
            except OAuthErro as e:
                return _pagina("Não deu certo", str(e), 400)
            except Exception:  # noqa: BLE001 - o navegador nunca vê detalhe técnico
                log.exception("erro no retorno do OAuth (%s)", provedor)
                return _pagina("Não deu certo", "Algo falhou do nosso lado. Tente de novo pelo app.", 500)
            try:
                ctx.armazem.registros.auditoria(dono, ctx.espaco_pessoal(dono), f"usuario:{dono}", "conectou",
                                                provedor)
            except Exception:  # noqa: BLE001 - a conexão já foi feita; a auditoria fora não desfaz
                log.exception("não consegui auditar a conexão")
            nome = PROVEDORES[provedor].nome_bonito
            return _pagina("Pronto!", f"Sua conta {nome} está conectada. Pode voltar ao app.", 200)

        @r.delete("/{provedor}", status_code=204)
        def desconectar(provedor: str, dono: str = Depends(dono_logado)):
            nome = _provedor(provedor)
            ctx.conferir_limite(dono)
            espaco = ctx.espaco_pessoal(dono)
            apagados = conector.desconectar(dono, espaco, nome)
            ctx.armazem.registros.auditoria(dono, espaco, f"usuario:{dono}", "desconectou", nome,
                                            {"segredos_apagados": apagados})
            return Response(status_code=204)

        return r
    return fabrica


__all__ = ["rotas_integracoes"]
