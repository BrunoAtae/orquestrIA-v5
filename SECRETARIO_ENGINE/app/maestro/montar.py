"""Montagem do Maestro em equipe no motor do PC (F6, Tarefa 8). Na nuvem, quem monta é a F3, com o Gateway e os
Registros da F1 e o `criar_trabalho_pc` dela. Aqui, no PC do dono: Gateway pelo `gateway_arquivo`, custo anotado em
memória (some ao religar), entregas na pasta privada e o dono = `ORQUESTRIA_ADMIN_ID`."""
from __future__ import annotations

import logging
import os

from app.agents.claude_cli import ClaudeCLI
from app.gateway import LivroMemoria, montar_gateway
from app.maestro.entregas import EntregasNaPasta
from app.maestro.equipe import Equipe
from app.maestro.estimativa import ParametrosEstimativa
from app.maestro.tarefas import TarefaExecutarEquipe, TarefaPlanejarEquipe

log = logging.getLogger("secretario.maestro")


def montar_maestro_equipe(servicos):
    cfg = servicos.cfg
    arquivo = str(cfg.dados.get("gateway_arquivo") or "")
    if not arquivo:
        raise ValueError("maestro_equipe = true precisa de gateway_arquivo (caminho do gateway.toml)")
    gateway = montar_gateway(arquivo, os.environ, LivroMemoria(servicos.relogio),
                             ClaudeCLI(timeout_s=cfg.maestro_timeout_s), avisar_dono=lambda t: log.warning("%s", t),
                             relogio=servicos.relogio, pasta_temporaria=cfg.pasta_privada / "gateway_tmp")
    pasta = cfg.pasta_privada / "maestro"
    equipe = Equipe(gateway, EntregasNaPasta(pasta), pasta / "areas")
    dono = (os.environ.get("ORQUESTRIA_ADMIN_ID") or "").strip().lower() or None
    planejar = TarefaPlanejarEquipe(equipe, gateway, ParametrosEstimativa.de_arquivo(), dono_padrao=dono,
                                    andamento=servicos.andamento)
    return planejar, TarefaExecutarEquipe(equipe, andamento=servicos.andamento)


def montar_maestro_nuvem(servicos, entregas=None):
    """Na nuvem (junção da Frente B): o Gateway já montado pelo servidor, entregas no Storage do Supabase (bucket
    `entregas`, 014), custo e Central pelos Registros da F1 e, se ligada, a memória (F8) como contexto do plano.
    O dono vem de cada pedido (não há dono padrão). O `criar_trabalho_pc` (mãos locais) é ligado pelo servidor
    depois de montar a API (`Equipe.criar_trabalho_pc`)."""
    from app.juncao_nuvem import PASTA_TRABALHO
    from app.maestro.entregas import EntregasSupabase
    gateway = servicos.gateway
    if gateway is None:
        raise ValueError("o Maestro na nuvem precisa do Gateway (ORQUESTRIA_GATEWAY_TOML)")
    if entregas is None:  # o mesmo endereço, chave e transporte do banco da F1 (nada lido de novo do ambiente)
        cli = servicos.armazem.cliente
        entregas = EntregasSupabase(cli.url, cli._chave, transporte=cli._http)
    equipe = Equipe(gateway, entregas, PASTA_TRABALHO / "maestro_areas")
    memoria = getattr(servicos, "memoria", None)
    registros = getattr(servicos.armazem, "registros", None)
    planejar = TarefaPlanejarEquipe(equipe, gateway, ParametrosEstimativa.de_arquivo(), dono_padrao=None,
                                    andamento=servicos.andamento,
                                    contexto=memoria.contexto if memoria is not None else None)
    return planejar, TarefaExecutarEquipe(equipe, registros=registros, andamento=servicos.andamento)


__all__ = ["montar_maestro_equipe", "montar_maestro_nuvem"]
