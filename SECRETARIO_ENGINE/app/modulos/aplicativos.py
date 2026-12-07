"""Módulo: abrir aplicativo do PC (PLANTA, etapa 3, 29/11/2026). Lista fixa (navegador, Edge, Brave, Chrome, Excel,
Word, PowerPoint) mais `aplicativos_extras` do config. `/abrir excel` ou "abre o excel". O trabalho fica em
`app/workers/aplicativos.py`."""
from __future__ import annotations

import re

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Frase, Modulo, Servicos, Tipo
from app.workers.aplicativos import APLICATIVOS, TarefaAbrirApp, qual_app

_RE_ABRIR = re.compile(r"^(?:abr[ae]|abrir|liga|ligar|inici[ae]|iniciar)\s+(.{2,40})$", re.I)


def _comando(extras: dict):
    def comando_abrir(resto: str) -> Decisao:
        chave = qual_app(resto, extras)
        if chave is None:
            nomes = ", ".join(sorted(set(APLICATIVOS) | {str(k).lower() for k in extras}))
            return Responder(f"Qual aplicativo? Sei abrir: {nomes}. Jogos da Riot: /jogo")
        return NovoPedido(TaskType.ABRIR_APP, {"app": chave})
    return comando_abrir


def _frase(extras: dict):
    def frase_abrir(texto: str):
        """'abre o excel', 'liga o navegador'. Fora da lista = não é comigo (vai para os outros e para a IA)."""
        m = _RE_ABRIR.match(texto.strip())
        if not m:
            return None
        chave = qual_app(m.group(1), extras)
        return f"/abrir {chave}" if chave else None
    return frase_abrir


_AJUDA = "/abrir excel (ou navegador, brave, word...) — abro o programa do PC; também \"abre o excel\""


class ModuloAplicativos(Modulo):
    nome = "aplicativos"
    tipos = (Tipo(TaskType.ABRIR_APP, "abrir aplicativo", simples=True),)
    comandos = (Comando("abrir", _comando({}), ajuda=_AJUDA),)
    frases = (Frase(25, _frase({})),)

    def __init__(self, extras: dict | None = None, tarefa: TarefaAbrirApp | None = None):
        self.extras = dict(extras or {})
        self.tarefa = tarefa or TarefaAbrirApp(self.extras)
        if self.extras:  # os apelidos do config também valem no comando e na frase
            self.comandos = (Comando("abrir", _comando(self.extras), ajuda=_AJUDA),)
            self.frases = (Frase(25, _frase(self.extras)),)

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloAplicativos":
        return cls(servicos.cfg.dados.get("aplicativos_extras") or {})

    def tarefas(self):
        return {TaskType.ABRIR_APP: self.tarefa}


__all__ = ["ModuloAplicativos"]
