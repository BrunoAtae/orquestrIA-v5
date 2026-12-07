"""scripts/conectar_conta_nuvem.py: conecta a conta pelo PC, contra o servidor montado igual ao Railway."""
import importlib.util
import json
import urllib.parse
from pathlib import Path

from tests.nuvem_api import A
from tests.nuvem_f7 import srv  # noqa: F401 - fixture

CAMINHO = Path(__file__).resolve().parents[2] / "scripts" / "conectar_conta_nuvem.py"
spec = importlib.util.spec_from_file_location("conectar_conta_nuvem", CAMINHO)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

SERV, SUPA = "https://orq.up.railway.app", "https://abc.supabase.co"


def _rodar(srv, prov="google", senha="certa", respostas=None):  # noqa: F811
    vistos, saida = [], []

    def pedir(metodo, url, cab, corpo):
        vistos.append((metodo, url, dict(cab)))
        if url.startswith(SUPA + "/auth/v1/token"):
            dados = json.loads(corpo)
            assert cab["apikey"] == "publica"
            if dados["password"] != "certa":
                return 400, b'{"error":"invalid_grant","error_description":"Invalid login credentials"}'
            return 200, b'{"access_token":"tok-a"}'
        caminho = url.removeprefix(SERV)
        r = srv.cli.request(metodo, caminho, headers=cab)
        return r.status_code, r.content

    def navegador(link):            # a pessoa escolhe a conta e permite
        state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(link).query))["state"]
        srv.cli.get(f"/v1/integracoes/{prov}/retorno", params={"code": srv.web.pessoa_autoriza(A), "state": state})

    entradas = iter(respostas or [SERV + "/vivo", SUPA + "/rest/v1/", "publica", "eu@x.com", ""])
    codigo = mod.principal(["x", prov], pedir=pedir, perguntar=lambda _m: next(entradas),
                           senha_oculta=lambda _m: senha, abrir=navegador, mostrar=saida.append)
    return codigo, "\n".join(saida), vistos


def test_conecta_google_de_ponta_a_ponta(srv):  # noqa: F811
    codigo, saida, vistos = _rodar(srv)
    assert codigo == 0 and "Conectado! Google" in saida
    assert vistos[0][1] == SUPA + "/auth/v1/token?grant_type=password"     # /rest/v1 colado foi limpo
    assert all("certa" not in saida for _ in [0])                         # a senha nunca aparece


def test_senha_errada(srv):  # noqa: F811
    codigo, saida, _ = _rodar(srv, senha="errada")
    assert codigo == 1 and "E-mail ou senha errados" in saida


def test_provedor_desconhecido(srv):  # noqa: F811
    saida = []
    assert mod.principal(["x", "orkut"], mostrar=saida.append) == 2


def test_spotify_tambem(srv):  # noqa: F811
    codigo, saida, _ = _rodar(srv, prov="spotify")
    assert codigo == 0 and "Conectado! Spotify" in saida


def test_conversar_pergunta_a_agenda(srv):  # noqa: F811
    from datetime import datetime
    from tests.nuvem_api import BR
    _rodar(srv)                                                    # conecta o Google primeiro
    srv.relogio.agora = datetime(2026, 12, 4, 10, 0, tzinfo=BR)
    srv.web.agenda[A] = [{"id": "e1", "summary": "Dentista", "start": {"dateTime": "2026-12-05T09:00:00-03:00"},
                          "end": {"dateTime": "2026-12-05T10:00:00-03:00"}}]
    saida = []
    entradas = iter([SERV, SUPA, "publica", "eu@x.com", "o que tenho amanhã?", ""])

    def pedir(metodo, url, cab, corpo):
        if url.startswith(SUPA):
            return 200, b'{"access_token":"tok-a"}'
        r = srv.cli.request(metodo, url.removeprefix(SERV), headers=cab, content=corpo)
        return r.status_code, r.content

    codigo = mod.principal(["x", "conversar"], pedir=pedir, perguntar=lambda _m: next(entradas),
                           senha_oculta=lambda _m: "certa", mostrar=saida.append, dormir=lambda _s: srv.girar())
    texto = "\n".join(saida)
    assert codigo == 0 and "Secretário:" in texto and "Dentista" in texto, texto
