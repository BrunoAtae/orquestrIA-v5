"""Etapa 6 da planta (29/11/2026): toda integração se descreve numa tomada padrão (nome, ações, nível, prova,
como desfazer, onde fica o segredo, saúde)."""
from pathlib import Path

import pytest

from app.core.permissions import REGRAS
from app.integrations import tomadas
from app.integrations.tomadas import TOMADAS, ficha, saude_das_tomadas, tomadas_ligadas
from app.modulos import CATALOGO

RAIZ = Path(__file__).resolve().parents[1] / "app"


@pytest.fixture(autouse=True)
def sem_cache(monkeypatch):
    monkeypatch.setattr(tomadas, "_CACHE", {})
    monkeypatch.setattr(tomadas, "_google", lambda cfg: (False, "não conectado"))


def test_nivel_da_ficha_bate_com_as_regras_de_permissao():
    for t in TOMADAS:
        for a in t.acoes:
            assert REGRAS[a.tipo][0] is a.nivel, f"{t.nome}: {a.tipo} diz {a.nivel}, as regras dizem {REGRAS[a.tipo][0]}"


def test_a_prova_declarada_existe_no_codigo():
    codigo = "\n".join(p.read_text(encoding="utf-8") for p in (RAIZ / "workers").glob("*.py"))
    for t in TOMADAS:
        for a in t.acoes:
            assert f'verification_method="{a.prova}"' in codigo, f"{t.nome}: prova {a.prova} não aparece nos workers"


def test_toda_acao_e_de_um_modulo_da_tomada():
    tipos_por_modulo = {m.nome: {x.tipo for x in m.tipos} for m in CATALOGO}
    for t in TOMADAS:
        for a in t.acoes:
            assert any(a.tipo in tipos_por_modulo.get(n, set()) for n in t.modulos), (t.nome, a.tipo)


def test_toda_acao_tem_desfazer_e_toda_tomada_diz_onde_fica_o_segredo():
    for t in TOMADAS:
        assert t.segredo and ("cofre" in t.segredo or ".env" in t.segredo)
        for a in t.acoes:
            assert a.desfaz and a.o_que
        assert t.nome in ficha(t)


def test_saude_so_das_tomadas_ligadas_e_sem_segredo(cfg):
    cfg.env_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.env_path.write_text("TELEGRAM_TOKEN=123:segredo-do-bot\n", encoding="utf-8")
    itens = saude_das_tomadas(cfg, {"agenda"})
    assert [i["tomada"] for i in itens] == ["agenda", "telegram"]
    tg = itens[1]
    assert tg["ok"] is True and "primeiro /start" in tg["texto"]
    assert "segredo-do-bot" not in repr(itens)
    assert [t.chave for t in tomadas_ligadas(cfg, set())] == ["telegram"]


def test_saude_guarda_por_60_segundos(cfg):
    chamadas = []
    tempo = [0.0]

    def contar(c):
        chamadas.append(1)
        return True, "conectado"
    tomadas._google = contar  # o fixture devolve o original no fim
    saude_das_tomadas(cfg, {"email"}, relogio=lambda: tempo[0])
    saude_das_tomadas(cfg, {"email"}, relogio=lambda: tempo[0])
    tempo[0] = 61
    saude_das_tomadas(cfg, {"email"}, relogio=lambda: tempo[0])
    assert len(chamadas) == 2


def test_diagnostico_mostra_as_tomadas(cfg):
    from app.diagnostico import diagnosticar, texto_diagnostico
    d = diagnosticar(cfg, verificar_claude=False)
    assert any(t["nome"] == "Telegram" for t in d["tomadas"])
    assert "Tomada Telegram" in texto_diagnostico(d)
