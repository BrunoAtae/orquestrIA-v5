"""Módulo: resumo do dia (`/resumo` ou "bom dia", P0): agenda + lista + e-mails numa mensagem. Chega sozinho no
horário `resumo_manha_hora` (padrão 05:00; PC desligado = ao ligar, até 6 h depois). Na segunda, pega os e-mails do
fim de semana. O trabalho fica em `app/workers/tarefas_jarvis.py` (`TarefaResumoDia`).
Lê a agenda e o e-mail com leitores próprios (não pega tarefa de outro módulo) e a lista do serviço comum."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido
from app.integrations.base import integracao
from app.modulos.base import Comando, Horario, Modulo, Servicos, Tipo
from app.workers.tarefas_integracoes import TarefaAgendaLer
from app.workers.tarefas_jarvis import TarefaEmailLer, TarefaResumoDia, TriagemHaiku


def comando_resumo(_resto: str) -> Decisao:
    return NovoPedido(TaskType.RESUMO_DIA, {})


class ModuloResumo(Modulo):
    nome = "resumo"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.RESUMO_DIA, "resumo do dia", simples=True),)
    comandos = (Comando("resumo", comando_resumo, ajuda="/resumo (ou \"bom dia\") — agenda, lista e e-mails numa "
                        "mensagem; chega sozinho toda manhã", atalhos=("resumo", "resumo do dia", "bom dia")),)

    def __init__(self, tarefa, hora: str = ""):
        self.tarefa, self.hora = tarefa, hora

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloResumo":
        cfg = servicos.cfg
        agenda = TarefaAgendaLer(integracao(servicos.integracoes, "agenda"), cfg.fuso)
        triagem = TriagemHaiku(servicos.cli, cfg.pasta_trabalho / "triagem") if cfg.triagem_email else None
        emails = TarefaEmailLer(integracao(servicos.integracoes, "gmail"), triagem=triagem)
        return cls(TarefaResumoDia(agenda, servicos.lista, emails, cfg.fuso), cfg.resumo_manha_hora)

    def tarefas(self):
        return {TaskType.RESUMO_DIA: self.tarefa}

    def horarios(self):
        return (Horario("resumo", TaskType.RESUMO_DIA, self.hora),) if self.hora else ()


__all__ = ["ModuloResumo", "comando_resumo"]
