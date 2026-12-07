"""Etapa 5 da planta (29/11/2026): o painel mostra as 6 áreas: Conversa, Agora, Aprendido, Feito, Esperando você
e Saúde. Cada área se protege sozinha (arquivo faltando ou torto vira área vazia)."""
import json

from app.core.andamento import Andamento
from app.painel.servidor import coletar
from tests.test_painel import com_pedidos  # noqa: F401 - fixture

import pytest


@pytest.fixture(autouse=True)
def sem_cofre_real(monkeypatch):
    from app.integrations import tomadas
    monkeypatch.setattr(tomadas, "_CACHE", {})
    monkeypatch.setattr(tomadas, "_google", lambda cfg: (False, "não conectado"))


def test_as_6_areas_aparecem(cfg, com_pedidos, relogio):  # noqa: F811
    _, eco, espera = com_pedidos
    conversa = cfg.pasta_privada / "painel" / "conversa.json"
    conversa.parent.mkdir(parents=True, exist_ok=True)
    conversa.write_text(json.dumps({"mensagens": [
        {"de": "voce", "texto": "oi", "quando": "2026-11-30T09:00:00", "via": "telegram"},
        {"de": "maestro", "texto": "olá", "quando": "2026-11-30T09:00:01"}]}), encoding="utf-8")
    Andamento(cfg.pasta_estado, relogio).registrar("REQ-20261130-0042", "⏳ Tarefa 1 de 2", titulo="Checklist")
    apr = cfg.vault / "01_MEMORIA" / "APRENDIDO.md"
    apr.parent.mkdir(parents=True, exist_ok=True)
    apr.write_text("# Aprendido\n\n- 29/11/2026: a loja abre às 9h `REQ-20261129-0007`\n", encoding="utf-8")

    d = coletar(cfg)
    assert set(d) >= {"conversa", "agora", "aprendido", "feito", "esperando", "saude"}
    assert [m["de"] for m in d["conversa"]] == ["voce", "maestro"] and d["conversa"][1]["via"] == "painel"
    assert d["agora"]["passos"][0]["titulo"] == "Checklist"
    assert d["aprendido"]["fatos"][0]["fato"] == "a loja abre às 9h"
    [feito] = [c for c in d["feito"] if c["id"] == eco.request_id]
    assert feito["conferido"] is True and feito["prova"]
    assert d["esperando"][0]["id"] == espera.request_id
    nomes = {i["nome"] for i in d["saude"]["itens"]}
    assert {"Motor", "Telegram", "Backup", "Drive", "Google Agenda", "Gmail"} <= nomes
    assert isinstance(d["saude"]["modulos"], list) and "agenda" in d["saude"]["modulos"]


def test_arquivos_tortos_viram_area_vazia(cfg, com_pedidos):  # noqa: F811
    arq = cfg.pasta_privada / "painel" / "conversa.json"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text("{ isto não é json", encoding="utf-8")
    (cfg.pasta_estado / "andamento").mkdir(parents=True, exist_ok=True)
    (cfg.pasta_estado / "andamento" / "REQ-20261130-0001.json").write_text("torto", encoding="utf-8")
    d = coletar(cfg)
    assert d["conversa"] == []
    assert d["agora"]["passos"][0]["passos"] == 0  # o diário torto aparece vazio, sem derrubar
    assert d["aprendido"] == {"triagem": [], "fatos": []}


def test_saude_mostra_pc_desligado(cfg, com_pedidos):  # noqa: F811
    cfg.dados["acesso_ao_pc"] = False
    s = coletar(cfg)["saude"]
    assert s["acesso_ao_pc"] is False and s["ok"] is False  # motor sem batida nos testes
