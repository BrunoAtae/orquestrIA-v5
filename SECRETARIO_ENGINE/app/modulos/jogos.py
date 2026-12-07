"""Módulo: abrir jogo da Riot (PLANTA, etapa 3: lista fixa de aplicativos e jogos). O trabalho fica em
`app/workers/jogos.py`; aqui só a ficha: tipo, comando, ajuda e o aviso do vigia no Telegram."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Ligacoes, Modulo, Servicos, Tipo
from app.workers.jogos import JOGOS, TarefaAbrirJogo, qual_jogo

_PRIMEIRO, *_OUTROS = JOGOS


def comando_jogo(resto: str) -> Decisao:
    chave = qual_jogo(resto)
    if chave is None:
        nomes = ", ".join(f"/jogo {k}" for k in JOGOS)
        return Responder(f"Qual jogo? Sei abrir e instalar: {nomes} (2xko é o de luta)")
    return NovoPedido(TaskType.ABRIR_JOGO, {"jogo": chave})


class ModuloJogos(Modulo):
    nome = "jogos"
    tipos = (Tipo(TaskType.ABRIR_JOGO, "abrir jogo", simples=True),)
    comandos = (Comando("jogo", comando_jogo,
                        ajuda=f"/jogo {_PRIMEIRO} (ou {', '.join(_OUTROS)}) — abro o jogo da Riot e aperto Jogar; "
                              "se precisar, instalo ou atualizo antes"),)

    def __init__(self, tarefa: TarefaAbrirJogo | None = None):
        self.tarefa = tarefa or TarefaAbrirJogo()

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloJogos":
        return cls()

    def tarefas(self):
        return {TaskType.ABRIR_JOGO: self.tarefa}

    def ligar(self, ligacoes: Ligacoes) -> None:
        """O vigia (espera a atualização terminar) avisa no Telegram, e a conversa fica sabendo."""
        self.tarefa.parar = ligacoes.parar

        def avisar(rid: str, texto: str) -> None:
            ligacoes.avisar_dono(texto)
            ligacoes.anotar_resultado(f"{rid} (vigia do jogo)", texto)
        self.tarefa.avisar = avisar


__all__ = ["ModuloJogos", "comando_jogo"]
