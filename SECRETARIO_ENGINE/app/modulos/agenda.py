"""Módulo: ler o Google Agenda (`/agenda`, P0). O trabalho fica em `app/workers/tarefas_integracoes.py`.
O lembrete (que cria evento) mora no módulo da lista do dia, porque para você lembrete e lista são a mesma coisa."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.integrations.base import integracao
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_integracoes import TarefaAgendaLer


def comando_agenda(resto: str) -> Decisao:
    partes = resto.lower().split()
    a_partir = "amanha" if any(p in ("amanha", "amanhã") for p in partes) else "hoje"
    dias = next((int(p) for p in partes if p.isdigit()), 1)
    if dias > 14:
        return Responder("No máximo 14 dias por vez.")
    return NovoPedido(TaskType.AGENDA_LER, {"a_partir": a_partir, "dias": dias})


class ModuloAgenda(Modulo):
    nome = "agenda"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.AGENDA_LER, "leitura da agenda"),)
    comandos = (Comando("agenda", comando_agenda, ajuda="/agenda [amanha] [dias] — o que tem na agenda",
                        atalhos=("agenda", "minha agenda")),)

    def __init__(self, tarefa):
        self.tarefa = tarefa

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloAgenda":
        return cls(TarefaAgendaLer(integracao(servicos.integracoes, "agenda"), servicos.cfg.fuso))

    def tarefas(self):
        return {TaskType.AGENDA_LER: self.tarefa}


__all__ = ["ModuloAgenda", "comando_agenda"]
