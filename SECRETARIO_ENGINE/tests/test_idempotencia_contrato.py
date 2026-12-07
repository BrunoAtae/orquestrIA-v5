"""F1 Tarefa 5: idempotência e diário de efeitos com a mesma semântica nos dois armazéns."""
from datetime import timedelta

import pytest

from app.core.idempotency import DiarioDeEfeitos, EfeitoIncerto, Idempotencia
from app.core.idempotencia_supabase import DiarioSupabase, IdempotenciaSupabase
from app.nuvem.postgrest import ClientePostgrest
from tests.armazens import AGORA, A, B, URL
from tests.fakes.postgrest_falso import PostgrestFalso

RID = "REQ-20261204-0001"


@pytest.fixture(params=["arquivos", "supabase_falso"])
def diario(request, tmp_path):
    if request.param == "arquivos":
        return DiarioDeEfeitos(tmp_path, RID, lambda: AGORA)
    return DiarioSupabase(ClientePostgrest(URL, "k", PostgrestFalso()), RID, lambda: AGORA)


@pytest.fixture(params=["arquivos", "supabase_falso"])
def idem(request, tmp_path):
    if request.param == "arquivos":
        return Idempotencia(tmp_path)
    return IdempotenciaSupabase(ClientePostgrest(URL, "k", PostgrestFalso()), A, lambda: AGORA)


def _quebra():
    raise RuntimeError("x")


def test_passo_confirmado_nao_repete(diario):
    chamadas = []
    fazer = lambda: chamadas.append(1) or {"id": "evt-1"}  # noqa: E731
    assert diario.passo("criar_evento", fazer) == {"id": "evt-1"}
    assert diario.passo("criar_evento", fazer) == {"id": "evt-1"}
    assert len(chamadas) == 1


def test_caiu_no_meio_confere_antes_de_repetir(diario):
    with pytest.raises(RuntimeError):
        diario.passo("criar_evento", _quebra)
    assert diario.estado("criar_evento") == "iniciado"
    chamadas = []
    res = diario.passo("criar_evento", lambda: chamadas.append(1) or {"id": "novo"},
                       verificar=lambda: {"id": "evt-ja-existia"})
    assert res == {"id": "evt-ja-existia"} and chamadas == []
    assert diario.estado("criar_evento") == "confirmado"


def test_conferencia_diz_que_nao_aconteceu(diario):
    with pytest.raises(RuntimeError):
        diario.passo("p", _quebra)
    assert diario.passo("p", lambda: {"ok": 1}, verificar=lambda: None) == {"ok": 1}


def test_sem_como_conferir_levanta_efeito_incerto(diario):
    with pytest.raises(RuntimeError):
        diario.passo("enviar", _quebra)
    with pytest.raises(EfeitoIncerto, match="enviar"):
        diario.passo("enviar", lambda: {"ok": 1})


def test_descartar_incertos_libera_o_passo(diario):
    with pytest.raises(RuntimeError):
        diario.passo("enviar", _quebra)
    assert diario.descartar_incertos() == ["enviar"]
    assert diario.passo("enviar", lambda: {"ok": 1}) == {"ok": 1}


def test_idempotencia_de_entrada(idem):
    assert idem.reservar("tg:1") is None
    assert idem.reservar("tg:1") == ""
    idem.confirmar("tg:1", RID)
    assert idem.reservar("tg:1") == RID
    assert idem.reservar("tg:2") is None


def test_reserva_abandonada_e_retomada_supabase():
    t = {"agora": AGORA}
    i = IdempotenciaSupabase(ClientePostgrest(URL, "k", PostgrestFalso()), A, lambda: t["agora"])
    assert i.reservar("tg:9") is None
    t["agora"] = AGORA + timedelta(seconds=30)
    assert i.reservar("tg:9") == ""           # ainda recente: outro está criando
    t["agora"] = AGORA + timedelta(seconds=120)
    assert i.reservar("tg:9") is None         # abandonada: pode criar de novo
    assert i.reservar("tg:9") == ""           # e agora está reservada outra vez


def test_idempotencia_separada_por_dono():
    c = ClientePostgrest(URL, "k", PostgrestFalso())
    IdempotenciaSupabase(c, A, lambda: AGORA).reservar("k1")
    IdempotenciaSupabase(c, A, lambda: AGORA).confirmar("k1", RID)
    assert IdempotenciaSupabase(c, B, lambda: AGORA).reservar("k1") is None
