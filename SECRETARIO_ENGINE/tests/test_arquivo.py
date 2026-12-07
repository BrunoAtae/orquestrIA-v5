"""Arquivamento a cada 7 dias: pedidos terminados há mais de 7 dias saem da pasta ativa (decisão de 24/11/2026)."""
from datetime import timedelta

from app.core.contracts import Status
from app.motor import arquivamento_vencido


def _concluir(motor, texto="x"):
    req = motor.estado.criar("test_echo", {"texto": texto}, "cli", motor.relogio())
    while motor.orquestrador.ciclo():
        pass
    return motor.estado.carregar(req.request_id)


def test_arquiva_so_terminados_e_antigos(motor, relogio):
    velho = _concluir(motor, "velho")
    assert velho.status is Status.COMPLETED
    aguardando = motor.orquestrador.avancar(motor.estado.criar("test_approval", {"texto": "p2"}, "cli", relogio()))
    relogio.andar(days=8)
    novo = _concluir(motor, "novo")

    movidos = motor.estado.arquivar(antes_de=relogio() - timedelta(days=7))

    assert movidos == [velho.request_id]
    ativos = {r.request_id for r in motor.estado.listar()}
    assert ativos == {aguardando.request_id, novo.request_id}  # pendente nunca é arquivado, mesmo velho
    destino = motor.estado.pasta_arquivo / "2026-11"
    assert (destino / "requests" / f"{velho.request_id}.json").exists()
    assert (destino / "effects" / f"{velho.request_id}.json").exists()   # o diário vai junto
    assert not (motor.estado.pasta_efeitos / f"{velho.request_id}.json").exists()


def test_arquivado_continua_consultavel(motor, relogio):
    velho = _concluir(motor)
    relogio.andar(days=8)
    motor.estado.arquivar(antes_de=relogio() - timedelta(days=7))
    assert motor.estado.carregar(velho.request_id) == velho


def test_aprovacoes_vao_junto(motor, relogio):
    req = motor.orquestrador.avancar(motor.estado.criar("test_approval", {"texto": "p2"}, "cli", relogio()))
    motor.aprovacoes.decidir(req, False, "usuario", relogio())
    motor.orquestrador.avancar(req)  # negado -> FAILED
    relogio.andar(days=8)
    assert motor.estado.arquivar(antes_de=relogio() - timedelta(days=7)) == [req.request_id]
    assert not list(motor.estado.pasta_aprovacoes.glob(f"{req.request_id}.*"))
    assert len(list((motor.estado.pasta_arquivo / "2026-11" / "approvals").glob(f"{req.request_id}.*"))) == 2


def test_numeracao_do_dia_considera_o_arquivo(motor, relogio):
    velho = _concluir(motor)
    motor.estado.arquivar(antes_de=relogio() + timedelta(seconds=1))  # força arquivar hoje
    novo = motor.estado.criar("test_echo", {"texto": "y"}, "cli", relogio())
    assert novo.request_id != velho.request_id


def test_arquivo_nao_e_anomalia_e_nada_some(motor, relogio):
    _concluir(motor)
    relogio.andar(days=8)
    motor.estado.arquivar(antes_de=relogio() - timedelta(days=7))
    assert motor.estado.anomalias() == []
    assert motor.estado.contagem() == {}
    assert motor.estado.contagem_arquivo() == 1


def test_quando_arquivar():
    from datetime import datetime, timezone
    agora = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert arquivamento_vencido(None, agora, 7) is True
    assert arquivamento_vencido((agora - timedelta(days=6)).isoformat(), agora, 7) is False
    assert arquivamento_vencido((agora - timedelta(days=7)).isoformat(), agora, 7) is True
    assert arquivamento_vencido("lixo", agora, 7) is True
