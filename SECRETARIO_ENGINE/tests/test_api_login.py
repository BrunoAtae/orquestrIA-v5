"""F3 Tarefa 2: login da API pelo Supabase Auth."""
import json

import pytest

from app.api.login_nuvem import ConferidorLogin, LoginErro

URL = "https://teste.supabase.co"
UID = "0b6f3c1e-1111-4a2b-9c3d-00000000000a"


class Auth:
    def __init__(self, status=200, uid=UID, erro=None):
        self.status, self.uid, self.erro, self.chamadas = status, uid, erro, []

    def __call__(self, metodo, url, cab, corpo):
        self.chamadas.append((metodo, url, dict(cab)))
        if self.erro:
            raise self.erro
        return self.status, json.dumps({"id": self.uid, "email": "x@y"}).encode()


class Relogio:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_token_valido_devolve_uuid():
    a = Auth()
    c = ConferidorLogin(URL, "publica", a)
    assert c.usuario("passe-bom") == UID
    metodo, url, cab = a.chamadas[0]
    assert (metodo, url) == ("GET", URL + "/auth/v1/user")
    assert cab["apikey"] == "publica" and cab["Authorization"] == "Bearer passe-bom"


def test_token_vencido_401():
    with pytest.raises(LoginErro) as e:
        ConferidorLogin(URL, "publica", Auth(status=401)).usuario("velho")
    assert e.value.codigo == "login_vencido"


@pytest.mark.parametrize("auth", [Auth(status=503), Auth(erro=OSError("rede")), Auth(status=200, uid="")])
def test_auth_fora_do_ar_nao_deixa_passar(auth):
    with pytest.raises(LoginErro) as e:
        ConferidorLogin(URL, "publica", auth).usuario("passe")
    assert e.value.codigo == "login_indisponivel"


def test_token_vazio_e_sem_login():
    with pytest.raises(LoginErro) as e:
        ConferidorLogin(URL, "publica", Auth()).usuario("")
    assert e.value.codigo == "sem_login"


def test_cache_nao_guarda_token_em_claro():
    c = ConferidorLogin(URL, "publica", Auth())
    c.usuario("passe-secreto-123")
    assert all("passe-secreto-123" not in str(k) for k in c._cache)
    assert "passe-secreto-123" not in repr(c._cache)


def test_cache_expira_em_60s():
    a, rel = Auth(), Relogio()
    c = ConferidorLogin(URL, "publica", a, relogio=rel)
    c.usuario("p")
    c.usuario("p")
    assert len(a.chamadas) == 1
    rel.t += 61
    c.usuario("p")
    assert len(a.chamadas) == 2


def test_falha_nao_fica_no_cache():
    a = Auth(status=401)
    c = ConferidorLogin(URL, "publica", a)
    for _ in range(2):
        with pytest.raises(LoginErro):
            c.usuario("p")
    assert len(a.chamadas) == 2
