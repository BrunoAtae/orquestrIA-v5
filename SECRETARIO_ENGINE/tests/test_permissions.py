"""Permissões fixas e aprovações (PERMISSOES.md)."""
import pytest

from app.core.contracts import Status, TaskType
from app.core.permissions import REGRAS, Nivel, PermissaoErro, Situacao, conceder, nivel


def test_todo_tipo_tem_regra():
    assert set(REGRAS) == set(TaskType)


def test_niveis_fixos():
    assert nivel(TaskType.TEST_READ) is Nivel.P0
    assert nivel(TaskType.TEST_ECHO) is Nivel.P1
    assert nivel(TaskType.TEST_APPROVAL) is Nivel.P2
    assert nivel(TaskType.CREATE_REMINDER) is Nivel.P1  # PERMISSOES.md: criar lembrete é P1
    assert conceder(TaskType.CREATE_REMINDER).calendar_write is True
    assert conceder(TaskType.TEST_ECHO).external_send is False


def _aguardando(motor, relogio, payload=None):
    req = motor.estado.criar("test_approval", payload or {"texto": "x"}, "cli", relogio())
    return motor.orquestrador.avancar(req)


def test_p2_para_em_aguardando_aprovacao(motor, relogio):
    req = _aguardando(motor, relogio)
    assert req.status is Status.AWAITING_APPROVAL
    assert motor.aprovacoes.situacao(req, relogio())[0] is Situacao.PENDENTE


def test_clique_repetido_nao_decide_duas_vezes(motor, relogio):
    req = _aguardando(motor, relogio)
    d1 = motor.aprovacoes.decidir(req, True, "usuario", relogio())
    d2 = motor.aprovacoes.decidir(req, False, "usuario", relogio())
    assert (d1.ja_existia, d2.ja_existia) == (False, True)
    assert d2.aprovado is True  # o segundo clique não muda nada


def test_aprovacao_expira(motor, relogio):
    req = _aguardando(motor, relogio)
    relogio.andar(hours=169)
    assert motor.aprovacoes.situacao(req, relogio())[0] is Situacao.EXPIRADO
    req = motor.orquestrador.avancar(req)
    assert req.status is Status.FAILED and req.error.code == "aprovacao_expirada"


def test_decisao_depois_do_prazo_nao_vale(motor, relogio):
    req = _aguardando(motor, relogio)
    relogio.andar(hours=200)
    with pytest.raises(PermissaoErro, match="venceu"):  # recusa já no clique (revisão de 03/12/2026)
        motor.aprovacoes.decidir(req, True, "usuario", relogio())
    assert motor.aprovacoes.situacao(req, relogio())[0] is Situacao.EXPIRADO


def test_decisao_dada_no_prazo_continua_valendo_depois(motor, relogio):
    req = _aguardando(motor, relogio)
    motor.aprovacoes.decidir(req, True, "usuario", relogio())
    relogio.andar(hours=200)
    assert motor.aprovacoes.decidir(req, True, "usuario", relogio()).ja_existia  # clique repetido: mesma decisão
    assert motor.aprovacoes.situacao(req, relogio())[0] is Situacao.APROVADO


def test_aprovacao_presa_ao_conteudo(motor, relogio):
    req = _aguardando(motor, relogio)
    with pytest.raises(PermissaoErro, match="conteúdo mudou"):
        motor.aprovacoes.decidir(req, True, "usuario", relogio(), hash_visto="outro")


def test_conteudo_alterado_no_disco_nao_e_executado(motor, relogio):
    req = _aguardando(motor, relogio)
    motor.aprovacoes.decidir(req, True, "usuario", relogio())
    arq = motor.estado.caminho(req.request_id)
    arq.write_text(arq.read_text(encoding="utf-8").replace('"texto": "x"', '"texto": "outra coisa"'),
                   encoding="utf-8")
    req = motor.orquestrador.avancar(motor.estado.carregar(req.request_id))
    assert req.status is Status.FAILED and req.error.code == "conteudo_alterado"


def test_negado_vira_failed(motor, relogio):
    req = _aguardando(motor, relogio)
    motor.aprovacoes.decidir(req, False, "usuario", relogio())
    req = motor.orquestrador.avancar(req)
    assert req.status is Status.FAILED and req.error.code == "aprovacao_negada"


def test_decidir_fora_de_aguardando_e_erro(motor, relogio):
    req = motor.estado.criar("test_echo", {"texto": "x"}, "cli", relogio())
    with pytest.raises(PermissaoErro, match="não está aguardando"):
        motor.aprovacoes.decidir(req, True, "usuario", relogio())
