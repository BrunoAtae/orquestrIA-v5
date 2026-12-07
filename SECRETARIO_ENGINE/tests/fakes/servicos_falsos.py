"""Google (token, Agenda e Gmail) de mentira, no formato do transporte HTTP. Nunca tocam a rede."""
from __future__ import annotations

import base64
import email
import json
import urllib.parse
from typing import Optional


class ServidorFalso:
    def __init__(self):
        self.eventos: dict[str, dict] = {}
        self.rascunhos: dict[str, dict] = {}
        self.enviadas: dict[str, dict] = {}
        self.recebidas: dict[str, dict] = {}  # caixa de entrada (formato da API: payload.headers, snippet)
        self.ultima_busca: str = ""
        self.tarefas: dict[str, dict] = {}
        self.chamadas: list[tuple[str, str]] = []
        self.token_valido = True
        self.cair_depois_de: Optional[str] = None  # "evento", "email", "tarefa": efeito feito, resposta perdida
        self._n = 0

    def _id(self, prefixo: str) -> str:
        self._n += 1
        return f"{prefixo}{self._n}"

    @staticmethod
    def _ok(dados, status=200):
        return status, json.dumps(dados).encode()

    def _cair(self, qual: str):
        if self.cair_depois_de == qual:
            self.cair_depois_de = None
            from app.integrations.base import IntegracaoErro
            raise IntegracaoErro("tempo_esgotado", "resposta perdida")

    def __call__(self, metodo, url, headers, corpo, timeout):
        u = urllib.parse.urlparse(url)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        caminho = u.netloc + u.path
        self.chamadas.append((metodo, caminho))
        dados = json.loads(corpo) if corpo and headers.get("Content-Type", "").startswith("application/json") else None

        if caminho == "oauth2.googleapis.com/token":
            if not self.token_valido:
                return 400, json.dumps({"error": "invalid_grant", "error_description": "Token has been expired"}).encode()
            return self._ok({"access_token": "AT-SECRETO", "expires_in": 3600})

        if "googleapis.com" in caminho:
            auth = headers.get("Authorization", "")
            if "googleapis.com" in caminho and auth != "Bearer AT-SECRETO":
                return 401, b'{"error": "unauthorized"}'

        # ---- Agenda
        base_ev = "www.googleapis.com/calendar/v3/calendars/primary/events"
        if caminho == base_ev and metodo == "POST":
            if dados["id"] in self.eventos:
                return 409, b'{"error": {"code": 409, "message": "duplicate"}}'
            ev = {**dados, "status": "confirmed", "htmlLink": f"https://cal/{dados['id']}"}
            self.eventos[dados["id"]] = ev
            self._cair("evento")
            return self._ok(ev)
        if caminho == base_ev and metodo == "GET":
            return self._ok({"items": list(self.eventos.values())})
        if caminho.startswith(base_ev + "/") and metodo == "PATCH":
            eid = urllib.parse.unquote(caminho.rsplit("/", 1)[1])
            if eid not in self.eventos:
                return 404, b'{"error": "not found"}'
            self.eventos[eid].update(dados)
            return self._ok(self.eventos[eid])
        if caminho.startswith(base_ev + "/") and metodo == "GET":
            eid = urllib.parse.unquote(caminho.rsplit("/", 1)[1])
            return self._ok(self.eventos[eid]) if eid in self.eventos else (404, b'{"error": "not found"}')

        # ---- Gmail
        gm = "gmail.googleapis.com/gmail/v1/users/me"
        if caminho == f"{gm}/drafts" and metodo == "POST":
            did = self._id("d")
            self.rascunhos[did] = {"id": did, "message": {"id": self._id("m")}}
            return self._ok(self.rascunhos[did])
        if caminho.startswith(f"{gm}/drafts/"):
            did = caminho.rsplit("/", 1)[1]
            return self._ok(self.rascunhos[did]) if did in self.rascunhos else (404, b"{}")
        if caminho == f"{gm}/messages/send":
            msg = email.message_from_bytes(base64.urlsafe_b64decode(dados["raw"]))
            mid = self._id("m")
            self.enviadas[mid] = {"id": mid, "labelIds": ["SENT"], "message_id": msg["Message-ID"],
                                  "to": msg["To"], "subject": msg["Subject"]}
            self._cair("email")
            return self._ok({"id": mid, "labelIds": ["SENT"]})
        if caminho == f"{gm}/messages" and metodo == "GET":
            if "rfc822msgid:" not in q.get("q", ""):  # busca na caixa de entrada
                self.ultima_busca = q.get("q", "")
                ids = list(self.recebidas)[:int(q.get("maxResults", 100))]
                return self._ok({"messages": [{"id": i} for i in ids]} if ids else {"resultSizeEstimate": 0})
            alvo = q.get("q", "").split("rfc822msgid:")[1].split()[0]
            achou = [{"id": m["id"]} for m in self.enviadas.values() if m["message_id"] == alvo]
            return self._ok({"messages": achou} if achou else {})
        if caminho.startswith(f"{gm}/messages/"):
            mid = caminho.rsplit("/", 1)[1]
            if mid in self.recebidas:
                return self._ok(self.recebidas[mid])
            return self._ok(self.enviadas[mid]) if mid in self.enviadas else (404, b"{}")

        return 404, b'{"error": "rota falsa desconhecida"}'


def integracoes_falsas(servidor: ServidorFalso, conectado: bool = True, fuso_nome: str = "America/Sao_Paulo"):
    from app.integrations.base import CofreMemoria, Http
    from app.integrations.calendar import AgendaGoogle
    from app.integrations.gmail import Gmail
    from app.integrations.google_auth import CHAVE_CLIENTE, CHAVE_REFRESH, GoogleAuth
    dados = {}
    if conectado:
        dados = {CHAVE_CLIENTE: json.dumps({"client_id": "cid", "client_secret": "CS-SECRETO"}),
                 CHAVE_REFRESH: "RT-SECRETO"}
    cofre = CofreMemoria(dados)
    auth = GoogleAuth(cofre, http=None)
    auth.http = Http(transporte=servidor, segredos=auth._segredos)
    return {"agenda": AgendaGoogle(auth, fuso_nome=fuso_nome), "gmail": Gmail(auth)}, cofre
