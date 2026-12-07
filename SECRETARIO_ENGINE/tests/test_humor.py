"""P-56, Fase 2 (02/12/2026): registro de humor de 1 a 5, pelo Telegram e pelo app (porta do motor)."""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api import porta as mod_porta
from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido, Responder
from app.humor.registro import RegistroHumor, media_txt, nota_txt
from app.modulos.humor import frase_humor

SENHA = "h" * 43
BR = datetime(2026, 11, 24, 21, 0).astimezone().tzinfo


def _rodar(m, tipo, payload, origem="cli"):
    req = m.estado.criar(tipo, payload, origem=origem, quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


# ---------------------------------------------------------------- o caderno
def test_registra_e_nao_duplica_o_mesmo_pedido(cfg):
    reg = RegistroHumor(cfg.pasta_estado)
    quando = datetime(2026, 12, 2, 9, 30, tzinfo=BR)
    a = reg.registrar(4, "  cansado,   mas bem ", "REQ-1", quando)
    b = reg.registrar(4, "outra coisa", "REQ-1", quando)
    assert a == b and a.texto == "cansado, mas bem" and a.dia == "2026-12-02"
    assert len(reg.registros()) == 1
    with pytest.raises(ValueError):
        reg.registrar(6, "", "REQ-2", quando)


def test_media_e_ultimos_dias_por_script(cfg):
    reg = RegistroHumor(cfg.pasta_estado)
    hoje = date(2026, 12, 2)
    for i, (dias, nota) in enumerate([(0, 5), (0, 3), (3, 2), (6, 4), (7, 1), (40, 1)]):
        reg.registrar(nota, "", f"REQ-{i}", datetime.combine(hoje - timedelta(days=dias), datetime.min.time(),
                                                             tzinfo=BR) + timedelta(hours=8 + i))
    assert [r.nota for r in reg.ultimos_dias(hoje, 7)] == [3, 5, 2, 4]  # mais novo primeiro; 7 dias = hoje e 6 antes
    assert reg.media(hoje, 7) == 3.5
    assert reg.media(hoje, 30) == 3.0
    assert reg.media(date(2025, 1, 1), 7) is None
    assert media_txt(3.5) == "3,5" and media_txt(None) == "sem registros"
    assert nota_txt(4) == "🙂 4/5 (bem)"


# ---------------------------------------------------------------- Telegram
@pytest.mark.parametrize("frase,esperado", [
    ("humor 4", "/humor 4"),
    ("Humor 2 dormi mal", "/humor 2 dormi mal"),
    ("meu humor hoje é 3, dia corrido", "/humor 3 dia corrido"),
    ("humor: 5", "/humor 5"),
    ("o humor da Renata", None),
    ("humor 7", None),
    ("anota humor no bloco", None),
])
def test_frases(frase, esperado):
    assert frase_humor(frase) == esperado


def test_comando_vira_pedido_e_sozinho_mostra(motor):
    d = motor.roteador.decidir("/humor 4 cansado, mas bem")
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.HUMOR_REGISTRAR
    assert d.payload == {"nota": 4, "texto": "cansado, mas bem"}
    assert isinstance(motor.roteador.decidir("/humor 9"), Responder)
    vazio = motor.roteador.decidir("/humor")
    assert isinstance(vazio, Responder) and "Ainda não há humor" in vazio.texto


def test_registrar_pelo_motor_com_prova_e_resumo(motor):
    r = _rodar(motor, TaskType.HUMOR_REGISTRAR, {"nota": 4, "texto": "cansado, mas bem"})
    assert r.status is Status.COMPLETED and r.evidence.verified, r.error
    assert r.result["message"] == "Humor anotado: 🙂 4/5 (bem) · cansado, mas bem\nMédia dos últimos 7 dias: 4,0"
    _rodar(motor, TaskType.HUMOR_REGISTRAR, {"nota": 2})
    resumo = motor.roteador.decidir("/humor").texto
    assert "média 3,0" in resumo and "🙂 4 cansado, mas bem" in resumo and "🙁 2" in resumo


def test_segredo_nao_entra(motor):
    r = _rodar(motor, TaskType.HUMOR_REGISTRAR, {"nota": 3, "texto": "esqueci a senha do banco"})
    assert r.status is Status.FAILED and "segredo" in r.error.message
    assert RegistroHumor(motor.cfg.pasta_estado).registros() == []


@pytest.mark.parametrize("payload", [{"nota": 0}, {"nota": 6}, {"nota": 3, "texto": "x" * 301},
                                     {"nota": 3, "extra": 1}])
def test_payload_fechado(motor, payload):
    assert _rodar(motor, TaskType.HUMOR_REGISTRAR, payload).status is Status.FAILED


# ---------------------------------------------------------------- app (porta)
@pytest.fixture
def cliente(cfg, motor, monkeypatch):
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    monkeypatch.setattr(mod_porta, "agora", lambda fuso: motor.relogio())

    def girar(estado, rid, ate_s):
        for _ in range(8):
            motor.orquestrador.ciclo()
        return estado.carregar(rid)

    monkeypatch.setattr(mod_porta, "esperar_fim", girar)
    return TestClient(mod_porta.criar_app(cfg, 8766, SENHA), base_url="http://127.0.0.1:8766")


def _h(**extra):
    return {"Authorization": f"Bearer {SENHA}", **extra}


def test_app_registra_e_le(cliente, motor):
    r = cliente.post("/humor", headers=_h(), json={"nota": 5, "texto": "dia ótimo", "chave": "gesto-0001"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] and d["terminado"] and "😄 5/5" in d["mensagem"]
    assert motor.estado.carregar(d["pedido"]).from_ == "app"
    lido = cliente.get("/humor", headers=_h()).json()
    assert lido["media_7"] == 5.0 and lido["registros"][0]["texto"] == "dia ótimo"
    assert set(lido["registros"][0]) == {"id", "quando", "dia", "nota", "texto"}  # sem o número do pedido


def test_app_humor_pede_senha_json_e_corpo_fechado(cliente):
    assert cliente.get("/humor").status_code == 401
    assert cliente.post("/humor", json={"nota": 3, "chave": "gesto-0001"}).status_code == 401
    assert cliente.post("/humor", headers=_h(), json={"nota": 6, "chave": "gesto-0001"}).status_code == 422
    assert cliente.post("/humor", headers=_h(), json={"nota": 3, "chave": "gesto-0001",
                                                      "task_type": "pc_executar"}).status_code == 422
    r = cliente.post("/humor", headers=_h(**{"Content-Type": "text/plain"}),
                     content='{"nota": 3, "chave": "gesto-0001"}')
    assert r.status_code in (415, 422)


def test_app_humor_com_motor_desligado_nao_cria_pedido(cfg, cliente, monkeypatch):
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": False, "batida_ha_s": None})
    r = cliente.post("/humor", headers=_h(), json={"nota": 3, "chave": "gesto-0001"})
    assert r.status_code == 503
    assert not list((cfg.pasta_estado / "requests").glob("REQ-*.json"))


def test_humor_desligado_no_config_a_porta_recusa(tmp_path):
    from app.config import carregar_config
    cfg = carregar_config(arquivo=tmp_path / "nao_existe.toml",
                          sobrescrever={"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"),
                                        "modulos_desligados": ["humor"]})
    c = TestClient(mod_porta.criar_app(cfg, 8766, SENHA), base_url="http://127.0.0.1:8766")
    r = c.get("/humor", headers=_h())
    assert r.status_code == 404 and "desligado" in r.json()["detail"]
    assert c.post("/humor", headers=_h(), json={"nota": 3, "chave": "gesto-0001"}).status_code == 404
