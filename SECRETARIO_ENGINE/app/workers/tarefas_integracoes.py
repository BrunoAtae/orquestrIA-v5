"""Tarefas com efeito fora da máquina (Fase 6). Cada uma: executa, confere na própria API e registra.

| Tipo | Nível | Prova |
|---|---|---|
| create_reminder | P1 | o evento é lido de volta no Google Agenda (`calendar_api_confirmation`) |
| agenda_ler | P0 | leitura da API |
| email_rascunho | P1 | o rascunho é lido de volta no Gmail (`gmail_api_confirmation`) |
| email_enviar | P2 | a mensagem é lida de volta com o rótulo SENT (`gmail_api_confirmation`) |

Antes de repetir uma ação externa depois de queda, confere se a primeira valeu (PERMISSOES.md):
evento pelo id derivado do pedido; e-mail pelo Message-ID. E-mail sem
confirmação nem negativa clara: NÃO reenvia; pede a sua ajuda (EfeitoIncerto).
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.contracts import Evidence, TaskRequest
from app.core.idempotency import EfeitoIncerto
from app.integrations.base import IntegracaoErro
from app.integrations.calendar import AgendaGoogle, id_evento
from app.integrations.gmail import Gmail, message_id
from app.integrations.registro import registrar
from app.workers.executor import Contexto

_RE_EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[A-Za-z]{2,}$")


def _ler(caminho: Optional[str]) -> str:
    try:
        return Path(caminho).read_text(encoding="utf-8") if caminho else ""
    except OSError:
        return ""


def _so_se_existir(buscar):
    """Para o diário: devolve o achado, ou None se a API disser 'não existe' (404)."""
    try:
        return buscar()
    except IntegracaoErro as e:
        if e.codigo == "nao_encontrado":
            return None
        raise


# ---------------------------------------------------------------- lembrete (Google Agenda)
class PayloadLembrete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=1, max_length=500)
    date: str = Field(default="", validate_default=True)  # sem isto, data ausente passaria sem validar
    time: str = ""

    @field_validator("date")
    @classmethod
    def _data(cls, v: str) -> str:
        if not v:
            raise ValueError("falta a data do lembrete (não invento data; diga o dia)")
        date.fromisoformat(v)
        return v

    @field_validator("time")
    @classmethod
    def _hora(cls, v: str) -> str:
        if v:
            time.fromisoformat(v)
        return v


class TarefaLembrete:
    """Lembrete = item da lista do dia + alarme no Google Agenda (decisão do usuário, 25/11/2026).
    Sem agenda (`agenda=None`, módulo agenda desligado, P-53 de 30/11/2026): só o item da lista, com a hora guardada;
    o módulo lista avisa no Telegram quando a hora chega."""

    def __init__(self, agenda: Optional[AgendaGoogle], vault, fuso, lista=None):
        self.agenda, self.vault, self.fuso, self.lista = agenda, vault, fuso, lista

    def _janela(self, p: PayloadLembrete):
        dia = date.fromisoformat(p.date)
        if p.time:
            ini = datetime.combine(dia, time.fromisoformat(p.time), tzinfo=self.fuso)
            return ini, ini + timedelta(minutes=15)
        return dia, dia + timedelta(days=1)

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadLembrete.model_validate(req.payload)
        eid = id_evento(req.request_id)
        ini, fim = self._janela(p)

        def criar() -> dict:
            ev = self.agenda.criar(eid, p.description, ini, fim, descricao=f"Criado pelo Secretário ({req.request_id}).")
            return {"external_id": ev.get("id", eid), "link": ev.get("htmlLink", ""), "ja_existia": ev.get("_ja_existia")}

        if self.agenda is None:
            feito: dict = {}
        else:
            feito = ctx.diario.passo("criar_evento", criar,
                                     verificar=lambda: _so_se_existir(lambda: {"external_id": self.agenda.evento(eid)["id"],
                                                                              "link": "", "ja_existia": True}))
        quando = f"{date.fromisoformat(p.date):%d/%m/%Y}" + (f" às {p.time}" if p.time else " (dia inteiro)")
        arq = ctx.diario.passo("registro", lambda: str(registrar(self.vault, "LEMBRETES", req.request_id,
                                                                    f"{p.description} — {quando}", ctx.relogio())), verificar=lambda: None)
        if self.lista is not None:  # o mesmo item aparece na lista do dia (repetir não duplica)
            texto = f"{p.description} (às {p.time})" if p.time else p.description
            self.lista.adicionar([texto], date.fromisoformat(p.date), req.request_id, ctx.relogio(), hora=p.time)
            hoje = ctx.relogio().date()
            dia = date.fromisoformat(p.date)
            qdia = "hoje" if dia == hoje else "amanhã" if dia == hoje + timedelta(days=1) else f"{dia:%d/%m}"
            hora = f" às {p.time}" if p.time else ""
            if self.agenda is not None:
                msg = f"Anotei pra {qdia}{hora}: {p.description}. Pus alarme no celular (Google Agenda)"
            elif p.time:
                msg = f"Anotei pra {qdia}{hora}: {p.description}. Te aviso aqui no Telegram na hora"
            else:
                msg = f"Anotei pra {qdia}: {p.description}"
        else:
            msg = f"Lembrete criado: {p.description} — {quando}"
        return {"message": msg, **feito, "vault_file": arq}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        p = PayloadLembrete.model_validate(req.payload)
        registrado = f"`{req.request_id}`" in _ler(resultado.get("vault_file"))
        if self.agenda is None:  # sem agenda, a prova é o item na lista, com a hora certa
            itens = self.lista.do_pedido(req.request_id) if self.lista is not None else []
            ok = any(i.hora == p.time and i.dia == p.date for i in itens)
            return Evidence(verified=ok and registrado, verification_method="leitura_lista_dia",
                            details={"itens": [i.id for i in itens], "hora": p.time})
        ev = self.agenda.evento(resultado["external_id"])
        ok = ev.get("status") != "cancelled" and ev.get("summary") == p.description
        return Evidence(verified=ok and registrado,
                        verification_method="calendar_api_confirmation",
                        details={"external_id": ev.get("id"), "status": ev.get("status")})


class PayloadAgenda(BaseModel):
    model_config = ConfigDict(extra="forbid")
    a_partir: str = Field(default="hoje", pattern="^(hoje|amanha)$")
    dias: int = Field(default=1, ge=1, le=14)


class TarefaAgendaLer:
    def __init__(self, agenda: AgendaGoogle, fuso):
        self.agenda, self.fuso = agenda, fuso

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadAgenda.model_validate(req.payload)
        return self.ler(ctx.relogio(), p)

    def ler(self, agora_: datetime, p: Optional[PayloadAgenda] = None) -> dict[str, Any]:
        """Também usada pelo resumo do dia (tarefas_jarvis.py)."""
        p = p or PayloadAgenda()
        hoje = agora_.astimezone(self.fuso).date() + timedelta(days=1 if p.a_partir == "amanha" else 0)
        ini = datetime.combine(hoje, time(0), tzinfo=self.fuso)
        evs = self.agenda.eventos(ini, ini + timedelta(days=p.dias))
        linhas = []
        for e in evs:
            s = e.get("start", {})
            if "dateTime" in s:
                dt = datetime.fromisoformat(s["dateTime"]).astimezone(self.fuso)
                linhas.append(f"• {dt:%d/%m %H:%M} {e.get('summary', '(sem título)')}")
            else:
                linhas.append(f"• {date.fromisoformat(s.get('date')):%d/%m} (dia todo) {e.get('summary', '(sem título)')}")
        rotulo = f"{'Amanhã' if p.a_partir == 'amanha' else 'Hoje'}" + (f" e mais {p.dias - 1} dia(s)" if p.dias > 1 else "")
        corpo = "\n".join(linhas) if linhas else "Nada na agenda."
        return {"message": f"Agenda — {rotulo}:\n{corpo}", "quantidade": len(evs)}

    def verificar(self, req, resultado, ctx) -> Evidence:
        return Evidence(verified=isinstance(resultado.get("quantidade"), int), verification_method="leitura_api_agenda")


# ---------------------------------------------------------------- Gmail
class PayloadEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    para: str = Field(max_length=300)
    assunto: str = Field(min_length=1, max_length=300)
    corpo: str = Field(min_length=1, max_length=20000)

    @field_validator("para")
    @classmethod
    def _endereco(cls, v: str) -> str:
        v = v.strip()
        if not _RE_EMAIL.match(v):
            raise ValueError(f"endereço de e-mail inválido: {v!r} (um destinatário por pedido)")
        return v


class TarefaEmailRascunho:
    def __init__(self, gmail: Gmail, vault):
        self.gmail, self.vault = gmail, vault

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadEmail.model_validate(req.payload)
        mid = message_id(req.request_id)
        feito = ctx.diario.passo("rascunho", lambda: {"external_id": self.gmail.criar_rascunho(p.para, p.assunto, p.corpo, mid)["id"]})
        arq = ctx.diario.passo("registro", lambda: str(registrar(self.vault, "EMAILS", req.request_id,
                                                                    f"rascunho para {p.para}: {p.assunto}", ctx.relogio())), verificar=lambda: None)
        return {"message": f"Rascunho criado no Gmail para {p.para}: {p.assunto}", **feito, "vault_file": arq}

    def verificar(self, req, resultado, ctx) -> Evidence:
        d = self.gmail.rascunho(resultado["external_id"])
        return Evidence(verified=bool(d.get("id")), verification_method="gmail_api_confirmation",
                        details={"draft_id": d.get("id")})


class TarefaEmailEnviar:
    def __init__(self, gmail: Gmail, vault):
        self.gmail, self.vault = gmail, vault

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadEmail.model_validate(req.payload)
        mid = message_id(req.request_id)

        def ja_enviado() -> Optional[dict]:
            achado = self.gmail.buscar_enviada(mid)
            if achado:
                return {"external_id": achado["id"]}
            raise EfeitoIncerto(req.request_id, "enviar")  # não achei; pode estar só atrasado: não reenvio

        feito = ctx.diario.passo("enviar", lambda: {"external_id": self.gmail.enviar(p.para, p.assunto, p.corpo, mid)["id"]},
                                 verificar=ja_enviado)
        arq = ctx.diario.passo("registro", lambda: str(registrar(self.vault, "EMAILS", req.request_id,
                                                                    f"enviado para {p.para}: {p.assunto}", ctx.relogio())), verificar=lambda: None)
        return {"message": f"E-mail enviado para {p.para}: {p.assunto}", **feito, "message_id": mid, "vault_file": arq}

    def verificar(self, req, resultado, ctx) -> Evidence:
        m = self.gmail.mensagem(resultado["external_id"])
        ok = "SENT" in (m.get("labelIds") or [])
        return Evidence(verified=ok, verification_method="gmail_api_confirmation",
                        details={"message_id": m.get("id"), "labels": m.get("labelIds")})
