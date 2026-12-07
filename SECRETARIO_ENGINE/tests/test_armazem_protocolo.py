"""F1 Tarefa 1: dono e espaço no contrato + protocolo do armazém de pedidos."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.core.armazem import ArmazemPedidos
from app.core.contracts import Context, Status
from app.core.state_manager import Estado

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 4, 10, 0, tzinfo=BR)
UUID_A = "0b6f3c1e-1111-4a2b-9c3d-000000000001"
UUID_E = "7c1e9a2b-2222-4a2b-9c3d-000000000002"


def test_context_aceita_dono_e_espaco_opcionais():
    c = Context(dono=UUID_A, espaco=UUID_E)
    assert (c.dono, c.espaco) == (UUID_A, UUID_E)
    assert Context().dono is None and Context().espaco is None


def test_context_recusa_dono_que_nao_e_uuid():
    with pytest.raises(ValidationError):
        Context(dono="fulano")
    with pytest.raises(ValidationError):
        Context(espaco="x")


def test_json_antigo_sem_dono_continua_valido(tmp_path):
    e = Estado(tmp_path)
    req = e.criar("test_echo", {}, "cli", AGORA)
    assert e.carregar(req.request_id).context.dono is None


def test_estado_de_arquivos_cumpre_o_protocolo(tmp_path):
    assert isinstance(Estado(tmp_path), ArmazemPedidos)


def test_criar_grava_dono_e_espaco_no_contexto(tmp_path):
    e = Estado(tmp_path)
    req = e.criar("test_echo", {}, "cli", AGORA, dono=UUID_A, espaco=UUID_E)
    assert (req.context.dono, req.context.espaco) == (UUID_A, UUID_E)
    assert e.carregar(req.request_id).context.dono == UUID_A


def test_proximo_da_fila_e_diario(tmp_path):
    e = Estado(tmp_path)
    assert e.proximo_da_fila() is None
    req = e.criar("test_echo", {}, "cli", AGORA)
    req = e.salvar(req.transitar(Status.CLASSIFIED, AGORA))
    req = e.salvar(req.transitar(Status.QUEUED, AGORA))
    assert e.proximo_da_fila().request_id == req.request_id
    d = e.diario(req.request_id, lambda: AGORA)
    assert d.passo("x", lambda: 7) == 7 and d.estado("x") == d.CONFIRMADO
