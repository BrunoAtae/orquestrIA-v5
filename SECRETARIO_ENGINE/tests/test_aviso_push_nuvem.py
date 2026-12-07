"""F3, Tarefa 5: o aviso push sai do servidor da nuvem (não mais do PC).

Supabase de mentira (PostgrestFalso) para a tabela `dispositivos`; Google e Firebase de mentira (`Google`).
"""
from __future__ import annotations

import base64
import json
import logging
from urllib.parse import urlparse

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.api.avisos_nuvem import ENV_CONTA_B64, AvisadorNuvem, montar_avisador
from app.nuvem.aviso_push import AvisoErro, ler_conta_de_texto
from app.nuvem.postgrest import ClientePostgrest
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.nuvem_api import HA, A, B, nuvem  # noqa: F401 - fixture

URL = "https://abcdefghijklmnop.supabase.co"
SEGREDO = "Seu saldo no banco é R$ 12.345,67 e a senha do cofre é 9876"
TOKEN_A1 = "aparelho-de-A-um-" + "a" * 30
TOKEN_A2 = "aparelho-de-A-dois-" + "b" * 30
TOKEN_B = "aparelho-de-B-" + "c" * 30


@pytest.fixture(scope="module")
def chave_pem():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                           serialization.NoEncryption()).decode()


@pytest.fixture
def conta_json(chave_pem):
    return json.dumps({"type": "service_account", "project_id": "orquestria-teste",
                       "client_email": "push@orquestria-teste.iam.gserviceaccount.com", "private_key": chave_pem})


class Google:
    """Google (passe) e Firebase (envio) de mentira."""

    def __init__(self, mortos=()):
        self.mortos = set(mortos)
        self.enviados: list[dict] = []

    def __call__(self, metodo, url, cab, corpo):
        u = urlparse(url)
        if u.netloc == "oauth2.googleapis.com":
            return 200, json.dumps({"access_token": "ya29.passe", "expires_in": 3600}).encode()
        if u.netloc == "fcm.googleapis.com":
            msg = json.loads(corpo)["message"]
            if msg["token"] in self.mortos:
                return 404, json.dumps({"error": {"status": "NOT_FOUND", "details": [
                    {"errorCode": "UNREGISTERED"}]}}).encode()
            self.enviados.append(msg)
            return 200, b'{"name":"projects/x/messages/1"}'
        raise AssertionError(f"chamada inesperada: {metodo} {url}")


def _cadastrar(falso, dono, token):
    falso.tabela("dispositivos").append({"dono": dono, "token": token})


def _avisador(conta_json, falso, google):
    cliente = ClientePostgrest(URL, "chave-servico", transporte=falso)
    return AvisadorNuvem(ler_conta_de_texto(conta_json), cliente, transporte=google)


# ---------------------------------------------------------------- conta
def test_conta_de_texto_valida_igual_ao_arquivo(conta_json):
    assert ler_conta_de_texto(conta_json).projeto == "orquestria-teste"
    with pytest.raises(AvisoErro) as e:
        ler_conta_de_texto('{"type": "outra_coisa"}')
    assert "conta de serviço" in str(e.value)
    with pytest.raises(AvisoErro):
        ler_conta_de_texto("isto não é json")


# ---------------------------------------------------------------- envio
def test_avisa_so_os_aparelhos_do_dono(conta_json):
    falso, google = PostgrestFalso(), Google()
    for dono, tok in ((A, TOKEN_A1), (A, TOKEN_A2), (B, TOKEN_B)):
        _cadastrar(falso, dono, tok)
    n = _avisador(conta_json, falso, google).avisar(A, "O Secretário respondeu", "Toque para abrir a conversa.")
    assert n == 2
    assert sorted(m["token"] for m in google.enviados) == sorted([TOKEN_A1, TOKEN_A2])


def test_token_morto_e_apagado(conta_json):
    falso, google = PostgrestFalso(), Google(mortos=[TOKEN_A1])
    _cadastrar(falso, A, TOKEN_A1)
    _cadastrar(falso, A, TOKEN_A2)
    _cadastrar(falso, B, TOKEN_A1)  # o mesmo endereço com outro dono não é apagado por engano
    n = _avisador(conta_json, falso, google).avisar(A, "t", "x")
    assert n == 1
    restantes = {(d["dono"], d["token"]) for d in falso.tabela("dispositivos")}
    assert restantes == {(A, TOKEN_A2), (B, TOKEN_A1)}


def test_sem_aparelho_nao_chama_o_google(conta_json):
    falso, google = PostgrestFalso(), Google()
    assert _avisador(conta_json, falso, google).avisar(A, "t", "x") == 0
    assert google.enviados == []


def test_sem_conta_firebase_desliga_sem_derrubar(caplog):
    caplog.set_level(logging.INFO, logger="secretario.nuvem")
    assert montar_avisador({}, cliente=object()) is None
    linhas = [r for r in caplog.records if "aviso no celular" in r.getMessage().lower()]
    assert len(linhas) == 1 and "desligado" in linhas[0].getMessage()


def test_conta_b64_errada_desliga_com_motivo_sem_mostrar_conteudo(caplog):
    caplog.set_level(logging.INFO, logger="secretario.nuvem")
    texto = base64.b64encode(b'{"type": "service_account", "private_key": "SEGREDO-PRIVADO"}').decode()
    assert montar_avisador({ENV_CONTA_B64: texto}, cliente=object()) is None
    assert "SEGREDO-PRIVADO" not in caplog.text
    assert montar_avisador({ENV_CONTA_B64: "@@@não é base64@@@"}, cliente=object()) is None


def test_conta_b64_certa_liga(conta_json):
    texto = base64.b64encode(conta_json.encode()).decode()
    av = montar_avisador({ENV_CONTA_B64: texto}, cliente=object())
    assert isinstance(av, AvisadorNuvem)


# ---------------------------------------------------------------- rotas /v1/dispositivos
def test_put_e_delete_dispositivo_gravam_com_o_dono_do_login(nuvem):  # noqa: F811
    r = nuvem.cli.put("/v1/dispositivos", json={"token": TOKEN_A1}, headers=HA)
    assert r.status_code == 204
    r = nuvem.cli.put("/v1/dispositivos", json={"token": TOKEN_A1}, headers=HA)  # repetir não duplica
    assert r.status_code == 204
    assert [(d["dono"], d["token"]) for d in nuvem.falso.tabela("dispositivos")] == [(A, TOKEN_A1)]
    assert nuvem.cli.put("/v1/dispositivos", json={"token": TOKEN_A2, "dono": B}, headers=HA).status_code == 400
    assert nuvem.cli.put("/v1/dispositivos", json={"token": "curto"}, headers=HA).status_code == 400
    assert nuvem.cli.put("/v1/dispositivos", json={"token": TOKEN_A2}).status_code == 401
    r = nuvem.cli.request("DELETE", "/v1/dispositivos", json={"token": TOKEN_A1}, headers=HA)
    assert r.status_code == 204
    assert nuvem.falso.tabela("dispositivos") == []


def test_delete_nao_apaga_aparelho_de_outro(nuvem):  # noqa: F811
    _cadastrar(nuvem.falso, B, TOKEN_B)
    r = nuvem.cli.request("DELETE", "/v1/dispositivos", json={"token": TOKEN_B}, headers=HA)
    assert r.status_code == 204
    assert [(d["dono"], d["token"]) for d in nuvem.falso.tabela("dispositivos")] == [(B, TOKEN_B)]


# ---------------------------------------------------------------- motor avisa
def test_aviso_nao_leva_texto_da_conversa(nuvem, conta_json):  # noqa: F811
    from app.api.avisos_nuvem import ligar_avisos
    google = Google()
    _cadastrar(nuvem.falso, A, TOKEN_A1)
    av = _avisador(conta_json, nuvem.falso, google)
    ligar_avisos(nuvem.motor, av)
    r = nuvem.cli.post("/v1/mensagens", json={"texto": SEGREDO}, headers=HA)
    assert r.status_code == 202
    nuvem.girar()
    assert len(google.enviados) == 1
    tudo = json.dumps(google.enviados, ensure_ascii=False)
    assert "12.345" not in tudo and "9876" not in tudo and "Recebi" not in tudo
    assert google.enviados[0]["notification"]["title"] == "O Secretário respondeu"
    nuvem.girar()  # pedido já terminado: não avisa de novo
    assert len(google.enviados) == 1


def test_pedido_que_espera_ok_avisa_com_titulo_proprio(nuvem, conta_json):  # noqa: F811
    from app.api.avisos_nuvem import TITULO_OK, ligar_avisos
    google = Google()
    _cadastrar(nuvem.falso, A, TOKEN_A1)
    ligar_avisos(nuvem.motor, _avisador(conta_json, nuvem.falso, google))
    from app.core.contracts import Status
    req = nuvem.arm.estado.criar("test_approval", {"texto": "x"}, origem="app_nuvem", quando=nuvem.relogio(),
                                 dono=A, espaco=nuvem.falso.tabela("espacos")[0]["id"])
    nuvem.girar()
    assert nuvem.arm.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL
    assert [m["notification"]["title"] for m in google.enviados] == [TITULO_OK]


def test_pedido_de_outra_origem_nao_avisa(nuvem, conta_json):  # noqa: F811
    from app.api.avisos_nuvem import ligar_avisos
    google = Google()
    _cadastrar(nuvem.falso, A, TOKEN_A1)
    ligar_avisos(nuvem.motor, _avisador(conta_json, nuvem.falso, google))
    nuvem.arm.estado.criar("conversa_nuvem", {"texto": "oi"}, origem="agendador", quando=nuvem.relogio(),
                           dono=A, espaco=nuvem.falso.tabela("espacos")[0]["id"])
    nuvem.girar()
    assert google.enviados == []


def test_firebase_fora_nao_derruba_o_motor(nuvem, conta_json):  # noqa: F811
    from app.api.avisos_nuvem import ligar_avisos
    from app.core.contracts import Status

    def quebrado(*_a):
        raise OSError("rede caiu")
    _cadastrar(nuvem.falso, A, TOKEN_A1)
    ligar_avisos(nuvem.motor, _avisador(conta_json, nuvem.falso, quebrado))
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA)
    nuvem.girar()
    assert nuvem.arm.estado.carregar(r.json()["request_id"]).status is Status.COMPLETED
