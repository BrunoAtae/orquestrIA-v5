"""Módulo: trabalho local do Claude Code numa pasta só da tarefa (`/claude`). O trabalho fica em
`app/workers/tarefa_claude.py`; aqui só a ficha."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefa_claude import TarefaClaude


def comando_claude(resto: str) -> Decisao:
    texto = resto.strip()
    if not texto:
        return Responder("Faltou a instrução. Exemplo: /claude crie um arquivo lista.txt com 3 ideias de post")
    return NovoPedido(TaskType.CLAUDE_LOCAL, {"instrucao": texto[:8000]})


class ModuloClaudeLocal(Modulo):
    nome = "claude_local"
    # Escreve só na pasta do próprio pedido (dentro da pasta privada), sem Bash e sem rede: não mexe no PC
    # (decisão do usuário, 29/11/2026: liberado na segunda instalação).
    mexe_no_pc = False
    tipos = (Tipo(TaskType.CLAUDE_LOCAL, "tarefa local do Claude"),)
    comandos = (Comando("claude", comando_claude,
                        ajuda="/claude <instrução> — o Claude Code faz um trabalho local (pasta só da tarefa)"),)

    def __init__(self, tarefa):
        self.tarefa = tarefa

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloClaudeLocal":
        return cls(TarefaClaude(servicos.cli))

    def tarefas(self):
        return {TaskType.CLAUDE_LOCAL: self.tarefa}


__all__ = ["ModuloClaudeLocal", "comando_claude"]
