"""Diário de efeitos: nada feito duas vezes; na dúvida, conferir antes de repetir."""
import pytest

from app.core.idempotency import DiarioDeEfeitos, EfeitoIncerto, Idempotencia, chave_de


@pytest.fixture
def diario(tmp_path, relogio):
    return DiarioDeEfeitos(tmp_path, "REQ-20261124-0001", relogio)


def test_passo_confirmado_nao_repete(diario):
    chamadas = []
    fazer = lambda: chamadas.append(1) or {"id": "evt-1"}
    assert diario.passo("criar_evento", fazer) == {"id": "evt-1"}
    assert diario.passo("criar_evento", fazer) == {"id": "evt-1"}
    assert len(chamadas) == 1


def test_caiu_no_meio_confere_antes_de_repetir(diario):
    def cai():
        raise SystemExit("queda")
    with pytest.raises(SystemExit):
        diario.passo("criar_evento", cai)
    assert diario.estado("criar_evento") == "iniciado"
    chamadas = []
    res = diario.passo("criar_evento", lambda: chamadas.append(1) or {"id": "novo"},
                       verificar=lambda: {"id": "evt-ja-existia"})
    assert res == {"id": "evt-ja-existia"}
    assert chamadas == []  # não criou de novo
    assert diario.estado("criar_evento") == "confirmado"


def test_caiu_no_meio_e_conferencia_diz_que_nao_aconteceu(diario):
    with pytest.raises(RuntimeError):
        diario.passo("p", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    assert diario.passo("p", lambda: {"ok": 1}, verificar=lambda: None) == {"ok": 1}


def test_sem_como_conferir_levanta_efeito_incerto(diario):
    with pytest.raises(RuntimeError):
        diario.passo("enviar", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(EfeitoIncerto, match="enviar"):
        diario.passo("enviar", lambda: {"ok": 1})


def test_descartar_incertos_libera_o_passo(diario):
    with pytest.raises(RuntimeError):
        diario.passo("enviar", lambda: (_ for _ in ()).throw(RuntimeError("x")))
    assert diario.descartar_incertos() == ["enviar"]
    assert diario.passo("enviar", lambda: {"ok": 1}) == {"ok": 1}


def test_idempotencia_de_entrada(tmp_path):
    i = Idempotencia(tmp_path)
    assert i.reservar("tg:1") is None
    assert i.reservar("tg:1") == ""          # reservada, ainda sem pedido
    i.confirmar("tg:1", "REQ-20261124-0001")
    assert i.reservar("tg:1") == "REQ-20261124-0001"
    assert i.reservar("tg:2") is None


def test_reserva_abandonada_e_retomada(tmp_path):
    import os
    import time
    i = Idempotencia(tmp_path)
    assert i.reservar("tg:9") is None          # reservou e "caiu" antes de criar o pedido
    arq = next(tmp_path.glob("*.json"))
    velho = time.time() - 120
    os.utime(arq, (velho, velho))              # reserva com 2 minutos
    assert i.reservar("tg:9") is None          # abandonada: pode criar de novo


def test_chave_de_e_estavel():
    assert chave_de("a", {"x": 1, "y": 2}) == chave_de("a", {"y": 2, "x": 1})
    assert chave_de("a") != chave_de("b")
