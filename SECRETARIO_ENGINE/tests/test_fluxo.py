"""Orquestrador + executor: os três caminhos do FLUXO.md, fila, falhas e provas."""
from app.core.contracts import Evidence, Status, TaskType
from app.workers import queue


def _rodar_tudo(motor, limite=50):
    for _ in range(limite):
        if not motor.orquestrador.ciclo():
            return
    raise AssertionError("não parou")


def _caminho(req):
    return [h.para.value for h in req.history]


def test_p0_leitura(motor, relogio):
    req = motor.estado.criar("test_read", {}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert _caminho(req) == ["classified", "running", "completed"]
    assert req.evidence.verified and req.result["contagem"]


def test_p1_eco(motor, relogio, cfg):
    req = motor.estado.criar("test_echo", {"texto": "olá"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert _caminho(req) == ["classified", "queued", "running", "verifying", "completed"]
    assert req.evidence.details["linhas_deste_pedido"] == 1
    assert (cfg.pasta_trabalho / f"{req.request_id}.txt").read_text(encoding="utf-8") == f"{req.request_id}|olá\n"


def test_p2_espera_aprovacao_e_depois_executa(motor, relogio):
    req = motor.estado.criar("test_approval", {"texto": "ok"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert req.status is Status.AWAITING_APPROVAL
    assert not motor.orquestrador.tem_trabalho_automatico()
    motor.aprovacoes.decidir(req, True, "usuario", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert _caminho(req) == ["classified", "planned", "awaiting_approval", "queued", "running",
                             "verifying", "completed"]


def test_p2_autoaprovado_nao_espera_e_fica_registrado(cfg, relogio):
    """Decisão do usuário (26/11/2026): com a chave ligada, P2 vai direto para a fila."""
    from app.core.permissions import MOTIVO_P2_AUTO
    from app.motor import montar
    cfg.dados["p2_autoaprovado"] = True
    motor = montar(cfg, relogio=relogio)
    req = motor.estado.criar("test_approval", {"texto": "ok"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert _caminho(req) == ["classified", "queued", "running", "verifying", "completed"]
    assert any(h.motivo == MOTIVO_P2_AUTO for h in req.history)


def test_p2_autoaprovado_e_o_padrao_da_config(tmp_path):
    from app.config import carregar_config
    assert carregar_config(arquivo=tmp_path / "nao_existe.toml").p2_autoaprovado is True


def test_tipo_sem_executor_falha_com_motivo(motor, relogio):
    from app.core.contracts import TaskType
    motor.orquestrador.executor.tarefas.pop(TaskType.CREATE_REMINDER)
    req = motor.estado.criar("create_reminder", {"description": "x", "date": "2026-11-25"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert req.status is Status.FAILED and req.error.code == "sem_executor"
    assert req.permissions.calendar_write is True  # dada pelo controlador ao classificar


def test_lembrete_sem_data_nao_e_inventado(motor, relogio):
    req = motor.estado.criar("create_reminder", {"description": "x"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert req.status is Status.FAILED and req.error.code == "payload_invalido"
    assert "falta a data" in req.error.message.lower()


def test_payload_invalido_falha(motor, relogio):
    req = motor.estado.criar("test_echo", {"textoo": "x"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert req.status is Status.FAILED and req.error.code == "payload_invalido"


def test_verificacao_reprovada_nao_conclui(motor, relogio):
    class Mentirosa:
        def executar(self, req, ctx):
            return {"message": "fiz"}

        def verificar(self, req, resultado, ctx):
            return Evidence(verified=False, verification_method="conferencia")

    motor.orquestrador.executor.tarefas[TaskType.TEST_ECHO] = Mentirosa()
    req = motor.estado.criar("test_echo", {"texto": "x"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert req.status is Status.FAILED and req.error.code == "verificacao_falhou"


def test_erro_vira_failed_sem_vazar_token(motor, relogio):
    token = "1234567890:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsawQ"

    class Quebra:
        def executar(self, req, ctx):
            raise RuntimeError(f"falhou em https://api.telegram.org/bot{token}/x")

        def verificar(self, req, resultado, ctx):
            raise AssertionError("não chega aqui")

    motor.orquestrador.executor.tarefas[TaskType.TEST_ECHO] = Quebra()
    req = motor.estado.criar("test_echo", {"texto": "x"}, "cli", relogio())
    _rodar_tudo(motor)
    req = motor.estado.carregar(req.request_id)
    assert req.status is Status.FAILED and req.error.code == "RuntimeError"
    assert token not in req.to_json()


def test_fila_respeita_prioridade_e_ordem(motor, relogio):
    e = motor.estado
    ids = []
    for texto, prio in [("a", "low"), ("b", "normal"), ("c", "high"), ("d", "normal")]:
        req = e.criar("test_echo", {"texto": texto}, "cli", relogio(), priority=prio)
        motor.orquestrador.avancar(req)  # até QUEUED
        ids.append(req.request_id)
        relogio.andar(seconds=1)
    ordem = [r.request_id for r in queue.ordenar(e.listar({Status.QUEUED}))]
    assert ordem == [ids[2], ids[1], ids[3], ids[0]]
