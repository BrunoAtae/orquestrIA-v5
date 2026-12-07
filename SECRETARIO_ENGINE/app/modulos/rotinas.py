"""Módulo: rotinas da v2 (relatórios, boletos...). `/rotinas` mostra a lista e o próximo horário; `/rodar <id>` é
ensaio (P1, nada sai da máquina); `/rodar <id> real` é P2 (pede o seu OK). No horário (cron do rotinas.yaml, com
`rotinas_agendadas` ligado) o relógio das rotinas cria o pedido sozinho, a cada volta do motor.
O trabalho fica em `app/workers/tarefas_rotinas.py`, `app/rotinas/` e `app/workers/agendador.py` (`RelogioRotinas`)."""
from __future__ import annotations

import re
from typing import Callable

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.agendador import RelogioRotinas, texto_rotinas
from app.workers.tarefas_rotinas import tarefas_rotinas


def fazer_rotinas(listar: Callable[[], str]) -> Callable[[str], Decisao]:
    def rotinas(_resto: str) -> Decisao:
        try:
            return Responder(listar())
        except Exception as e:  # noqa: BLE001 - rotinas.yaml com erro: mostra o motivo
            return Responder(f"Não consegui ler as rotinas: {str(e)[:300]}")
    return rotinas


def comando_rodar(resto: str) -> Decisao:
    partes = resto.split()
    if not partes:
        return Responder("Qual rotina? Mande /rotinas para ver a lista. Exemplo: /rodar zip_hotmail_hub")
    rid = partes[0].lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,60}", rid):
        return Responder("Nome de rotina estranho. Mande /rotinas para ver a lista.")
    if len(partes) > 1 and partes[1].lower() in ("real", "verdade", "deverdade"):
        return NovoPedido(TaskType.ROTINA_REAL, {"rotina_id": rid})  # P2: pede o seu OK antes
    return NovoPedido(TaskType.ROTINA_ENSAIO, {"rotina_id": rid})


class ModuloRotinas(Modulo):
    nome = "rotinas"
    tipos = (Tipo(TaskType.ROTINA_ENSAIO, "rotina (ensaio)"), Tipo(TaskType.ROTINA_REAL, "rotina de verdade"))

    def __init__(self, relogio: RelogioRotinas, tarefas: dict, ligadas: bool = True):
        self.relogio, self._tarefas, self.ligadas = relogio, tarefas, ligadas
        listar = lambda: texto_rotinas(relogio.rotinas(), relogio.relogio())  # noqa: E731
        self.comandos = (
            Comando("rotinas", fazer_rotinas(listar), ajuda="/rotinas — as rotinas e o próximo horário; "
                    "/rodar <rotina> — ensaio; /rodar <rotina> real — pede o seu OK", atalhos=("rotinas",)),
            Comando("rodar", comando_rodar),
        )

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloRotinas":
        cfg = servicos.cfg
        relogio = RelogioRotinas(cfg.pasta_rotinas, servicos.estado, servicos.relogio)
        return cls(relogio, tarefas_rotinas(cfg.pasta_rotinas, executar=servicos.executar_rotina),
                   ligadas=cfg.rotinas_agendadas)

    def tarefas(self):
        return dict(self._tarefas)

    def rodada(self) -> None:
        if self.ligadas:
            self.relogio.verificar()


__all__ = ["ModuloRotinas", "comando_rodar", "fazer_rotinas"]
