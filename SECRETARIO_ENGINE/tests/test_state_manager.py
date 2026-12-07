"""Estado em JSON: criação sem colisão, gravação atômica, recusa de gravação desatualizada, anomalias."""
import pytest

from app.core.contracts import Status
from app.core.state_manager import EstadoErro
from app.utils.arquivos import criar_exclusivo, gravar_atomico


def test_gravar_atomico_e_criar_exclusivo(tmp_path):
    arq = tmp_path / "a" / "x.json"
    gravar_atomico(arq, "1")
    gravar_atomico(arq, "2")
    assert arq.read_text(encoding="utf-8") == "2"
    assert criar_exclusivo(tmp_path / "y.json", "um") is True
    assert criar_exclusivo(tmp_path / "y.json", "dois") is False
    assert (tmp_path / "y.json").read_text(encoding="utf-8") == "um"
    assert not list(tmp_path.rglob("*.tmp"))


def test_criar_numera_em_sequencia_por_dia(motor, relogio):
    e = motor.estado
    r1 = e.criar("test_echo", {"texto": "a"}, "cli", relogio())
    r2 = e.criar("test_echo", {"texto": "b"}, "cli", relogio())
    relogio.andar(days=1)
    r3 = e.criar("test_echo", {"texto": "c"}, "cli", relogio())
    assert (r1.request_id, r2.request_id, r3.request_id) == (
        "REQ-20261124-0001", "REQ-20261124-0002", "REQ-20261125-0001")
    assert e.carregar(r1.request_id) == r1


def test_criar_pula_numero_ja_ocupado(motor, relogio):
    (motor.estado.pasta_pedidos / "REQ-20261124-0001.json").write_text("ocupado", encoding="utf-8")
    # o arquivo "ocupado" é ilegível, mas o número 0001 já está tomado: o próximo é 0002
    assert motor.estado.criar("test_echo", {"texto": "a"}, "cli", relogio()).request_id == "REQ-20261124-0002"


def test_criar_sempre_sem_permissoes(motor, relogio):
    req = motor.estado.criar("create_reminder", {}, "telegram", relogio())
    assert req.permissions.calendar_write is False
    assert req.status is Status.RECEIVED


def test_mesma_chave_devolve_o_mesmo_pedido(motor, relogio):
    a = motor.estado.criar("test_echo", {"texto": "a"}, "telegram", relogio(), chave_idempotencia="tg:msg:42")
    b = motor.estado.criar("test_echo", {"texto": "a"}, "telegram", relogio(), chave_idempotencia="tg:msg:42")
    assert a.request_id == b.request_id
    assert len(motor.estado.listar()) == 1


def test_salvar_recusa_gravacao_desatualizada(motor, relogio):
    e = motor.estado
    req = e.criar("test_echo", {"texto": "a"}, "cli", relogio())
    e.salvar(req.transitar(Status.CLASSIFIED, relogio()))
    with pytest.raises(EstadoErro, match="desatualizada"):
        e.salvar(req.transitar(Status.FAILED, relogio(), error={"code": "x", "message": "y"}))
    assert e.carregar(req.request_id).status is Status.CLASSIFIED


def test_salvar_recusa_regravar_o_mesmo(motor, relogio):
    e = motor.estado
    req = e.salvar(e.criar("test_echo", {"texto": "a"}, "cli", relogio()).transitar(Status.CLASSIFIED, relogio()))
    with pytest.raises(EstadoErro):
        e.salvar(req)


def test_carregar_inexistente_e_ilegivel(motor):
    with pytest.raises(EstadoErro, match="não existe"):
        motor.estado.carregar("REQ-20261124-0099")
    (motor.estado.pasta_pedidos / "REQ-20261124-0098.json").write_text("{", encoding="utf-8")
    with pytest.raises(EstadoErro, match="ilegível"):
        motor.estado.carregar("REQ-20261124-0098")
    with pytest.raises(EstadoErro, match="inválido"):
        motor.estado.carregar("../../segredo")


def test_listar_filtra_e_ignora_ilegivel(motor, relogio):
    e = motor.estado
    a = e.criar("test_echo", {"texto": "a"}, "cli", relogio())
    e.salvar(e.criar("test_echo", {"texto": "b"}, "cli", relogio()).transitar(Status.CLASSIFIED, relogio()))
    (e.pasta_pedidos / "REQ-20261124-0050.json").write_text("lixo", encoding="utf-8")
    assert [r.request_id for r in e.listar({Status.RECEIVED})] == [a.request_id]
    assert len(e.listar()) == 2
    assert e.contagem() == {"received": 1, "classified": 1}


def test_anomalias_apontam_copia_de_conflito_do_drive(motor, relogio):
    e = motor.estado
    req = e.criar("test_echo", {"texto": "a"}, "cli", relogio())
    (e.pasta_pedidos / f"{req.request_id} (1).json").write_text(req.to_json(), encoding="utf-8")
    (e.pasta_pedidos / ".x.123.tmp").write_text("", encoding="utf-8")
    (e.pasta_pedidos / "REQ-20261124-0077.json").write_text("{", encoding="utf-8")
    texto = " | ".join(e.anomalias())
    assert "conflito" in texto and "(1)" in texto
    assert "temporário" in texto
    assert "ilegível" in texto
