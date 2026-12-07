"""Módulo: programar o próprio sistema. `/programar` (P1) muda o código numa cópia isolada (git worktree), o Python
roda os testes e grava um commit num ramo. Depois:
- `programar_aplicar` (P2, SEMPRE pede ✅): sobe o ramo e abre um pedido de revisão no GitHub (não junta no main);
- `/atualizar` = `programar_atualizar` (P2, SEMPRE pede ✅): depois do seu Merge, traz o main do GitHub para o
  motor, testa (falhou = volta) e religa.
Os três moram juntos (um não serve sem os outros). O trabalho fica em `app/workers/tarefa_programar.py`."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.lifecycle import arquivo_religar
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefa_programar import TarefaProgramar, TarefaProgramarAplicar, TarefaProgramarAtualizar


def comando_programar(resto: str) -> Decisao:
    """Muda o código numa cópia isolada; depois do seu ✅ vira um pedido de revisão no GitHub."""
    texto = resto.strip()
    if len(texto) < 10:
        return Responder("O que mudo no sistema? Exemplo: /programar no painel, mostrar a hora do último backup no topo")
    return NovoPedido(TaskType.PROGRAMAR, {"pedido": texto[:8000]})


def comando_atualizar(resto: str) -> Decisao:
    """Traz para o motor o que você juntou no GitHub (pede o seu ✅ e religa)."""
    return NovoPedido(TaskType.PROGRAMAR_ATUALIZAR, {})


class ModuloProgramar(Modulo):
    nome = "programar"
    tipos = (Tipo(TaskType.PROGRAMAR, "mudança no código (cópia isolada)"),
             Tipo(TaskType.PROGRAMAR_APLICAR, "abrir pedido de revisão no GitHub"),
             Tipo(TaskType.PROGRAMAR_ATUALIZAR, "atualizar o motor com o GitHub"))
    comandos = (Comando("programar", comando_programar, ajuda="/programar <o que mudar no sistema> — mudo o código "
                        "numa cópia, rodo os testes e, com o seu OK, abro um pedido de revisão no GitHub"),
                Comando("atualizar", comando_atualizar, ajuda="/atualizar — depois do Merge no GitHub, trago o código "
                        "novo para o motor e religo (com o seu OK)"))

    def __init__(self, programar, aplicar, atualizar):
        self.programar, self.aplicar, self.atualizar = programar, aplicar, atualizar

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloProgramar":
        cfg = servicos.cfg
        return cls(TarefaProgramar(servicos.cli, cfg.programar_repo, cfg.pasta_privada / "programar",
                                   modelo=cfg.programar_modelo, timeout_s=cfg.programar_timeout_s),
                   TarefaProgramarAplicar(cfg.programar_repo),
                   TarefaProgramarAtualizar(cfg.programar_repo, arquivo_religar(cfg),
                                            andamento=servicos.andamento))

    def tarefas(self):
        return {TaskType.PROGRAMAR: self.programar, TaskType.PROGRAMAR_APLICAR: self.aplicar,
                TaskType.PROGRAMAR_ATUALIZAR: self.atualizar}


__all__ = ["ModuloProgramar", "comando_programar", "comando_atualizar"]
