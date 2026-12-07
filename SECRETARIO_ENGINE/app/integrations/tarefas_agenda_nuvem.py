"""F7: tarefas da Agenda Google de cada usuário (ler um dia, criar compromisso), no motor da nuvem.

O id do evento vem do request_id (`id_evento`): criar de novo devolve 409 e o evento existente, então uma queda no
meio nunca cria dois compromissos (lição da V1.3.1). A prova lê o evento de volta no Google.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.contracts import Evidence, TaskRequest, TaskType
from app.integrations.base import IntegracaoErro
from app.integrations.calendar import id_evento
from app.integrations.google_nuvem import google_do_usuario
from app.integrations.nuvem_comum import IntegracaoNuvemErro, traduzir
from app.integrations.payloads_nuvem import validar
from app.secretario.tarefas_nuvem import fuso_do

SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _dia_alvo(dia: str, hoje: date) -> tuple[date, str]:
    if dia == "hoje":
        return hoje, "Hoje"
    if dia == "amanha":
        return hoje + timedelta(days=1), "Amanhã"
    d = date.fromisoformat(dia)
    return d, f"{SEMANA[d.weekday()].capitalize()}"


def _hora(ev: dict, fuso: ZoneInfo) -> str:
    ini = ev.get("start") or {}
    if "dateTime" in ini:
        return datetime.fromisoformat(ini["dateTime"]).astimezone(fuso).strftime("%H:%M")
    return "dia todo"


def ler_agenda(agenda, dia: str, agora: datetime, fuso: ZoneInfo) -> str:
    """Texto pronto para a pessoa ler. O título do evento é dado (não vira ordem)."""
    alvo, nome = _dia_alvo(dia, agora.astimezone(fuso).date())
    inicio = datetime.combine(alvo, time(0, 0), tzinfo=fuso)
    eventos = agenda.eventos(inicio, inicio + timedelta(days=1))
    cab = f"📅 {nome} ({alvo:%d/%m})"
    if not eventos:
        return f"{cab}: nada na sua agenda."
    linhas = [f"• {_hora(e, fuso)} {str(e.get('summary') or '(sem título)')[:120]}" for e in eventos]
    return cab + ":\n" + "\n".join(linhas)


class TarefaAgendaNuvem:
    def __init__(self, modulo, tipo: TaskType):
        self.modulo, self.tipo = modulo, TaskType(tipo)

    def _agenda(self, req: TaskRequest):
        dono, espaco = req.context.dono, req.context.espaco
        if not dono or not espaco:
            raise IntegracaoNuvemErro("Isto só funciona no servidor na nuvem.", "so_na_nuvem")
        try:
            dados = validar(self.tipo, req.payload)
        except ValueError as e:
            raise IntegracaoNuvemErro(str(e), "entrada_invalida") from None
        fuso = fuso_do(self.modulo.cliente(), dono)
        agenda, _gmail = google_do_usuario(self.modulo.conector, dono, espaco, fuso_nome=fuso.key)
        return agenda, dados, fuso, dono

    def executar(self, req: TaskRequest, ctx) -> dict[str, Any]:
        agenda, d, fuso, dono = self._agenda(req)
        try:
            if self.tipo is TaskType.INT_AGENDA_LER:
                return {"resposta": ler_agenda(agenda, d["dia"], self.modulo.servicos.relogio(), fuso)}
            inicio, fim = d["inicio"], d["fim"]
            if len(inicio) == 10:
                ini_v: Any = date.fromisoformat(inicio)
                fim_v: Any = date.fromisoformat(fim) if fim else ini_v + timedelta(days=1)
                quando = f"{ini_v:%d/%m} (dia todo)"
            else:
                ini_v = datetime.fromisoformat(inicio)
                fim_v = datetime.fromisoformat(fim) if fim else ini_v + timedelta(hours=1)
                quando = ini_v.astimezone(fuso).strftime("%d/%m às %H:%M")
            ev = agenda.criar(id_evento(req.request_id), d["titulo"], ini_v, fim_v)
        except IntegracaoErro as e:
            raise traduzir(e, "google", self.modulo.conector, dono) from None
        return {"resposta": f"📅 Marquei na sua agenda: {d['titulo']}, {quando}.", "id_google": ev.get("id"),
                "ja_existia": bool(ev.get("_ja_existia"))}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx) -> Evidence:
        if self.tipo is TaskType.INT_AGENDA_LER:
            return Evidence(verified=bool(str(resultado.get("resposta", "")).strip()),
                            verification_method="resposta_ao_usuario")
        agenda, _d, _fuso, dono = self._agenda(req)
        try:
            ev = agenda.evento(str(resultado.get("id_google")))
        except IntegracaoErro as e:
            raise traduzir(e, "google", self.modulo.conector, dono) from None
        ok = ev.get("id") == resultado.get("id_google") and ev.get("status") != "cancelled"
        return Evidence(verified=ok, verification_method="lido_de_volta_no_google")


__all__ = ["TarefaAgendaNuvem", "ler_agenda"]
