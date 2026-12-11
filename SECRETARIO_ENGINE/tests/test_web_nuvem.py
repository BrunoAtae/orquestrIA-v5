"""Versão web (/web): a página sai do próprio servidor, só com a chave PÚBLICA, e com as travas do navegador."""
import re
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.web_nuvem import PASTA, origem, rotas_web, web_ligada
from app.servidor_nuvem import rodar_nuvem
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.nuvem_api import ENV, cfg_nuvem, semear_espacos


def _cliente(url="https://teste.supabase.co/", chave="chave-publica-teste"):
    app = FastAPI()
    app.include_router(rotas_web(url, chave)(None))
    return TestClient(app)


def test_pagina_abre_com_travas():
    r = _cliente().get("/web")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "<title>OrquestrIA</title>" in r.text
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "connect-src 'self' https://teste.supabase.co" in csp
    assert "frame-ancestors 'none'" in csp and r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"


def test_raiz_leva_para_web():
    r = _cliente().get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/web"


def test_config_so_tem_a_chave_publica():
    dados = _cliente().get("/web/config").json()
    assert dados == {"supabase": "https://teste.supabase.co", "chave_publica": "chave-publica-teste"}


def test_codigo_da_pagina():
    r = _cliente().get("/web/app.js")
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert "/v1/mensagens" in r.text and "Idempotency-Key" in r.text


def test_sem_script_dentro_do_html():
    """A regra do navegador bloqueia script embutido: tudo tem que estar no app.js."""
    html = (PASTA / "index.html").read_text(encoding="utf-8")
    assert re.findall(r"<script(?![^>]*\bsrc=)", html) == []
    assert not re.search(r"\son[a-z]+=", html)


def test_nenhum_segredo_nos_arquivos():
    for arq in PASTA.iterdir():
        texto = arq.read_text(encoding="utf-8").lower()
        for proibido in ("sb_secret", "service_role", "chave_servico", "eyj"):
            assert proibido not in texto, (arq.name, proibido)


def test_origem_recusa_endereco_estranho():
    assert origem("https://x.supabase.co/rest/v1") == "https://x.supabase.co"
    with pytest.raises(ValueError):
        origem("javascript:alert(1)")


def test_web_ligada_por_padrao_e_desliga_pela_variavel():
    assert web_ligada({}) and not web_ligada({"ORQUESTRIA_WEB": "desligado"})


def _servidor(tmp_path, env):
    falso = PostgrestFalso()
    semear_espacos(falso)
    servidos = []
    assert rodar_nuvem(cfg_nuvem(tmp_path), env=env, transporte=falso, servir=servidos.append) == 0
    return TestClient(servidos[0])


def test_servidor_serve_a_web_sem_vazar_a_chave_de_servico(tmp_path):
    c = _servidor(tmp_path, ENV)
    assert c.get("/web").status_code == 200
    config = c.get("/web/config").text
    assert ENV["SUPABASE_CHAVE_SERVICO"] not in config and ENV["SUPABASE_CHAVE_PUBLICA"] in config
    assert c.get("/v1/eu").status_code == 401   # a API continua exigindo login


def test_servidor_sem_web_quando_desligada(tmp_path):
    c = _servidor(tmp_path, {**ENV, "ORQUESTRIA_WEB": "desligado"})
    assert c.get("/web").status_code == 404 and c.get("/vivo").status_code == 200
