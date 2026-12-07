"""Coisas que se repetem ("tomar remédio todo dia às 20h"). Decisão do usuário, 25/11/2026.

- lista_repetir (P1): guarda a repetição em lista_dia.json; com hora, cria UM evento que se repete no
  Google Agenda (o alarme toca no celular). O item do dia entra sozinho na lista (motor: materializar).
- lista_parar (P1): desliga a repetição, tira da lista o item de hoje ainda aberto e encerra o evento
  da agenda (a regra ganha data final; nada é apagado, o histórico fica).
Prova: leitura do arquivo e, quando há alarme, leitura do evento no Google.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.contracts import Evidence, TaskRequest
from app.lista.lista_dia import ListaDia, texto_dias
from app.workers.executor import Contexto

_RRULE_DIAS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def rrule(dias: list[int]) -> str:
    if sorted(set(dias)) == list(range(7)):
        return "RRULE:FREQ=DAILY"
    return "RRULE:FREQ=WEEKLY;BYDAY=" + ",".join(_RRULE_DIAS[d] for d in sorted(set(dias)))


def id_evento_rec(request_id: str) -> str:
    """O Google aceita só a-v e 0-9 no id: base32hex do request_id (o mesmo pedido = o mesmo evento)."""
    import base64
    return "rec" + base64.b32hexencode(request_id.encode()).decode().lower().rstrip("=")


class PayloadRepetir(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str = Field(min_length=1, max_length=300)
    hora: str = ""
    dias: list[int] = Field(default_factory=lambda: list(range(7)), min_length=1, max_length=7)

    @field_validator("hora")
    @classmethod
    def _hora(cls, v: str) -> str:
        if v:
            time.fromisoformat(v)
        return v

    @field_validator("dias")
    @classmethod
    def _dias(cls, v: list[int]) -> list[int]:
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("dia da semana fora de 0..6")
        return sorted(set(v))


class PayloadParar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busca: str = Field(min_length=1, max_length=200)


def _primeiro_dia(inicio: date, dias: list[int]) -> date:
    d = inicio
    while d.weekday() not in dias:
        d += timedelta(days=1)
    return d


class TarefaRepetir:
    def __init__(self, lista: ListaDia, agenda, fuso, aviso_telegram: bool = False):
        self.lista, self.agenda, self.fuso = lista, agenda, fuso
        self.aviso_telegram = aviso_telegram  # sem agenda (P-53): o módulo lista avisa no Telegram na hora

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadRepetir.model_validate(req.payload)
        agora = ctx.relogio()
        inicio = agora.date()
        if p.hora and time.fromisoformat(p.hora) <= agora.time().replace(tzinfo=None):
            inicio += timedelta(days=1)  # a hora de hoje já passou: começa amanhã
        rec = self.lista.adicionar_recorrente(p.texto, p.hora, p.dias, inicio, req.request_id, agora)
        alarme = ""
        if p.hora and self.agenda is not None:
            eid = id_evento_rec(req.request_id)
            primeiro = _primeiro_dia(date.fromisoformat(rec["inicio"]), rec["dias"])
            ini = datetime.combine(primeiro, time.fromisoformat(p.hora), tzinfo=self.fuso)
            ctx.diario.passo("criar_evento_repetido",
                             lambda: {"id": self.agenda.criar(eid, p.texto, ini, ini + timedelta(minutes=15),
                                                              descricao=f"Criado pelo Secretário ({req.request_id}).",
                                                              recorrencia=[rrule(rec["dias"])]).get("id", eid)},
                             verificar=lambda: None)
            self.lista.marcar_evento(rec["id"], eid)
            alarme = " Toca alarme no celular (Google Agenda)."
        elif p.hora and self.aviso_telegram:
            alarme = " Te aviso aqui no Telegram na hora."
        self.lista.materializar(agora.date(), agora)
        quando = texto_dias(rec["dias"]) + (f" às {p.hora}" if p.hora else "")
        comeco = " Começa amanhã." if rec["inicio"] > agora.date().isoformat() else ""
        return {"message": f"🔁 {quando}: {p.texto}. Entra sozinho na lista.{alarme}{comeco}",
                "rec_id": rec["id"], "evento": eid if p.hora and self.agenda is not None else ""}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        rec = self.lista.recorrente_do_pedido(req.request_id)
        ok = rec is not None and rec.get("ativa")
        if ok and resultado.get("evento"):
            ev = self.agenda.evento(resultado["evento"])
            ok = ev.get("status") != "cancelled" and bool(ev.get("recurrence"))
        return Evidence(verified=bool(ok), verification_method="leitura_lista_e_agenda",
                        details={"rec_id": resultado.get("rec_id"), "evento": resultado.get("evento")})


class TarefaParar:
    def __init__(self, lista: ListaDia, agenda):
        self.lista, self.agenda = lista, agenda

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadParar.model_validate(req.payload)
        ja = next((r for r in self.lista.recorrentes(False) if r.get("parada_por") == req.request_id), None)
        rec = ja or self.lista.achar_recorrente(p.busca)
        agora = ctx.relogio()
        if not ja:
            rec = self.lista.parar_recorrente(rec["id"], req.request_id, agora)
        if rec.get("evento") and self.agenda is not None:
            fim = (agora.date()).strftime("%Y%m%dT235959Z")
            regra = rrule(rec["dias"]) + f";UNTIL={fim}"
            ctx.diario.passo("encerrar_evento", lambda: {"ok": bool(self.agenda.mudar_recorrencia(rec["evento"], [regra]))},
                             verificar=lambda: None)
        return {"message": f"Parei: {rec['texto']}. Não entra mais na lista" +
                           (" e o alarme parou" if rec.get("evento") else ""), "rec_id": rec["id"]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        rec = next((r for r in self.lista.recorrentes(False) if r["id"] == resultado["rec_id"]), None)
        ok = rec is not None and not rec.get("ativa")
        if ok and rec.get("evento") and self.agenda is not None:
            ok = any("UNTIL=" in r for r in self.agenda.evento(rec["evento"]).get("recurrence", []))
        return Evidence(verified=bool(ok), verification_method="leitura_lista_e_agenda",
                        details={"rec_id": resultado["rec_id"]})


def tarefas_repetir(lista: ListaDia, agenda, fuso, aviso_telegram: bool = False) -> dict:
    from app.core.contracts import TaskType as T
    return {T.LISTA_REPETIR: TarefaRepetir(lista, agenda, fuso, aviso_telegram),
            T.LISTA_PARAR: TarefaParar(lista, agenda)}


__all__ = ["tarefas_repetir", "rrule", "id_evento_rec"]
