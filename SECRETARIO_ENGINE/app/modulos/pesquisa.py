"""Módulo: pesquisa na internet com fontes (`/pesquisa`, P0). O Claude só tem WebSearch e WebFetch.
O trabalho fica em `app/workers/tarefas_jarvis.py` (`TarefaPesquisa`)."""
from __future__ import annotations

import re

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Frase, Modulo, Servicos, Tipo
from app.workers.tarefas_jarvis import TarefaPesquisa

_RE_PESQUISA = re.compile(r"^(?:pesquis[ae]r?|procur[ae] na internet|busc[ae] na internet|d[aá] um google)"
                          r"(?:\s+(?:sobre|pra mim|para mim))?\s*:?\s+(.{3,})$", re.I | re.S)


def comando_pesquisa(resto: str) -> Decisao:
    texto = resto.strip()
    if len(texto) < 3:
        return Responder("Pesquisar o quê? Exemplo: /pesquisa preço do leite ao produtor em SP hoje")
    return NovoPedido(TaskType.PESQUISAR, {"pergunta": texto[:2000]})


def frase_pesquisa(texto: str):
    """'pesquisa o preço do leite hoje' -> '/pesquisa o preço do leite hoje' (pode ter '?')."""
    m = _RE_PESQUISA.match(" ".join(texto.split()))
    return "/pesquisa " + m.group(1) if m else None


class ModuloPesquisa(Modulo):
    nome = "pesquisa"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.PESQUISAR, "pesquisa na internet", simples=True),)
    comandos = (Comando("pesquisa", comando_pesquisa, ajuda="/pesquisa <pergunta> (ou \"pesquisa ...\") — procura na "
                        "internet e responde com as fontes"),
                Comando("pesquisar", comando_pesquisa))
    frases = (Frase(20, frase_pesquisa),)

    def __init__(self, tarefa):
        self.tarefa = tarefa

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloPesquisa":
        return cls(TarefaPesquisa(servicos.cli, modelo=servicos.cfg.pesquisa_modelo))

    def tarefas(self):
        return {TaskType.PESQUISAR: self.tarefa}


__all__ = ["ModuloPesquisa", "comando_pesquisa", "frase_pesquisa"]
