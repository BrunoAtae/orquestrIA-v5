"""Login do Google (OAuth para "App para computador"), sem bibliotecas do Google.

- `GoogleAuth.token()`: devolve um token de acesso válido, renovando com o refresh token do cofre.
- `autorizar()`: só para o script de conexão (o USUÁRIO roda): abre o navegador, recebe o código em
  127.0.0.1 (PKCE) e grava no cofre o cliente e o refresh token. Nada disso vai para o Vault.
Atenção (P-01): app do Google em modo "Teste" faz o refresh token vencer em 7 dias.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import threading
import time
import urllib.parse
import webbrowser
from typing import Optional

from app.integrations.base import Cofre, Http, IntegracaoErro

URL_TOKEN = "https://oauth2.googleapis.com/token"
URL_AUTORIZAR = "https://accounts.google.com/o/oauth2/v2/auth"
ESCOPOS = ["https://www.googleapis.com/auth/calendar.events",
           "https://www.googleapis.com/auth/gmail.compose",
           "https://www.googleapis.com/auth/gmail.readonly"]
CHAVE_CLIENTE = "google_cliente"   # {"client_id", "client_secret"}
CHAVE_REFRESH = "google_refresh"


def cliente_do_credentials_json(texto: str) -> dict:
    """Lê o credentials.json baixado do Google Cloud (tipo 'installed')."""
    try:
        d = json.loads(texto)
        c = d.get("installed") or d.get("web") or {}
        return {"client_id": str(c["client_id"]), "client_secret": str(c["client_secret"])}
    except (ValueError, KeyError, TypeError) as e:
        raise IntegracaoErro("credenciais", "credentials.json inválido (esperado o tipo 'App para computador').") from e


class GoogleAuth:
    """`cliente` ({"client_id", "client_secret"}): na nuvem (F7) vem das variáveis do servidor, e o cofre guarda só o
    refresh token de cada usuário. Sem `cliente` (PC), lê do cofre como sempre."""

    def __init__(self, cofre: Cofre, http: Optional[Http] = None, relogio=time.time, cliente: Optional[dict] = None):
        self.cofre = cofre
        self._cliente = dict(cliente) if cliente else None
        self.http = http or Http(segredos=self._segredos)
        self._relogio = relogio
        self._acesso: Optional[str] = None
        self._vence_em = 0.0

    def _cliente_txt(self) -> Optional[str]:
        return json.dumps(self._cliente) if self._cliente else self.cofre.ler(CHAVE_CLIENTE)

    def _segredos(self) -> list:
        s = [self._acesso]
        try:
            cli = json.loads(self._cliente_txt() or "{}")
            s += [cli.get("client_secret"), self.cofre.ler(CHAVE_REFRESH)]
        except (ValueError, OSError):
            pass
        return [x for x in s if x]

    def conectado(self) -> bool:
        try:
            return bool(self._cliente_txt() and self.cofre.ler(CHAVE_REFRESH))
        except Exception:  # noqa: BLE001 - cofre travado: trata como não conectado
            return False

    def token(self) -> str:
        if self._acesso and self._relogio() < self._vence_em - 60:
            return self._acesso
        cli_txt, refresh = self._cliente_txt(), self.cofre.ler(CHAVE_REFRESH)
        if not cli_txt or not refresh:
            raise IntegracaoErro("nao_conectada", "O Google ainda não foi conectado (rode scripts/conectar_google.py).")
        cli = json.loads(cli_txt)
        try:
            r = self.http.chamar("POST", URL_TOKEN, form={
                "client_id": cli["client_id"], "client_secret": cli["client_secret"],
                "refresh_token": refresh, "grant_type": "refresh_token"})
        except IntegracaoErro as e:
            if e.status in (400, 401):  # invalid_grant: venceu (modo Teste: 7 dias) ou foi revogado
                raise IntegracaoErro("credenciais", "A conexão com o Google venceu ou foi revogada. "
                                     "Rode scripts/conectar_google.py de novo.", status=e.status) from None
            raise
        self._acesso = str(r["access_token"])
        self._vence_em = self._relogio() + float(r.get("expires_in", 3600))
        return self._acesso

    def cabecalho(self) -> dict:
        return {"Authorization": f"Bearer {self.token()}"}


def autorizar(cofre: Cofre, credentials_json: str, abrir=webbrowser.open, cliente_http: Optional[Http] = None,
              espera_s: float = 300) -> list[str]:
    """Fluxo de consentimento no navegador. Devolve os escopos concedidos."""
    cli = cliente_do_credentials_json(credentials_json)
    verificador = secrets.token_urlsafe(64)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    estado = secrets.token_urlsafe(16)
    recebido: dict = {}

    class _Resp(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            recebido.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Pronto. Pode fechar esta aba e voltar ao terminal.".encode("utf-8"))

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), _Resp)
    redirect = f"http://127.0.0.1:{srv.server_port}/"
    url = URL_AUTORIZAR + "?" + urllib.parse.urlencode({
        "client_id": cli["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(ESCOPOS), "access_type": "offline", "prompt": "consent", "state": estado,
        "code_challenge": desafio, "code_challenge_method": "S256"})
    linha = threading.Thread(target=srv.handle_request, daemon=True)
    linha.start()
    abrir(url)
    linha.join(espera_s)
    srv.server_close()
    if recebido.get("state") != estado or "code" not in recebido:
        raise IntegracaoErro("credenciais", f"Autorização não concluída ({recebido.get('error', 'sem resposta')}).")
    http_ = cliente_http or Http()
    r = http_.chamar("POST", URL_TOKEN, form={
        "client_id": cli["client_id"], "client_secret": cli["client_secret"], "code": recebido["code"],
        "code_verifier": verificador, "grant_type": "authorization_code", "redirect_uri": redirect})
    if not r.get("refresh_token"):
        raise IntegracaoErro("credenciais", "O Google não devolveu refresh token (tente de novo).")
    cofre.gravar(CHAVE_CLIENTE, json.dumps(cli))
    cofre.gravar(CHAVE_REFRESH, r["refresh_token"])
    return str(r.get("scope", "")).split()
