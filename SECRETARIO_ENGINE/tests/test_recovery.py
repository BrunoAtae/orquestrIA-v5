"""Recuperação: o que ficou pela metade é retomado sem repetir efeito, ou pede ajuda."""
from app.core.contracts import Status, TaskType
from app.core.idempotency import DiarioDeEfeitos
from app.motor import montar
from app.workers.recovery import MOTIVO_PARADA, MOTIVO_QUEDA


def _ate_running(motor, relogio, payload=None):
    """Simula a queda: deixa o pedido em RUNNING no disco, como se o processo tivesse morrido."""
    req = motor.estado.criar("test_echo", payload or {"texto": "x"}, "cli", relogio())
    req = motor.orquestrador.avancar(req)  # QUEUED
    return motor.estado.salvar(req.transitar(Status.RUNNING, relogio(), "tentativa 1"))


def _rodar_tudo(motor):
    while motor.orquestrador.ciclo():
        pass


def test_queda_em_running_e_retomada(cfg, motor, relogio):
    req = _ate_running(motor, relogio)
    novo = montar(cfg, relogio=relogio)  # "religou o programa"
    resumo = novo.recuperacao.na_partida()
    assert resumo.interrompidos == [req.request_id] and resumo.retomados == [req.request_id]
    _rodar_tudo(novo)
    req = novo.estado.carregar(req.request_id)
    assert req.status is Status.COMPLETED
    assert "interrupted" in [h.para.value for h in req.history]
    assert req.attempts == 2


def test_queda_depois_do_efeito_nao_repete_o_efeito(cfg, motor, relogio):
    req = _ate_running(motor, relogio)
    # a tentativa 1 escreveu a linha e confirmou, depois caiu na espera
    arq = cfg.pasta_trabalho / f"{req.request_id}.txt"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(f"{req.request_id}|x\n", encoding="utf-8")
    d = DiarioDeEfeitos(motor.estado.pasta_efeitos, req.request_id, relogio)
    d.passo("escrever", lambda: {"arquivo": str(arq)})
    novo = montar(cfg, relogio=relogio)
    novo.recuperacao.na_partida()
    _rodar_tudo(novo)
    req = novo.estado.carregar(req.request_id)
    assert req.status is Status.COMPLETED
    assert arq.read_text(encoding="utf-8").count(req.request_id) == 1


def test_queda_no_meio_do_efeito_confere_antes(cfg, motor, relogio):
    req = _ate_running(motor, relogio)
    # a tentativa 1 marcou "iniciado", escreveu a linha e caiu antes de confirmar
    d = DiarioDeEfeitos(motor.estado.pasta_efeitos, req.request_id, relogio)
    d._marcar("escrever", d.INICIADO)
    arq = cfg.pasta_trabalho / f"{req.request_id}.txt"
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(f"{req.request_id}|x\n", encoding="utf-8")
    novo = montar(cfg, relogio=relogio)
    novo.recuperacao.na_partida()
    _rodar_tudo(novo)
    req = novo.estado.carregar(req.request_id)
    assert req.status is Status.COMPLETED
    assert arq.read_text(encoding="utf-8").count(req.request_id) == 1


def test_tentativas_esgotadas_pedem_ajuda(cfg, motor, relogio):
    req = _ate_running(motor, relogio)
    for _ in range(2):  # mais duas quedas (3 no total, contando a da partida)
        req = motor.estado.salvar(req.transitar(Status.INTERRUPTED, relogio(), MOTIVO_QUEDA + " durante 'running'"))
        req = motor.estado.salvar(req.transitar(Status.QUEUED, relogio()))
        req = motor.estado.salvar(req.transitar(Status.RUNNING, relogio()))
    assert req.attempts == 3
    resumo = montar(cfg, relogio=relogio).recuperacao.na_partida()
    assert resumo.pediram_ajuda == [req.request_id]
    assert "decisão" in resumo.texto()
    assert motor.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL


def test_efeito_incerto_pede_ajuda_e_aprovacao_libera(cfg, motor, relogio):
    class SemConferencia:
        def __init__(self):
            self.vezes = 0

        def executar(self, req, ctx):
            def enviar():
                self.vezes += 1
                return {"enviado": True}
            return ctx.diario.passo("enviar", enviar)  # sem verificar: não dá para conferir

        def verificar(self, req, resultado, ctx):
            from app.core.contracts import Evidence
            return Evidence(verified=True, verification_method="teste")

    t = SemConferencia()
    motor.orquestrador.executor.tarefas[TaskType.TEST_ECHO] = t
    req = _ate_running(motor, relogio)
    DiarioDeEfeitos(motor.estado.pasta_efeitos, req.request_id, relogio)._marcar("enviar", "iniciado")
    motor.estado.salvar(req.transitar(Status.INTERRUPTED, relogio(), "queda"))
    req = motor.estado.carregar(req.request_id)
    motor.estado.salvar(req.transitar(Status.QUEUED, relogio()))
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert req.status is Status.AWAITING_APPROVAL and t.vezes == 0  # não repetiu às cegas
    motor.aprovacoes.decidir(req, True, "usuario", relogio())
    _rodar_tudo(motor)
    assert motor.estado.carregar(req.request_id).status is Status.COMPLETED
    assert t.vezes == 1


def test_ctrl_c_no_meio_da_tarefa_nao_gasta_tentativa(cfg, motor, relogio):
    class AperteiCtrlC:
        def executar(self, req, ctx):
            raise KeyboardInterrupt

        def verificar(self, req, resultado, ctx):
            raise AssertionError

    motor.orquestrador.executor.tarefas[TaskType.TEST_ECHO] = AperteiCtrlC()
    req = motor.estado.criar("test_echo", {"texto": "x"}, "cli", relogio())
    for _ in range(5):  # cinco Ctrl+C seguidos
        import pytest
        with pytest.raises(KeyboardInterrupt):
            while motor.orquestrador.ciclo():
                pass
        atual = motor.estado.carregar(req.request_id)
        assert atual.status is Status.INTERRUPTED
        assert atual.history[-1].motivo.startswith(MOTIVO_PARADA)
        motor.recuperacao.na_partida()  # "religou"
        assert motor.estado.carregar(req.request_id).status is Status.QUEUED  # nunca pede ajuda por isso
    del motor.orquestrador.executor.tarefas[TaskType.TEST_ECHO]
    from app.workers.tarefas_teste import EcoTeste
    motor.orquestrador.executor.tarefas[TaskType.TEST_ECHO] = EcoTeste()
    _rodar_tudo(motor)
    assert motor.estado.carregar(req.request_id).status is Status.COMPLETED


def test_sem_nada_pela_metade(cfg, relogio):
    assert montar(cfg, relogio=relogio).recuperacao.na_partida().texto() == "Nada ficou pela metade."
