"""Módulo: integrações na nuvem (F7). Agenda e Gmail do Google e o Spotify, cada um na conta DO USUÁRIO do pedido.

A conta é conectada pelo app (`/v1/integracoes/...`, app/api/integracoes_nuvem.py). O servidor põe o ConectorOAuth em
`self.conector` depois de montar (app/servidor_nuvem.py). Sem ele (PC, ou servidor sem as variáveis), as tarefas
respondem uma frase clara e não mexem em nada.

Ler é P0 (a conversa responde na hora); criar compromisso e mexer no Spotify é P1.
"""
from __future__ import annotations

from typing import Any

from app.core.contracts import TaskType
from app.modulos.base import Modulo, Servicos, Tipo
from app.modulos.secretario_nuvem import cliente_da_nuvem


class ModuloIntegracoesNuvem(Modulo):
    nome = "integracoes_nuvem"
    mexe_no_pc = False
    tipos = (
        Tipo(TaskType.INT_AGENDA_LER, "ver a agenda do Google", simples=True),
        Tipo(TaskType.INT_AGENDA_CRIAR, "marcar na agenda do Google", simples=True),
        Tipo(TaskType.INT_EMAIL_LER, "ler e-mails (só leitura)", simples=True),
        Tipo(TaskType.INT_SPOTIFY_TOCAR, "tocar playlist no Spotify", simples=True),
        Tipo(TaskType.INT_SPOTIFY_PAUSAR, "pausar o Spotify", simples=True),
        Tipo(TaskType.INT_SPOTIFY_PLAYLISTS, "ver minhas playlists do Spotify", simples=True),
    )

    def __init__(self, servicos: Servicos):
        from app.integrations.tarefas_agenda_nuvem import TarefaAgendaNuvem
        from app.integrations.tarefas_gmail_nuvem import TarefaGmailNuvem
        from app.integrations.tarefas_spotify_nuvem import TarefaSpotifyNuvem
        self.servicos = servicos
        self.conector: Any = None
        self._tarefas = {
            TaskType.INT_AGENDA_LER: TarefaAgendaNuvem(self, TaskType.INT_AGENDA_LER),
            TaskType.INT_AGENDA_CRIAR: TarefaAgendaNuvem(self, TaskType.INT_AGENDA_CRIAR),
            TaskType.INT_EMAIL_LER: TarefaGmailNuvem(self, TaskType.INT_EMAIL_LER),
            TaskType.INT_SPOTIFY_TOCAR: TarefaSpotifyNuvem(self, TaskType.INT_SPOTIFY_TOCAR),
            TaskType.INT_SPOTIFY_PAUSAR: TarefaSpotifyNuvem(self, TaskType.INT_SPOTIFY_PAUSAR),
            TaskType.INT_SPOTIFY_PLAYLISTS: TarefaSpotifyNuvem(self, TaskType.INT_SPOTIFY_PLAYLISTS),
        }
        servicos.integracoes["nuvem"] = self   # a conversa do Secretário acha as leituras (P0) por aqui

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloIntegracoesNuvem":
        return cls(servicos)

    def cliente(self):
        return cliente_da_nuvem(self.servicos)

    def tarefas(self):
        return dict(self._tarefas)

    def ler_na_hora(self, req) -> str:
        """Para a conversa: roda uma LEITURA (P0) agora e devolve o texto. Erro vira IntegracaoNuvemErro."""
        tarefa = self._tarefas[req.task_type]
        return str(tarefa.executar(req, None)["resposta"])
