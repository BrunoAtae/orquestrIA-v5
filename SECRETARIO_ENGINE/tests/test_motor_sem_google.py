"""`montar(cfg, integracoes={})` (a nuvem) não liga o Google global: nada de cofre do Windows no servidor.
Quem pede agenda ou e-mail recebe "o Google ainda não foi conectado", não KeyError nem erro de cofre."""
import pytest

import app.motor
from app.core.contracts import Status
from app.motor import montar


@pytest.fixture
def sem_cofre(monkeypatch):
    def proibido(_cfg):
        raise AssertionError("integracoes_reais não pode ser chamada quando integracoes={}")
    monkeypatch.setattr(app.motor, "integracoes_reais", proibido)


def test_dicionario_vazio_fica_vazio(cfg, relogio, sem_cofre):
    m = montar(cfg, relogio=relogio, integracoes={}, catalogo=[])
    assert m.integracoes == {}


def _pedir(m, frase):
    d = m.roteador.decidir(frase)
    req = m.estado.criar(d.task_type, d.payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


def test_catalogo_inteiro_monta_sem_google_e_avisa(cfg, relogio, sem_cofre):
    m = montar(cfg, relogio=relogio, integracoes={})  # todos os módulos padrão: nenhum KeyError
    assert "agenda" not in m.integracoes and "gmail" not in m.integracoes
    for frase in ("/agenda", "/emails"):
        r = _pedir(m, frase)
        assert r.status is Status.FAILED, frase
        assert r.error.code == "nao_conectada", (frase, r.error)
        assert "Google ainda não foi conectado" in r.error.message, (frase, r.error)


def test_lembrete_sem_google_fica_so_na_lista(cfg, relogio, sem_cofre):
    m = montar(cfg, relogio=relogio, integracoes={})
    r = _pedir(m, "/lembrete 23h tirar a roupa")
    assert r.status is Status.COMPLETED, r.error
    assert "tirar a roupa" in m.roteador.decidir("📋 Hoje").texto
