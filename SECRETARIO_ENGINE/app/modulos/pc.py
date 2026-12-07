"""Módulo: mãos no PC (`/pc` ou texto livre, P2). O Claude trabalha com Bash e arquivos do PC todo, sem internet,
com o porteiro barrando as exceções. Ele não apaga direto: lista o que apagar, e quem apaga é o apagador (Lixeira,
com janela na tela). O duvidoso vira `apagar_confirmar` (P2, sempre pede o seu ✅) e mora aqui também, porque um
não funciona sem o outro. O trabalho fica em `app/workers/tarefas_jarvis.py`."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_jarvis import TarefaApagarConfirmado, TarefaPC


def comando_pc(resto: str) -> Decisao:
    texto = resto.strip()
    if len(texto) < 3:
        return Responder("O que faço no PC? Exemplo: /pc junte as planilhas de vendas de outubro numa só, na Área "
                         "de Trabalho")
    return NovoPedido(TaskType.PC_EXECUTAR, {"instrucao": texto[:8000]})


class ModuloPC(Modulo):
    nome = "pc"
    tipos = (Tipo(TaskType.PC_EXECUTAR, "trabalho no PC"), Tipo(TaskType.APAGAR_CONFIRMAR, "apagar com o seu OK"))
    comandos = (Comando("pc", comando_pc, ajuda="/pc <instrução> — faço no seu computador (pastas, planilhas, "
                        "arquivos, apagar e desinstalar com aviso)"),)

    def __init__(self, pc, apagar):
        self.pc, self.apagar = pc, apagar

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloPC":
        ap = servicos.apagador
        return cls(TarefaPC(servicos.cli, modelo=servicos.cfg.pc_modelo, apagador=ap), TarefaApagarConfirmado(ap))

    def tarefas(self):
        return {TaskType.PC_EXECUTAR: self.pc, TaskType.APAGAR_CONFIRMAR: self.apagar}


__all__ = ["ModuloPC", "comando_pc"]
