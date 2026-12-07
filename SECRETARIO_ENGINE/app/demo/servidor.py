"""MODO DEMO: monta e liga o servidor de verdade (`app/servidor_nuvem.py`) com as peças falsas do demo.

    python main.py demo        (dentro do docker compose; ver compose.yaml e docs/DEMO.md)

É o MESMO `montar_nuvem` do Railway. Mudam só quatro peças, todas passadas por parâmetro:
- banco: o PostgREST local (TransporteDemo), com o passe de serviço assinado aqui (ORQUESTRIA_DEMO_JWT);
- login: LoginDemo (passes fixos `demo-alex` e `demo-renata`);
- Google: ConectorDemo (agenda e caixa de e-mail de exemplo);
- IA: nenhuma (sem Gateway). O Secretário responde pelas regras; o Maestro não sobe.

Travas: o ambiente do servidor é montado do zero aqui (nenhuma SUPABASE_*, ANTHROPIC_*, FIREBASE_* ou GOOGLE_* do
ambiente entra), e o endereço do PostgREST não pode ser um projeto do Supabase. Assim os passes públicos do demo
nunca valem num servidor de verdade, e o demo nunca escreve num banco de verdade.
"""
from __future__ import annotations

import logging
import os
import sys
import time
import urllib.parse
from pathlib import Path
from typing import Callable, Mapping, Optional

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.config import Config, ConfigErro, carregar_config
from app.core.state_manager import EstadoErro
from app.demo.dados import semear
from app.demo.google import ConectorDemo
from app.demo.login import ALEX, PESSOAS, LoginDemo
from app.demo.passe import MINIMO_SEGREDO, passe_servico
from app.demo.transporte import TransporteDemo
from app.nuvem.postgrest import NuvemErro

log = logging.getLogger("secretario.demo")

ARQUIVO_CONFIG = Path(__file__).resolve().parents[2] / "config.demo.toml"
POSTGREST_PADRAO = "http://postgrest:3000"
PAINEL = Path(__file__).resolve().parent / "painel.html"
FRASES = [
    "me lembra de ligar para o dentista amanhã às 10h",
    "comprar leite e ovos",
    "anota: ideia para o aniversário da Renata",
    "o que tenho hoje",
    "minhas contas",
    "compromissos de hoje",
    "meus e-mails",
]
_PROIBIDOS = (".supabase.co", ".supabase.in", ".supabase.net")


def conferir_ambiente(env: Mapping[str, str]) -> tuple[str, str]:
    """(endereço do PostgREST, segredo do passe). Erro de configuração vira ConfigErro com frase clara."""
    segredo = (env.get("ORQUESTRIA_DEMO_JWT") or "").strip()
    if len(segredo) < MINIMO_SEGREDO:
        raise ConfigErro(f"falta ORQUESTRIA_DEMO_JWT (o mesmo segredo do PostgREST, {MINIMO_SEGREDO}+ caracteres). "
                         "Rode pelo docker compose: ele já passa o valor.")
    url = (env.get("ORQUESTRIA_DEMO_POSTGREST") or POSTGREST_PADRAO).strip().rstrip("/")
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if not host:
        raise ConfigErro(f"ORQUESTRIA_DEMO_POSTGREST inválido: {url!r}")
    if host.endswith(_PROIBIDOS) or host in {h.lstrip(".") for h in _PROIBIDOS}:
        raise ConfigErro("o modo demo só fala com o PostgREST local, nunca com um projeto do Supabase")
    return url, segredo


def montar_demo(env: Mapping[str, str] = os.environ, cfg: Optional[Config] = None, transporte=None,
                relogio: Optional[Callable] = None):
    """(motor, app, laço), sem ligar nada. `transporte` e `relogio`: falsos nos testes."""
    from app.servidor_nuvem import montar_nuvem
    from app.utils.time import agora
    url, segredo = conferir_ambiente(env)
    cfg = cfg or carregar_config(ARQUIVO_CONFIG)
    relogio = relogio or (lambda: agora(cfg.fuso))
    env_servidor = {   # do zero: nada do ambiente de quem roda entra no servidor
        "SUPABASE_URL": url,
        "SUPABASE_CHAVE_SERVICO": passe_servico(segredo),
        "SUPABASE_CHAVE_PUBLICA": "modo-demo-sem-chave",
        "ORQUESTRIA_ADMIN_ID": ALEX.usuario_id,
    }
    transporte = transporte if transporte is not None else TransporteDemo(url)
    motor, app, laco = montar_nuvem(cfg, env=env_servidor, transporte=transporte, login=LoginDemo(),
                                    relogio=relogio, conector=ConectorDemo(relogio))
    app.state.demo = True
    app.include_router(rotas_demo())
    return motor, app, laco


def rotas_demo() -> APIRouter:
    """Sem login de propósito: só dizem o que é público no demo (os passes de exemplo e as frases)."""
    r = APIRouter(prefix="/demo", include_in_schema=False)

    @r.get("", response_class=HTMLResponse)
    def painel():
        return HTMLResponse(PAINEL.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})

    @r.get("/info")
    def info():
        return {"modo": "demo",
                "pessoas": [{"nome": p.nome, "passe": p.passe, "usuario_id": p.usuario_id} for p in PESSOAS],
                "frases": FRASES,
                "aviso": "Dados fictícios. Login, Google e IA são falsos; motor, permissões e banco são os reais."}

    return r


def esperar_e_semear(armazem, relogio: Callable, fuso, tentativas: int = 60, pausa_s: float = 2.0,
                     dormir: Callable[[float], None] = time.sleep):
    """O PostgREST pode subir alguns segundos depois do servidor: tenta de novo até ele responder."""
    for n in range(1, tentativas + 1):
        try:
            return semear(armazem, relogio, fuso)
        except (NuvemErro, EstadoErro) as e:
            if n == tentativas:
                raise
            log.info("demo: esperando o banco (%s), tentativa %d/%d", e, n, tentativas)
            dormir(pausa_s)
    return []


BANNER = """
==============================================================================
  OrquestrIA · MODO DEMO ligado (dados fictícios; nada sai desta máquina)
  Painel:  http://localhost:{porta}/demo
  API:     http://localhost:{porta}/v1/...   passe: Authorization: Bearer demo-alex
           (segunda pessoa, para ver o isolamento: Bearer demo-renata)
  Roteiro guiado: ./demo.sh roteiro    Documentação: docs/DEMO.md
==============================================================================
"""


def rodar_demo(env: Mapping[str, str] = os.environ, servir: Optional[Callable] = None) -> int:
    """Liga o demo. Devolve o código de saída (0 ok, 2 configuração)."""
    try:
        motor, app, laco = montar_demo(env)
    except ConfigErro as e:
        print(f"Configuração do demo inválida: {e}", file=sys.stderr)
        return 2
    cfg = motor.cfg
    from zoneinfo import ZoneInfo
    criados = esperar_e_semear(app.state.ctx.armazem, motor.relogio, ZoneInfo(cfg.dados["fuso"]))
    log.info("demo: %d pedidos de exemplo prontos (%s)", len(criados), ", ".join(r.request_id for r in criados))
    try:
        log.info("demo: %s", motor.recuperacao.na_partida().texto())
    except EstadoErro as e:
        log.warning("demo: recuperação na partida sem banco: %s", e)
    porta = int(env.get("PORT") or 8080)
    print(BANNER.format(porta=porta), flush=True)
    laco.start()
    try:
        if servir is not None:
            servir(app)
        else:
            from app.servidor_nuvem import _servir_uvicorn
            _servir_uvicorn(app, porta)
    finally:
        laco.parar()
        laco.join(30)
    return 0


__all__ = ["montar_demo", "rodar_demo", "conferir_ambiente", "rotas_demo", "esperar_e_semear", "FRASES"]
