"""F7, Tarefa 2: conectar pelo navegador (OAuth web). O "state" é assinado, preso ao dono, vale 10 min e é de uso único."""
import json
import urllib.parse
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from app.integrations.cofre_nuvem import CofreSupabase
from app.integrations.oauth_web import ConectorOAuth, OAuthErro
from app.nuvem.postgrest import ClientePostgrest
from tests.armazens import A, B, E, E2
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.fakes.web_falsa import WebFalsa

CHAVE = Fernet.generate_key().decode()
ENV = {"ORQUESTRIA_CHAVE_COFRE": CHAVE, "ORQUESTRIA_URL_PUBLICA": "https://orq.up.railway.app",
       "GOOGLE_CLIENT_ID": "gid.apps.googleusercontent.com", "GOOGLE_CLIENT_SECRET": "gsegredo",
       "SPOTIFY_CLIENT_ID": "sid", "SPOTIFY_CLIENT_SECRET": "ssegredo"}


class Rel:
    def __init__(self):
        self.agora = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.agora


@pytest.fixture
def base():
    falso = PostgrestFalso()
    for uid, esp in ((A, E), (B, E2)):
        falso.tabela("espacos").append({"id": esp, "tipo": "pessoal", "nome": "Pessoal"})
        falso.tabela("membros").append({"espaco": esp, "usuario": uid, "papel": "dono"})
    web = WebFalsa(falso)
    cli = ClientePostgrest("https://x.supabase.co", "chave", transporte=web)
    rel = Rel()
    return web, cli, rel, ConectorOAuth(cli, ENV, transporte=web, relogio=rel)


def _params(url):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))


def test_conectar_devolve_url_com_escopos_minimos(base):
    _web, _cli, _rel, con = base
    url = con.url_conectar(A, E, "google")
    p = _params(url)
    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert set(p["scope"].split()) == {"https://www.googleapis.com/auth/calendar.events",
                                       "https://www.googleapis.com/auth/gmail.readonly"}
    assert "gmail.send" not in url and "gmail.compose" not in url
    assert p["access_type"] == "offline" and p["prompt"] == "consent" and p["code_challenge_method"] == "S256"
    assert p["redirect_uri"] == "https://orq.up.railway.app/v1/integracoes/google/retorno"
    assert "gsegredo" not in url
    sp = _params(con.url_conectar(A, E, "spotify"))
    assert set(sp["scope"].split()) == {"user-read-playback-state", "user-modify-playback-state",
                                        "playlist-read-private", "user-top-read", "user-read-recently-played"}


def test_retorno_grava_no_cofre_do_dono_do_state(base):
    web, cli, _rel, con = base
    state = _params(con.url_conectar(A, E, "google"))["state"]
    code = web.pessoa_autoriza(A)
    assert con.retorno("google", code, state) == A
    refresh = CofreSupabase(cli, A, E, "google", CHAVE).ler("google_refresh")
    assert refresh and web.refresh[refresh] == A
    assert CofreSupabase(cli, B, E2, "google", CHAVE).ler("google_refresh") is None
    conexao = web.falso.tabela("conexoes")[0]
    assert (conexao["dono"], conexao["provedor"], conexao["situacao"]) == (A, "google", "ok")
    assert conexao["conta_exibicao"].endswith("@gmail.com") and "token" not in json.dumps(conexao)


def test_spotify_troca_codigo_com_basic(base):
    web, cli, _rel, con = base
    state = _params(con.url_conectar(B, E2, "spotify"))["state"]
    con.retorno("spotify", web.pessoa_autoriza(B), state)
    assert CofreSupabase(cli, B, E2, "spotify", CHAVE).ler("spotify_refresh")
    assert web.falso.tabela("conexoes")[0]["conta_exibicao"].startswith("Spotify de")


def test_state_de_outro_dono_recusado(base):
    web, _cli, _rel, con = base
    state = _params(con.url_conectar(A, E, "google"))["state"]
    partes = state.split(".")
    forjado = ".".join([partes[0].replace(A, B) if A in partes[0] else partes[0], partes[1]])
    import base64
    carga = json.loads(base64.urlsafe_b64decode(partes[0] + "=" * (-len(partes[0]) % 4)))
    carga["d"] = B
    forjado = base64.urlsafe_b64encode(json.dumps(carga).encode()).decode().rstrip("=") + "." + partes[1]
    with pytest.raises(OAuthErro):
        con.retorno("google", web.pessoa_autoriza(B), forjado)
    with pytest.raises(OAuthErro):
        con.retorno("spotify", web.pessoa_autoriza(A), state)          # provedor diferente
    assert web.falso.tabela("credenciais_integracao") == []


def test_state_usado_duas_vezes_recusado(base):
    web, _cli, _rel, con = base
    state = _params(con.url_conectar(A, E, "google"))["state"]
    con.retorno("google", web.pessoa_autoriza(A), state)
    with pytest.raises(OAuthErro, match="(?i)de novo"):
        con.retorno("google", web.pessoa_autoriza(A), state)


def test_state_vencido_recusado(base):
    web, _cli, rel, con = base
    state = _params(con.url_conectar(A, E, "google"))["state"]
    rel.agora += timedelta(minutes=11)
    with pytest.raises(OAuthErro, match="(?i)venceu"):
        con.retorno("google", web.pessoa_autoriza(A), state)


def test_retorno_erro_nao_mostra_detalhe(base):
    web, _cli, _rel, con = base
    state = _params(con.url_conectar(A, E, "google"))["state"]
    with pytest.raises(OAuthErro) as e:
        con.retorno("google", "code-que-nao-existe", state)
    assert "invalid_grant" not in str(e.value) and "gsegredo" not in str(e.value)
    assert "Não deu certo" in str(e.value) or "tente" in str(e.value).lower()


def test_provedor_sem_variaveis_desligado(base):
    web, cli, rel, _con = base
    con = ConectorOAuth(cli, {k: v for k, v in ENV.items() if not k.startswith("SPOTIFY")}, transporte=web,
                        relogio=rel)
    assert con.ligado("google") and not con.ligado("spotify")
    with pytest.raises(OAuthErro, match="(?i)configurado"):
        con.url_conectar(A, E, "spotify")


def test_desconectar_google_revoga_e_apaga(base):
    web, cli, _rel, con = base
    con.retorno("google", web.pessoa_autoriza(A), _params(con.url_conectar(A, E, "google"))["state"])
    refresh = CofreSupabase(cli, A, E, "google", CHAVE).ler("google_refresh")
    con.desconectar(A, E, "google")
    assert refresh in web.revogados
    assert web.falso.tabela("credenciais_integracao") == [] and web.falso.tabela("conexoes") == []


@pytest.mark.parametrize("colado", ["orq.up.railway.app", " https://orq.up.railway.app/ ", "http://orq.up.railway.app",
                                    "https://orq.up.railway.app/vivo", "https://orq.up.railway.app/v1/"])
def test_url_publica_colada_torta_vira_https(base, colado):
    """O Google recusa retorno sem https ("doesn't comply with OAuth 2.0 policy"): o endereço é arrumado."""
    web, cli, rel, _con = base
    con = ConectorOAuth(cli, {**ENV, "ORQUESTRIA_URL_PUBLICA": colado}, transporte=web, relogio=rel)
    assert con.redirect_uri("google") == "https://orq.up.railway.app/v1/integracoes/google/retorno"
