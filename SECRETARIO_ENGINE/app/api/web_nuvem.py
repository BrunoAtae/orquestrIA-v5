"""Versão web: a mesma conversa do app, aberta no navegador, servida pelo próprio servidor (sem hospedagem a mais).

Endereços (todos fora do contrato /v1, sem login próprio: quem entra é o Supabase, e cada /v1 confere o login):
- `GET /`            -> leva para /web
- `GET /web`         -> a página (Conversa, Aprovações e, só para o administrador, Saúde)
- `GET /web/app.js`  -> o código da página
- `GET /web/config`  -> endereço do Supabase e a chave PÚBLICA (anon). Nunca a chave de serviço.

Desliga com a variável ORQUESTRIA_WEB=desligado (por exemplo, se só o app for usado).
A senha vai do navegador direto para o Supabase; o servidor nunca a vê.
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

PASTA = Path(__file__).with_name("web")
DESLIGADO = {"desligado", "nao", "não", "0", "false", "off"}


def web_ligada(env) -> bool:
    return str(env.get("ORQUESTRIA_WEB", "ligado")).strip().lower() not in DESLIGADO


def origem(url: str) -> str:
    """Só o 'https://xxxx.supabase.co' (sem caminho), para a regra de segurança da página."""
    p = urlsplit((url or "").strip())
    if p.scheme not in ("https", "http") or not p.netloc:
        raise ValueError("SUPABASE_URL precisa começar com https://")
    return f"{p.scheme}://{p.netloc}"


def cabecalhos(supabase: str) -> dict:
    """O navegador só pode falar com este servidor e com o Supabase; nada de embutir a página em outro site."""
    csp = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
           f"connect-src 'self' {supabase}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    return {"Cache-Control": "no-store", "Content-Security-Policy": csp, "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}


def rotas_web(supabase_url: str, chave_publica: str):
    supabase = origem(supabase_url)
    cab = cabecalhos(supabase)
    pagina = (PASTA / "index.html").read_text(encoding="utf-8")
    codigo = (PASTA / "app.js").read_text(encoding="utf-8")
    config = {"supabase": supabase, "chave_publica": chave_publica}

    def fabrica(_ctx) -> APIRouter:
        r = APIRouter(include_in_schema=False)

        @r.get("/")
        def raiz():
            return RedirectResponse("/web", status_code=307)

        @r.get("/web")
        def web():
            return HTMLResponse(pagina, headers=cab)

        @r.get("/web/app.js")
        def web_js():
            return Response(codigo, media_type="application/javascript; charset=utf-8", headers=cab)

        @r.get("/web/config")
        def web_config():
            return JSONResponse(config, headers=cab)

        return r

    return fabrica
