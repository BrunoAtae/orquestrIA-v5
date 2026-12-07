"""Etapa 3 da planta: abrir aplicativo da lista fixa (sem IA, sem nada da mensagem no comando)."""
from types import SimpleNamespace

import pytest

from app.config import ConfigErro, carregar_config
from app.core.contracts import TaskType
from app.core.router import NovoPedido, Responder
from app.modulos.aplicativos import ModuloAplicativos, _comando, _frase
from app.workers.aplicativos import AppNaoAbriu, TarefaAbrirApp, qual_app


def _req(app):
    return SimpleNamespace(payload={"app": app}, request_id="REQ-20261130-0099")


def test_nomes_e_apelidos():
    assert qual_app("Excel") == "excel" and qual_app("o excel") == "excel" and qual_app("a planilha") == "excel"
    assert qual_app("navegador") == "navegador" and qual_app("internet") == "navegador"
    assert qual_app("valorant") is None and qual_app("rm -rf") is None
    assert qual_app("spotify", {"spotify": "C:/S/Spotify.exe"}) == "spotify"


def test_comando_e_frase():
    d = _comando({})("excel")
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.ABRIR_APP and d.payload == {"app": "excel"}
    assert isinstance(_comando({})("xadrez"), Responder)
    f = _frase({})
    assert f("abre o excel") == "/abrir excel" and f("Liga o navegador") == "/abrir navegador"
    assert f("abre o valorant") is None and f("me lembra de abrir o excel") is None


def test_abre_e_so_conclui_com_o_processo_rodando():
    abertos, estado = [], {"rodando": False}

    def abrir(exe):
        abertos.append(exe)
        estado["rodando"] = True
    t = TarefaAbrirApp(abrir=abrir, esta_rodando=lambda p: estado["rodando"], existe=lambda c: "Office16" in c,
                       dormir=lambda s: None)
    r = t.executar(_req("excel"), None)
    assert abertos and abertos[0].endswith("EXCEL.EXE") and r["abriu"] is True
    assert t.verificar(_req("excel"), r, None).verified


def test_nao_achou_ou_nao_abriu_nao_conclui():
    t = TarefaAbrirApp(abrir=lambda e: None, esta_rodando=lambda p: False, existe=lambda c: False,
                       dormir=lambda s: None)
    with pytest.raises(AppNaoAbriu, match="Não achei"):
        t.executar(_req("excel"), None)
    t2 = TarefaAbrirApp(abrir=lambda e: None, esta_rodando=lambda p: False, existe=lambda c: True,
                        dormir=lambda s: None, espera_s=3)
    with pytest.raises(AppNaoAbriu, match="não apareceu"):
        t2.executar(_req("excel"), None)
    with pytest.raises(ValueError, match="fora da lista"):
        t2.executar(_req("cmd"), None)


def test_extras_do_config(tmp_path):
    cfg = carregar_config(tmp_path / "x.toml", sobrescrever={"aplicativos_extras": {"spotify": "C:/S/Spotify.exe"}})
    m = ModuloAplicativos(cfg.dados["aplicativos_extras"])
    assert m.frases[0].entender("abre o spotify") == "/abrir spotify"
    with pytest.raises(ConfigErro, match="aplicativos_extras"):
        carregar_config(tmp_path / "x.toml", sobrescrever={"aplicativos_extras": {"x": "C:/script.bat"}})


def test_mexe_no_pc():
    assert ModuloAplicativos.mexe_no_pc is True
