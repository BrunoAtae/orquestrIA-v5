"""Módulo: registro de humor (P-56, Fase 2, 02/12/2026). Nota de 1 a 5 e uma frase opcional.

- `/humor 4 cansado, mas bem` guarda (P1). Também sem barra: "humor 4", "meu humor hoje é 2 dormi mal".
- `/humor` sozinho mostra os últimos 7 dias e a média (só lê, na hora).
- O app de PC registra pela porta do motor (`POST /humor`), que cria o mesmo pedido.
O trabalho fica em `app/humor/registro.py` e `app/workers/tarefas_humor.py`.
"""
from __future__ import annotations

import re
from typing import Optional

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.humor.registro import NOTAS, RegistroHumor, media_txt
from app.modulos.base import Comando, Frase, Modulo, Servicos, Tipo
from app.workers.tarefas_humor import MAX_TEXTO, TarefaHumorRegistrar

_RE_NOTA = re.compile(r"^\s*([1-5])\b[\s,.:;\-–—]*(.*)$", re.S)
_RE_FRASE = re.compile(r"^\s*(?:o\s+)?(?:meu\s+)?humor(?:\s+(?:de\s+)?hoje)?\s*(?:[ée]|est[aá]|:|=)?\s*([1-5])\b(.*)$",
                       re.I | re.S)
AJUDA = ("/humor 1 a 5 e uma frase (ex.: /humor 4 cansado, mas bem) — registra como você está; /humor sozinho "
         "mostra os últimos 7 dias")


def frase_humor(texto: str) -> Optional[str]:
    """'humor 4', 'meu humor hoje é 2 dormi mal' -> '/humor 4 ...'."""
    m = _RE_FRASE.match(texto)
    if not m:
        return None
    return f"/humor {m.group(1)} {m.group(2).strip(' ,.:;-–—')}".rstrip()


class ModuloHumor(Modulo):
    nome = "humor"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.HUMOR_REGISTRAR, "registrar o humor", simples=True),)

    def __init__(self, registro: RegistroHumor, servicos: Servicos):
        self.registro = registro
        self.hoje = lambda: servicos.relogio().date()
        self.registrar = TarefaHumorRegistrar(registro, self.hoje)
        self.frases = (Frase(25, frase_humor),)
        self.comandos = (Comando("humor", self._comando, ajuda=AJUDA),)

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloHumor":
        return cls(RegistroHumor(servicos.cfg.pasta_estado), servicos)

    def tarefas(self):
        return {TaskType.HUMOR_REGISTRAR: self.registrar}

    def _comando(self, resto: str) -> Decisao:
        if not resto.strip():
            return Responder(self.resumo())
        m = _RE_NOTA.match(resto)
        if not m:
            return Responder("A nota vai de 1 a 5 (1 = muito mal, 5 = muito bem). Exemplo: /humor 4 cansado, mas bem")
        return NovoPedido(TaskType.HUMOR_REGISTRAR, {"nota": int(m.group(1)),
                                                     "texto": " ".join(m.group(2).split())[:MAX_TEXTO]})

    def resumo(self) -> str:
        hoje = self.hoje()
        rs = self.registro.ultimos_dias(hoje, 7)
        if not rs:
            return "Ainda não há humor registrado nos últimos 7 dias. Para registrar: /humor 4 (de 1 a 5)."
        linhas = [f"Humor · últimos 7 dias · média {media_txt(self.registro.media(hoje, 7))}", ""]
        for r in rs[:15]:
            frase = f" {r.texto}" if r.texto else ""
            linhas.append(f"{r.dia[8:10]}/{r.dia[5:7]} {r.quando[11:16]} {NOTAS[r.nota][0]} {r.nota}{frase}")
        return "\n".join(linhas)


__all__ = ["ModuloHumor", "frase_humor"]
