"""Módulo: limpeza do cache do Windows. O trabalho fica em `app/workers/limpeza.py`; aqui só a ficha.

O horário automático (1 vez por semana) está em `horarios()`: o Agendador lê e cria o pedido `limpar_cache`.
Dia e hora vêm de `limpeza_cache_dia` e `limpeza_cache_hora` do `config.py` ("" = desligado). Módulo que precisa
de chave nova na configuração a acrescenta em `PADRAO` (o `config.py` recusa chave desconhecida, de propósito)."""
from __future__ import annotations

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido
from app.modulos.base import Comando, Horario, Modulo, Servicos, Tipo
from app.workers.limpeza import TarefaLimparCache


def comando_limpar(_resto: str) -> Decisao:
    return NovoPedido(TaskType.LIMPAR_CACHE, {})


class ModuloLimpeza(Modulo):
    nome = "limpeza"
    tipos = (Tipo(TaskType.LIMPAR_CACHE, "limpeza do cache", simples=True),)
    comandos = (Comando("limpar", comando_limpar,
                        ajuda="/limpar — limpo o cache do Windows agora (sozinho, toda segunda às 10h)",
                        atalhos=("limpar", "limpa o cache", "limpar o cache", "limpar cache", "limpa o pc",
                                 "limpar o pc", "limpeza")),)

    def __init__(self, tarefa: TarefaLimparCache, dia: int = 0, hora: str = ""):
        self.tarefa, self.dia, self.hora = tarefa, dia, hora

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloLimpeza":
        cfg = servicos.cfg  # a janela na tela vem do apagador
        return cls(TarefaLimparCache(servicos.apagador), cfg.limpeza_cache_dia, cfg.limpeza_cache_hora)

    def tarefas(self):
        return {TaskType.LIMPAR_CACHE: self.tarefa}

    def horarios(self):
        if not self.hora:
            return ()
        return (Horario("cache", TaskType.LIMPAR_CACHE, self.hora, dia_semana=self.dia),)


__all__ = ["ModuloLimpeza", "comando_limpar"]
