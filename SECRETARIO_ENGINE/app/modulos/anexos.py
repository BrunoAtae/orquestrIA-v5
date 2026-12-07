"""Módulo: anexos do Telegram (foto e arquivo), pedido do usuário em 01/12/2026 (ideias 1 e 2).

Não tem comando: o anexo chega pela recepção do Telegram (`app/telegram/handlers.py`), que baixa para a caixa de
entrada fixa e cria o pedido `anexo_ler` (P0) só com o NOME do arquivo. Por isso não mexe no PC: nunca abre caminho
digitado, só o que o próprio bot baixou. Vale também na instalação sem acesso ao PC (a da Renata).
O trabalho fica em `app/workers/tarefas_anexos.py` e `app/workers/planilha_perfil.py`.
"""
from __future__ import annotations

from app.core.contracts import TaskType
from app.modulos.base import Modulo, Servicos, Tipo
from app.workers.tarefas_anexos import TarefaAnexoLer, caixa_de_entrada


class ModuloAnexos(Modulo):
    nome = "anexos"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.ANEXO_LER, "leitura de foto ou arquivo", simples=True),)

    def __init__(self, ler: TarefaAnexoLer):
        self.ler = ler

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloAnexos":
        return cls(TarefaAnexoLer(servicos.cli, caixa_de_entrada(servicos.cfg.pasta_trabalho)))

    def tarefas(self):
        return {TaskType.ANEXO_LER: self.ler}


__all__ = ["ModuloAnexos"]
