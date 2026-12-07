"""Secretary Task Contract 1.0 (00_SISTEMA/FLUXO.md): formato, estados e transições."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.core.contracts import (
    TERMINAIS,
    ErrorInfo,
    Evidence,
    Status,
    TaskRequest,
    TaskResponse,
    TransicaoInvalida,
    formatar_request_id,
    pode_transitar,
)

BR = timezone(timedelta(hours=-3))
T0 = datetime(2026, 11, 24, 21, 0, tzinfo=BR)
T1 = T0 + timedelta(minutes=1)


def novo(**extra) -> TaskRequest:
    dados = {
        "request_id": "REQ-20261124-0001",
        "from": "telegram",
        "to": "maestro",
        "task_type": "create_reminder",
        "created_at": T0,
        "payload": {"description": "Cobrar fornecedor", "date": "2026-11-25", "time": "09:00"},
    }
    dados.update(extra)
    return TaskRequest.model_validate(dados)


# ---------------------------------------------------------------- formato
def test_exemplo_do_fluxo_md_valida():
    exemplo = {
        "protocol_version": "1.0",
        "request_id": "REQ-20261124-0001",
        "parent_id": None,
        "from": "telegram",
        "to": "maestro",
        "task_type": "create_reminder",
        "priority": "normal",
        "status": "received",
        "created_at": "2026-11-24T21:00:00-03:00",
        "payload": {"description": "Cobrar fornecedor", "date": "2026-11-25", "time": "09:00"},
        "context": {"vault_refs": ["01_MEMORIA/PREFERENCIAS.md"], "project_id": None},
        "permissions": {"calendar_write": True, "external_send": False, "file_delete": False},
        "result": None,
        "error": None,
    }
    req = TaskRequest.model_validate(exemplo)
    assert req.status is Status.RECEIVED
    assert req.updated_at == req.created_at
    assert req.attempts == 0


def test_json_ida_e_volta_preserva_tudo():
    req = novo()
    texto = req.to_json()
    assert '"from": "telegram"' in texto
    assert TaskRequest.from_json(texto) == req


def test_campo_desconhecido_e_recusado():
    with pytest.raises(ValidationError):
        novo(aprovado_pelo_modelo=True)


def test_task_type_fora_da_lista_fechada_e_recusado():
    with pytest.raises(ValidationError):
        novo(task_type="apagar_tudo")


@pytest.mark.parametrize("rid", ["REQ-2026-0001", "req-20261124-0001", "REQ-20261124-01", "X"])
def test_request_id_mal_formado(rid):
    with pytest.raises(ValidationError):
        novo(request_id=rid)


def test_data_sem_fuso_e_recusada():
    with pytest.raises(ValidationError):
        novo(created_at=datetime(2026, 11, 24, 21, 0))


@pytest.mark.parametrize("ref", ["../fora.md", "C:/Windows/x.md", "/etc/passwd", "a/../../b.md"])
def test_vault_refs_nao_saem_do_vault(ref):
    with pytest.raises(ValidationError):
        novo(context={"vault_refs": [ref]})


def test_permissoes_comecam_todas_negadas():
    p = novo().permissions
    assert (p.calendar_write, p.external_send, p.file_delete) == (False, False, False)


def test_pedido_e_imutavel():
    req = novo()
    with pytest.raises(ValidationError):
        req.status = Status.COMPLETED


def test_formatar_request_id():
    assert formatar_request_id(T0, 7) == "REQ-20261124-0007"
    assert formatar_request_id(T0, 12345) == "REQ-20261124-12345"


# ---------------------------------------------------------------- transições (FLUXO.md)
CAMINHO_P0 = [Status.CLASSIFIED, Status.RUNNING, Status.COMPLETED]
CAMINHO_P1 = [Status.CLASSIFIED, Status.QUEUED, Status.RUNNING, Status.VERIFYING, Status.COMPLETED]
CAMINHO_P2 = [Status.CLASSIFIED, Status.PLANNED, Status.AWAITING_APPROVAL, Status.QUEUED,
              Status.RUNNING, Status.VERIFYING, Status.COMPLETED]

PROVA = Evidence(verified=True, verification_method="teste")


@pytest.mark.parametrize("caminho", [CAMINHO_P0, CAMINHO_P1, CAMINHO_P2], ids=["P0", "P1", "P2"])
def test_caminhos_do_fluxo(caminho):
    req = novo()
    for i, st in enumerate(caminho):
        extra = {"result": {"ok": True}, "evidence": PROVA} if st is Status.COMPLETED else {}
        req = req.transitar(st, T0 + timedelta(seconds=i + 1), "passo", **extra)
    assert req.status is Status.COMPLETED
    assert [h.para for h in req.history] == caminho
    assert req.history[0].de is Status.RECEIVED
    assert req.attempts == 1


def test_transitar_devolve_copia_e_nao_muda_original():
    req = novo()
    depois = req.transitar(Status.CLASSIFIED, T1)
    assert req.status is Status.RECEIVED
    assert depois.status is Status.CLASSIFIED
    assert depois.updated_at == T1


@pytest.mark.parametrize("de,para", [
    (Status.RECEIVED, Status.RUNNING),
    (Status.RECEIVED, Status.COMPLETED),
    (Status.CLASSIFIED, Status.AWAITING_APPROVAL),
    (Status.QUEUED, Status.COMPLETED),
    (Status.PLANNED, Status.RUNNING),
])
def test_atalhos_proibidos(de, para):
    assert not pode_transitar(de, para)


def test_terminais_nao_saem():
    for t in TERMINAIS:
        for st in Status:
            assert not pode_transitar(t, st)


def test_qualquer_nao_terminal_pode_falhar_ou_ser_interrompido():
    for st in Status:
        if st in TERMINAIS or st is Status.INTERRUPTED:
            continue
        assert pode_transitar(st, Status.FAILED)
        assert pode_transitar(st, Status.INTERRUPTED)


def test_recuperacao_retoma_replaneja_ou_pede_ajuda():
    for st in (Status.QUEUED, Status.PLANNED, Status.AWAITING_APPROVAL, Status.FAILED):
        assert pode_transitar(Status.INTERRUPTED, st)


def test_transicao_invalida_levanta_erro():
    with pytest.raises(TransicaoInvalida, match="received -> completed"):
        novo().transitar(Status.COMPLETED, T1)


def test_concluir_sem_evidencia_e_proibido():
    req = novo().transitar(Status.CLASSIFIED, T1).transitar(Status.RUNNING, T1)
    with pytest.raises(TransicaoInvalida, match="evid"):
        req.transitar(Status.COMPLETED, T1, result={"ok": True})


def test_concluir_com_evidencia_nao_verificada_e_proibido():
    req = novo().transitar(Status.CLASSIFIED, T1).transitar(Status.RUNNING, T1)
    with pytest.raises(TransicaoInvalida, match="evid"):
        req.transitar(Status.COMPLETED, T1, result={"ok": True},
                      evidence=Evidence(verified=False, verification_method="teste"))


def test_falhar_exige_erro():
    with pytest.raises(TransicaoInvalida, match="erro"):
        novo().transitar(Status.FAILED, T1)
    req = novo().transitar(Status.FAILED, T1, error=ErrorInfo(code="x", message="deu ruim"))
    assert req.status is Status.FAILED


def test_cada_entrada_em_running_conta_uma_tentativa():
    req = novo().transitar(Status.CLASSIFIED, T1).transitar(Status.QUEUED, T1)
    req = req.transitar(Status.RUNNING, T1).transitar(Status.INTERRUPTED, T1)
    req = req.transitar(Status.QUEUED, T1).transitar(Status.RUNNING, T1)
    assert req.attempts == 2


def test_permissoes_so_mudam_ao_classificar():
    from app.core.contracts import Permissions
    dar = Permissions(calendar_write=True)
    req = novo().transitar(Status.CLASSIFIED, T1, permissions=dar)
    assert req.permissions.calendar_write is True
    with pytest.raises(TransicaoInvalida, match="classificar"):
        req.transitar(Status.QUEUED, T1, permissions=Permissions(external_send=True))


def test_transitar_nao_aceita_campo_qualquer():
    with pytest.raises(TypeError):
        novo().transitar(Status.CLASSIFIED, T1, status="completed")


def test_json_com_historico_incoerente_e_recusado():
    req = novo().transitar(Status.CLASSIFIED, T1)
    dados = req.model_dump(mode="json", by_alias=True)
    dados["status"] = "running"
    with pytest.raises(ValidationError, match="histórico"):
        TaskRequest.model_validate(dados)


def test_json_concluido_sem_evidencia_e_recusado():
    dados = novo().model_dump(mode="json", by_alias=True)
    dados["status"] = "completed"
    with pytest.raises(ValidationError):
        TaskRequest.model_validate(dados)


# ---------------------------------------------------------------- resposta
def test_resposta_a_partir_do_pedido_concluido():
    req = novo()
    for i, st in enumerate(CAMINHO_P1):
        extra = {"result": {"message": "Lembrete criado"}, "evidence": PROVA} if st is Status.COMPLETED else {}
        req = req.transitar(st, T1, **extra)
    resp = TaskResponse.de_pedido(req, agent="secretario")
    assert resp.status is Status.COMPLETED
    assert resp.completed_at == T1
    assert resp.evidence.verified is True
    dados = resp.model_dump(mode="json")
    assert set(dados) == {"protocol_version", "request_id", "agent", "status", "completed_at",
                          "result", "evidence", "next_action", "error"}


def test_resposta_de_pedido_em_andamento_nao_tem_data_de_conclusao():
    resp = TaskResponse.de_pedido(novo().transitar(Status.CLASSIFIED, T1), agent="secretario")
    assert resp.completed_at is None
