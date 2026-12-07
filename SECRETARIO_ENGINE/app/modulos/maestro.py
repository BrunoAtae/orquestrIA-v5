"""Módulo: o Maestro (`/maestro`). O Opus faz um plano (`maestro_planejar`, P1), você aprova e a execução
(`maestro_executar`, P2) roda as tarefas filhas pelo orquestrador; o Opus revisa. Planejar e executar moram juntos.
O Code da porta única devolve `/maestro ...` quando o pedido precisa criar ou mudar arquivos.
O trabalho fica em `app/workers/tarefas_maestro.py` e `app/agents/maestro.py`."""
from __future__ import annotations

from app.agents.maestro import Maestro
from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_maestro import TarefaExecutarPlano, TarefaPlanejar, fazer_rodar_filho


def comando_maestro(resto: str) -> Decisao:
    texto = resto.strip()
    partes = texto.split()
    if len(partes) == 2 and partes[0].lower() == "simples" and partes[1].upper().startswith("REQ-"):
        rid = partes[1].upper()  # F6: a versão mais simples de um plano que não coube na cota (ainda pede OK)
        return NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": f"Versão simples do pedido {rid}", "simples_de": rid})
    if len(texto) < 3:
        return Responder("Faltou o pedido. Exemplo: /maestro monte um checklist de abertura da loja")
    return NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": texto[:8000]})


class ModuloMaestro(Modulo):
    nome = "maestro"
    # Os filhos são só `claude_local` (pasta do pedido, sem Bash e sem rede): não mexe no PC
    # (decisão do usuário, 29/11/2026: liberado na segunda instalação).
    mexe_no_pc = False
    tipos = (Tipo(TaskType.MAESTRO_PLANEJAR, "plano do Maestro"), Tipo(TaskType.MAESTRO_EXECUTAR, "execução de plano"))
    comandos = (Comando("maestro", comando_maestro,
                        ajuda="/maestro <pedido> — o Maestro planeja; executar o plano pede o seu OK"),)

    def __init__(self, planejar, executar):
        self.planejar, self.executar = planejar, executar

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloMaestro":
        cfg = servicos.cfg
        if cfg.estado_backend == "supabase":  # nuvem: sempre a equipe pelo Gateway (o servidor só liga com Gateway)
            from app.maestro.montar import montar_maestro_nuvem
            return cls(*montar_maestro_nuvem(servicos))
        if cfg.dados.get("maestro_equipe"):  # F6: Maestro em equipe pelo Gateway (o modo de antes fica igual)
            from app.maestro.montar import montar_maestro_equipe
            return cls(*montar_maestro_equipe(servicos))
        maestro = Maestro(servicos.cli, cfg.vault, modelo=cfg.maestro_modelo, timeout_s=cfg.maestro_timeout_s)
        executar = TarefaExecutarPlano(maestro, andamento=servicos.andamento)
        if servicos.orquestrador is not None:  # as tarefas filhas do plano andam pelo orquestrador de sempre
            executar.rodar_filho = fazer_rodar_filho(servicos.orquestrador)
        return cls(TarefaPlanejar(maestro, andamento=servicos.andamento), executar)

    @property
    def equipe(self):
        """A equipe do Maestro (F6), quando é o modo equipe. O servidor liga nela o `criar_trabalho_pc`."""
        return getattr(self.planejar, "equipe", None)

    def tarefas(self):
        return {TaskType.MAESTRO_PLANEJAR: self.planejar, TaskType.MAESTRO_EXECUTAR: self.executar}


__all__ = ["ModuloMaestro", "comando_maestro"]
