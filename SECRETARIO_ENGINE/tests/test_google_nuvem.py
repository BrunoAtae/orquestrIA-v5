"""F7, Tarefa 3: Google Agenda de CADA usuário, pela nuvem (Google de mentira)."""
import json
import logging

from app.core.contracts import Status, TaskType
from app.core.permissions import REGRAS, Nivel
from tests.armazens import B
from tests.nuvem_f7 import conectar, srv  # noqa: F401 - fixture
from tests.nuvem_api import HA, HB, A

EVENTO = {"id": "ev1", "summary": "Dentista", "status": "confirmed",
          "start": {"dateTime": "2026-12-05T09:00:00-03:00"}, "end": {"dateTime": "2026-12-05T10:00:00-03:00"}}


def test_niveis():
    assert REGRAS[TaskType.INT_AGENDA_LER][0] is Nivel.P0
    assert REGRAS[TaskType.INT_AGENDA_CRIAR][0] is Nivel.P1


def test_agenda_le_com_token_do_dono(srv):  # noqa: F811
    conectar(srv, HA)
    srv.web.agenda[A] = [EVENTO]
    srv.web.agenda[B] = [{**EVENTO, "id": "evB", "summary": "Coisa de B"}]
    req = srv.pedido("int_agenda_ler", {"dia": "amanha"})
    assert req.status is Status.COMPLETED, req.error
    assert "09:00" in req.result["resposta"] and "Dentista" in req.result["resposta"]
    assert "Coisa de B" not in req.result["resposta"]
    chamadas = [c for c in srv.web.chamadas if "calendar" in c[1]]
    assert chamadas and all(srv.web.acesso[c[2]["Authorization"][7:]] == A for c in chamadas)


def test_agenda_vazia(srv):  # noqa: F811
    conectar(srv, HA)
    req = srv.pedido("int_agenda_ler", {"dia": "hoje"})
    assert req.status is Status.COMPLETED and "nada" in req.result["resposta"].lower()


def test_criar_evento_nao_duplica(srv):  # noqa: F811
    conectar(srv, HA)
    req = srv.pedido("int_agenda_criar", {"titulo": "Reunião", "inicio": "2026-12-05T15:00:00-03:00"})
    assert req.status is Status.COMPLETED, req.error
    assert req.evidence.verified and len(srv.web.agenda[A]) == 1
    from app.integrations.tarefas_agenda_nuvem import TarefaAgendaNuvem
    mod = next(m for m in srv.motor.modulos if m.nome == "integracoes_nuvem")
    r = TarefaAgendaNuvem(mod, TaskType.INT_AGENDA_CRIAR).executar(req, None)   # de novo (recuperação)
    assert r["ja_existia"] is True and len(srv.web.agenda[A]) == 1


def test_google_revogado_vira_reconectar(srv):  # noqa: F811
    conectar(srv, HA)
    srv.web.revogados.update(srv.web.refresh)          # a pessoa tirou o acesso na conta Google
    req = srv.pedido("int_agenda_ler", {"dia": "hoje"})
    assert req.status is Status.FAILED and "conecte de novo" in req.error.message
    assert srv.falso.tabela("conexoes")[0]["situacao"] == "reconectar"
    assert srv.cli.get("/v1/integracoes", headers=HA).json()[0]["situacao"] == "reconectar"
    assert any(x["situacao"] == "falhou" for x in srv.falso.tabela("registro_operacao"))


def test_dono_sem_conexao_frase_clara(srv):  # noqa: F811
    conectar(srv, HA)
    req = srv.pedido("int_agenda_ler", {"dia": "hoje"}, dono=B)
    assert req.status is Status.FAILED and "Conecte sua conta Google" in req.error.message


def test_payload_invalido(srv):  # noqa: F811
    req = srv.pedido("int_agenda_criar", {"titulo": "x", "inicio": "2026-12-05T15:00:00"})   # sem fuso
    assert req.status is Status.FAILED


def test_log_sem_token(srv, caplog):  # noqa: F811
    conectar(srv, HA)
    srv.web.revogados.update(srv.web.refresh)
    with caplog.at_level(logging.DEBUG):
        srv.pedido("int_agenda_ler", {"dia": "hoje"})
    tudo = caplog.text + json.dumps(srv.falso.tabela("registro_operacao"), default=str)
    for segredo in [*srv.web.refresh, *srv.web.acesso, "gsegredo"]:
        assert segredo not in tudo


def test_conversa_agenda_de_amanha(srv):  # noqa: F811
    conectar(srv, HA)
    srv.web.agenda[A] = [EVENTO]
    conversa = srv.mensagem("o que tenho amanhã?")
    assert "Dentista" in conversa.result["resposta"]
    conversa = srv.mensagem("o que tenho amanhã?", cab=HB)
    assert "Conecte sua conta Google" in conversa.result["resposta"]
