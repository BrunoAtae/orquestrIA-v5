"""Gmail (API REST v1). Novo na v3 (a v2 só tinha SMTP nas rotinas).

- Rascunho (P1) e envio (P2: só com aprovação presa ao conteúdo exato).
- Cada mensagem leva um Message-ID derivado do request_id. Antes de repetir um envio, o Python
  procura esse Message-ID na caixa (`rfc822msgid:`): se já saiu, não manda de novo.
"""
from __future__ import annotations

import base64
from email.message import EmailMessage
from email.utils import formatdate
from typing import Optional

from app.integrations.base import Http
from app.integrations.google_auth import GoogleAuth

BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


def message_id(request_id: str) -> str:
    return f"<{request_id.lower()}@secretario-v3.local>"


def montar_mime(para: str, assunto: str, corpo: str, mid: str) -> str:
    m = EmailMessage()
    m["To"] = para
    m["Subject"] = assunto
    m["Message-ID"] = mid
    m["Date"] = formatdate(localtime=True)
    m.set_content(corpo)
    return base64.urlsafe_b64encode(m.as_bytes()).decode("ascii")


class Gmail:
    def __init__(self, auth: GoogleAuth, http: Optional[Http] = None):
        self.auth = auth
        self.http = http or auth.http

    def conectado(self) -> bool:
        return self.auth.conectado()

    def criar_rascunho(self, para: str, assunto: str, corpo: str, mid: str) -> dict:
        return self.http.chamar("POST", f"{BASE}/drafts", headers=self.auth.cabecalho(),
                                json_corpo={"message": {"raw": montar_mime(para, assunto, corpo, mid)}})

    def rascunho(self, draft_id: str) -> dict:
        return self.http.chamar("GET", f"{BASE}/drafts/{draft_id}", headers=self.auth.cabecalho(),
                                params={"format": "metadata"})

    def enviar(self, para: str, assunto: str, corpo: str, mid: str) -> dict:
        return self.http.chamar("POST", f"{BASE}/messages/send", headers=self.auth.cabecalho(),
                                json_corpo={"raw": montar_mime(para, assunto, corpo, mid)})

    def mensagem(self, msg_id: str) -> dict:
        return self.http.chamar("GET", f"{BASE}/messages/{msg_id}", headers=self.auth.cabecalho(),
                                params={"format": "metadata"})

    def caixa(self, consulta: str, limite: int = 20) -> list[dict]:
        """Mensagens que batem com a busca do Gmail, só com cabeçalhos e o trecho inicial (snippet).
        Só lê (escopo gmail.readonly): não marca como lida nem mexe em nada."""
        r = self.http.chamar("GET", f"{BASE}/messages", headers=self.auth.cabecalho(),
                             params={"q": consulta, "maxResults": limite})
        saida = []
        for item in (r.get("messages") or [])[:limite]:
            m = self.http.chamar("GET", f"{BASE}/messages/{item['id']}", headers=self.auth.cabecalho(),
                                 params={"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
            cab = {h.get("name", "").lower(): h.get("value", "")
                   for h in (m.get("payload") or {}).get("headers") or []}
            rotulos = m.get("labelIds") or []
            saida.append({"id": m.get("id", item["id"]), "de": cab.get("from", ""), "assunto": cab.get("subject", ""),
                          "trecho": m.get("snippet", ""), "nao_lido": "UNREAD" in rotulos,
                          "importante": "IMPORTANT" in rotulos})
        return saida

    def buscar_enviada(self, mid: str) -> Optional[dict]:
        """A mensagem com este Message-ID já está na caixa (enviada)? Devolve-a, ou None."""
        r = self.http.chamar("GET", f"{BASE}/messages", headers=self.auth.cabecalho(),
                             params={"q": f"rfc822msgid:{mid} in:sent", "maxResults": 5})
        itens = r.get("messages") or []
        return self.mensagem(itens[0]["id"]) if itens else None
