from app.core.contracts import TaskType
from app.core.router import Consultar, NovoPedido, Responder, Roteador


def test_comandos_exatos_dispensam_modelo():
    r = Roteador()
    assert r.decidir("/teste café") == NovoPedido(TaskType.TEST_ECHO, {"texto": "café"})
    assert r.decidir("/teste_aprovacao x") == NovoPedido(TaskType.TEST_APPROVAL, {"texto": "x"})
    assert r.decidir("/status") == Consultar("status")
    assert r.decidir("/status req-20261124-0001") == Consultar("pedido", "REQ-20261124-0001")
    assert r.decidir("/status@MeuBot") == Consultar("status")
    assert isinstance(r.decidir("/status xyz"), Responder)
    assert isinstance(r.decidir("/teste"), Responder)
    assert isinstance(r.decidir("/naoexiste"), Responder)


def test_texto_livre_sem_tradutor_nao_executa():
    d = Roteador().decidir("me lembra de pagar a conta")
    assert isinstance(d, Responder) and "Nada foi executado" in d.texto


def test_texto_livre_vai_para_o_tradutor():
    r = Roteador(interpretar_livre=lambda t: NovoPedido(TaskType.TEST_ECHO, {"texto": t}))
    assert r.decidir("oi") == NovoPedido(TaskType.TEST_ECHO, {"texto": "oi"})
