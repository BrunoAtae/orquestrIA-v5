"""Módulo: memória que aprende (`01_MEMORIA/APRENDIDO.md`). `/guarda` (P1) grava um fato; `/memoria` (P0) mostra.
Recusa senha e código. O trabalho fica em `app/workers/tarefas_jarvis.py` e `app/memory/aprendido.py`.
O tradutor Haiku (núcleo) lê os mesmos fatos como dado, pelo próprio `Aprendido`."""
from __future__ import annotations

import re

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.memory.aprendido import Aprendido
from app.modulos.base import Comando, Frase, Modulo, Servicos, Tipo
from app.workers.tarefas_jarvis import TarefaMemoriaAnotar, TarefaMemoriaLer

_RE_MEMORIA = re.compile(r"^(?:guard[ae]|grav[ae]|memoriz[ae]|lembre-se)\s+(?:que|isso:?|na mem[oó]ria:?)\s+(.{3,})$"
                         r"|^anot[ae] na mem[oó]ria:?\s+(.{3,})$", re.I | re.S)


def comando_guarda(resto: str) -> Decisao:
    texto = resto.strip()
    if len(texto) < 3:
        return Responder("Guardar o quê? Exemplo: /guarda o contador é o João, tel 11 9999-0000")
    return NovoPedido(TaskType.MEMORIA_ANOTAR, {"fato": texto[:1000]})


def comando_memoria(resto: str) -> Decisao:
    return NovoPedido(TaskType.MEMORIA_LER, {"busca": resto.strip()[:200]})


def frase_memoria(texto: str):
    """'guarda que o contador é o João' -> '/guarda o contador é o João'."""
    m = _RE_MEMORIA.match(" ".join(texto.split()))
    return "/guarda " + (m.group(1) or m.group(2)) if m else None


class ModuloMemoria(Modulo):
    nome = "memoria"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.MEMORIA_ANOTAR, "guardar na memória", simples=True),
             Tipo(TaskType.MEMORIA_LER, "consulta à memória", simples=True))
    comandos = (Comando("guarda", comando_guarda, ajuda="/guarda <fato> (ou \"guarda que ...\") — eu passo a lembrar "
                        "disso; /memoria [palavra] — o que guardei"),
                Comando("memoria", comando_memoria, atalhos=("memoria", "minha memoria", "o que voce sabe")))
    frases = (Frase(20, frase_memoria),)

    def __init__(self, aprendido: Aprendido):
        self.anotar, self.ler = TarefaMemoriaAnotar(aprendido), TarefaMemoriaLer(aprendido)

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloMemoria":
        return cls(Aprendido(servicos.cfg.vault))

    def tarefas(self):
        return {TaskType.MEMORIA_ANOTAR: self.anotar, TaskType.MEMORIA_LER: self.ler}


__all__ = ["ModuloMemoria", "comando_guarda", "comando_memoria", "frase_memoria"]
