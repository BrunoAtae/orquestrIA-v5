"""F3, Tarefa 8: prova ponta a ponta do servidor da nuvem, montado igual ao Railway (montar_nuvem).

De mentira: só o Supabase (PostgrestFalso), o login (LoginFalso) e o Google/Firebase. O resto é o código de verdade:
API, motor, armazém do Supabase, Central de Atividades e aviso push.
"""
import base64
import json
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.contracts import Status
from app.servidor_nuvem import montar_nuvem
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.nuvem_api import ENV, HA, HB, A, B, LoginFalso, Relogio, cfg_nuvem, semear_espacos

SEGREDO = "minha senha do banco é 4321"
TOKEN_A = "celular-de-A-" + "a" * 30
TOKEN_B = "celular-de-B-" + "b" * 30


class Internet:
    """Supabase de mentira + Google/Firebase de mentira, num transporte só."""

    def __init__(self, falso):
        self.falso, self.push = falso, []

    def __call__(self, metodo, url, cab, corpo):
        host = urlparse(url).netloc
        if host == "oauth2.googleapis.com":
            return 200, json.dumps({"access_token": "ya29.x", "expires_in": 3600}).encode()
        if host == "fcm.googleapis.com":
            self.push.append(json.loads(corpo)["message"])
            return 200, b"{}"
        return self.falso(metodo, url, cab, corpo)


def _conta_b64():
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    conta = {"type": "service_account", "project_id": "p", "client_email": "e@p", "private_key": pem}
    return base64.b64encode(json.dumps(conta).encode()).decode()


def test_prova_ponta_a_ponta(tmp_path):
    from fastapi.testclient import TestClient
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    net = Internet(falso)
    env = {**ENV, "FIREBASE_CONTA_JSON_B64": _conta_b64()}
    motor, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=env, transporte=net, login=LoginFalso(), relogio=rel)
    cli = TestClient(app)

    # os dois celulares se cadastram
    assert cli.put("/v1/dispositivos", json={"token": TOKEN_A}, headers=HA).status_code == 204
    assert cli.put("/v1/dispositivos", json={"token": TOKEN_B}, headers=HB).status_code == 204

    # A manda mensagem; o motor processa (as voltas do laço, como no servidor)
    r = cli.post("/v1/mensagens", json={"texto": SEGREDO}, headers={**HA, "Idempotency-Key": "k-1"})
    assert r.status_code == 202
    rid = r.json()["request_id"]
    for _ in range(5):
        laco.volta()

    det = cli.get(f"/v1/pedidos/{rid}", headers=HA).json()
    assert det["status"] == Status.COMPLETED.value and det["resultado"]
    assert cli.get(f"/v1/pedidos/{rid}", headers=HB).status_code == 404

    # Central de Atividades: A vê, B não
    ativ_a = cli.get("/v1/atividades", headers=HA).json()
    assert [x["op_id"] for x in ativ_a] == [rid] and ativ_a[0]["situacao"] == "ok"
    assert cli.get("/v1/atividades", headers=HB).json() == []

    # push: só o celular de A, com texto fixo (nada da conversa)
    assert [m["token"] for m in net.push] == [TOKEN_A]
    assert net.push[0]["notification"]["title"] == "O Secretário respondeu"
    assert "4321" not in json.dumps(net.push, ensure_ascii=False)
    assert net.push[0]["data"]["request_id"] == rid
