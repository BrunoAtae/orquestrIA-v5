"""Fixtures da F7: servidor montado igual ao Railway, com Supabase, Google e Spotify de mentira (WebFalsa)."""
import urllib.parse

import pytest
from cryptography.fernet import Fernet

from app.servidor_nuvem import montar_nuvem
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.fakes.web_falsa import WebFalsa
from tests.nuvem_api import ENV, HA, A, LoginFalso, Relogio, cfg_nuvem, semear_espacos

ENV_F7 = {**ENV, "ORQUESTRIA_CHAVE_COFRE": Fernet.generate_key().decode(),
          "ORQUESTRIA_URL_PUBLICA": "https://orq.up.railway.app", "GOOGLE_CLIENT_ID": "gid",
          "GOOGLE_CLIENT_SECRET": "gsegredo", "SPOTIFY_CLIENT_ID": "sid", "SPOTIFY_CLIENT_SECRET": "ssegredo"}


@pytest.fixture
def srv(tmp_path):
    from fastapi.testclient import TestClient
    falso = PostgrestFalso()
    semear_espacos(falso)
    web = WebFalsa(falso)
    rel = Relogio()
    motor, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=ENV_F7, transporte=web, login=LoginFalso(),
                                    relogio=rel)

    class S:
        def girar(self, n=4):
            for _ in range(n):
                laco.volta()

        def pedido(self, tipo, payload, dono=A, espaco=None):
            from tests.armazens import E, E2
            esp = espaco or (E if dono == A else E2)
            req = motor.estado.criar(tipo, payload, "app_nuvem", rel(), dono=dono, espaco=esp)
            self.girar()
            return motor.estado.carregar(req.request_id)

        def mensagem(self, texto, cab=HA):
            r = self.cli.post("/v1/mensagens", json={"texto": texto}, headers=cab)
            assert r.status_code == 202, r.text
            self.girar()
            return motor.estado.carregar(r.json()["request_id"])

    s = S()
    s.web, s.falso, s.cli, s.motor, s.laco, s.app, s.relogio = web, falso, TestClient(app), motor, laco, app, rel
    return s


def conectar(s, cab, prov="google", pessoa=A):
    r = s.cli.post(f"/v1/integracoes/{prov}/conectar", headers=cab)
    assert r.status_code == 200, r.text
    state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r.json()["url"]).query))["state"]
    return s.cli.get(f"/v1/integracoes/{prov}/retorno", params={"code": s.web.pessoa_autoriza(pessoa),
                                                                "state": state})
