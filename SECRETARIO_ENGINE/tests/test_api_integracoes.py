"""F7, Tarefa 2: rotas /v1/integracoes no servidor montado igual ao Railway (montar_nuvem)."""
import urllib.parse

import pytest
from cryptography.fernet import Fernet

from app.servidor_nuvem import montar_nuvem
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.fakes.web_falsa import WebFalsa
from tests.nuvem_api import ENV, HA, HB, A, B, LoginFalso, Relogio, cfg_nuvem, semear_espacos

from tests.nuvem_f7 import ENV_F7, srv  # noqa: F401 - fixture
from tests.nuvem_f7 import conectar as _conectar


def test_conectar_exige_login_e_retorno_nao(srv):  # noqa: F811
    assert srv.cli.post("/v1/integracoes/google/conectar").status_code == 401
    r = _conectar(srv, HA)
    assert r.status_code == 200 and "Pronto" in r.text and "text/html" in r.headers["content-type"]


def test_retorno_erro_pagina_simples(srv):
    r = srv.cli.get("/v1/integracoes/google/retorno", params={"code": "x", "state": "lixo.lixo"})
    assert r.status_code == 400 and "Não deu certo" in r.text and "Traceback" not in r.text
    r = srv.cli.get("/v1/integracoes/google/retorno", params={"error": "access_denied", "state": "x"})
    assert r.status_code == 400 and "cancelada" in r.text


def test_listar_so_minhas_conexoes(srv):
    _conectar(srv, HA)
    _conectar(srv, HB, "spotify", B)
    a = srv.cli.get("/v1/integracoes", headers=HA).json()
    assert [(x["provedor"], x["situacao"]) for x in a] == [("google", "ok")] and "dono" not in a[0]
    assert [x["provedor"] for x in srv.cli.get("/v1/integracoes", headers=HB).json()] == ["spotify"]


def test_desconectar_apaga_e_audita(srv):
    _conectar(srv, HA)
    assert srv.cli.delete("/v1/integracoes/google", headers=HA).status_code == 204
    assert srv.falso.tabela("credenciais_integracao") == [] and srv.falso.tabela("conexoes") == []
    acoes = [(x["acao"], x["dono"]) for x in srv.falso.tabela("registro_auditoria")]
    assert ("conectou", A) in acoes and ("desconectou", A) in acoes
    assert srv.web.revogados


def test_provedor_desconhecido_e_desligado(tmp_path, srv):
    assert srv.cli.post("/v1/integracoes/github/conectar", headers=HA).status_code == 404
    from fastapi.testclient import TestClient
    falso = PostgrestFalso()
    semear_espacos(falso)
    _m, app, _l = montar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=WebFalsa(falso), login=LoginFalso())
    r = TestClient(app).post("/v1/integracoes/google/conectar", headers=HA)
    assert r.status_code == 503 and r.json()["codigo"] == "integracao_desligada"


def test_token_nunca_sai_na_api_nem_no_registro(srv):
    import json
    _conectar(srv, HA)
    tudo = json.dumps([srv.cli.get("/v1/integracoes", headers=HA).json(), srv.falso.tabela("registro_auditoria"),
                       srv.falso.tabela("registro_operacao"), srv.falso.tabela("conexoes")], default=str)
    assert "refresh-google" not in tudo and "acesso-google" not in tudo and "gsegredo" not in tudo
