"""Módulo: leitor em quarentena (texto de outra pessoa é dado, nunca ordem).
- `/ler <caminho> [| pergunta]` (`documento_ler`, P0): lê uma cópia isolada do arquivo, só com a ferramenta de ler.
- Mensagem encaminhada no Telegram (`encaminhada_ler`, P0): o Haiku, sem ferramenta nenhuma, resume e aponta se
  parece golpe. Ela nunca passa pelo roteador nem pela conversa (veja `app/telegram/handlers.py`).
O trabalho fica em `app/workers/tarefas_jarvis.py`."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_jarvis import TarefaEncaminhadaLer, TarefaLer


def comando_ler(resto: str) -> Decisao:
    """/ler <caminho> [| pergunta]. O caminho pode vir entre aspas."""
    caminho, _, pergunta = resto.partition("|")
    caminho = caminho.strip().strip('"').strip("'").strip()
    if len(caminho) < 3:
        return Responder("Ler qual arquivo? Exemplo: /ler C:/Users/SeuUsuario/Downloads/proposta.pdf | qual o valor total?")
    return NovoPedido(TaskType.DOCUMENTO_LER, {"caminho": caminho[:1000], "pergunta": pergunta.strip()[:1000]})


class ModuloLeitor(Modulo):
    nome = "leitor"
    tipos = (Tipo(TaskType.DOCUMENTO_LER, "leitura de arquivo", simples=True),
             Tipo(TaskType.ENCAMINHADA_LER, "leitura de mensagem encaminhada"))
    comandos = (Comando("ler", comando_ler, ajuda="/ler <caminho> [| pergunta] — leio um arquivo de outra pessoa em "
                        "quarentena: resumo, o que ele pede e se parece golpe"),)

    def __init__(self, ler, encaminhada):
        self.ler, self.encaminhada = ler, encaminhada

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloLeitor":
        return cls(TarefaLer(servicos.cli), TarefaEncaminhadaLer(servicos.cli))

    def tarefas(self):
        return {TaskType.DOCUMENTO_LER: self.ler, TaskType.ENCAMINHADA_LER: self.encaminhada}


__all__ = ["ModuloLeitor", "comando_ler"]
