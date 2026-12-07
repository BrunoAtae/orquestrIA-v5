"""Google Agenda (API REST v3). Origem: agenda.py da v2 (id derivado do pedido, 409 = já existia).

Idempotência: o id do evento é derivado do request_id. Criar de novo devolve 409 e o evento existente,
então uma queda no meio nunca cria dois eventos (lição da V1.3.1).
"""
from __future__ import annotations

import hashlib
import urllib.parse
from datetime import date, datetime
from typing import Any, Optional

from app.integrations.base import Http, IntegracaoErro
from app.integrations.google_auth import GoogleAuth

BASE = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


def id_evento(request_id: str) -> str:
    """O Google aceita 5 a 1024 caracteres de a-v e 0-9 (hexadecimal serve)."""
    return "sec3" + hashlib.sha1(request_id.encode()).hexdigest()[:28]


class AgendaGoogle:
    def __init__(self, auth: GoogleAuth, http: Optional[Http] = None, fuso_nome: str = "America/Sao_Paulo"):
        self.auth = auth
        self.http = http or auth.http
        self.fuso_nome = fuso_nome

    def conectada(self) -> bool:
        return self.auth.conectado()

    def criar(self, id_google: str, titulo: str, inicio: datetime | date, fim: datetime | date,
              descricao: str = "", recorrencia: Optional[list[str]] = None) -> dict:
        """`recorrencia`: regras RRULE do Google (ex.: ["RRULE:FREQ=DAILY"]) para evento que se repete."""
        def campo(v):
            return ({"dateTime": v.isoformat(), "timeZone": self.fuso_nome} if isinstance(v, datetime)
                    else {"date": v.isoformat()})
        corpo: dict[str, Any] = {"id": id_google, "summary": titulo, "start": campo(inicio), "end": campo(fim),
                                 "reminders": {"useDefault": True}}
        if descricao:
            corpo["description"] = descricao
        if recorrencia:
            corpo["recurrence"] = list(recorrencia)
        try:
            ev = self.http.chamar("POST", BASE, json_corpo=corpo, headers=self.auth.cabecalho(),
                                  params={"sendUpdates": "none"})
            ev["_ja_existia"] = False
            return ev
        except IntegracaoErro as e:
            if e.status != 409:
                raise
        ev = self.evento(id_google)  # já existia (resposta perdida antes da queda, por exemplo)
        if ev.get("status") == "cancelled":
            raise IntegracaoErro("conflito", "Esse lembrete já foi criado e depois apagado no Google.")
        ev["_ja_existia"] = True
        return ev

    def mudar_recorrencia(self, id_google: str, recorrencia: list[str]) -> dict:
        """Troca a regra de repetição (usado para encerrar: a regra ganha UNTIL). Não apaga o evento."""
        return self.http.chamar("PATCH", f"{BASE}/{urllib.parse.quote(id_google)}", headers=self.auth.cabecalho(),
                                json_corpo={"recurrence": list(recorrencia)}, params={"sendUpdates": "none"})

    def evento(self, id_google: str) -> dict:
        return self.http.chamar("GET", f"{BASE}/{urllib.parse.quote(id_google)}", headers=self.auth.cabecalho())

    def eventos(self, inicio: datetime, fim: datetime, limite: int = 50) -> list[dict]:
        r = self.http.chamar("GET", BASE, headers=self.auth.cabecalho(), params={
            "timeMin": inicio.isoformat(), "timeMax": fim.isoformat(), "singleEvents": "true",
            "orderBy": "startTime", "maxResults": limite})
        return [e for e in r.get("items", []) if e.get("status") != "cancelled"]
