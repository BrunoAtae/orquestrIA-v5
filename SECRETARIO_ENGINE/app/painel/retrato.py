"""Retrato do painel (27/11/2026): o motor grava, a cada poucos segundos, o que o painel mostra num único arquivo
privado (<pasta_privada>/painel/estado.json). O "Painel do Maestro" instalado como app do Claude lê só esse arquivo.

Por quê: a janela do app não consegue falar com o computador pela rede (bloqueio connect-src, testado na etapa 5);
com o acesso total ela lê arquivos. Um arquivo só, já pronto, mantém a lógica no Python (a autoridade) e deixa a
página do app sem nenhum código de gravar, apagar ou rodar programa.

- Roda numa linha de execução própria: o ciclo do motor fica parado durante uma tarefa longa do Claude, e o
  painel precisa continuar mostrando o andamento.
- Só lê o estado (usa `coletar`, o mesmo do painel do Edge, já testado). Escreve apenas o retrato, fora do Vault.
- Nunca derruba o motor: erro vira log e a próxima volta tenta de novo.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Callable, Optional

from app.config import Config
from app.painel.servidor import coletar

log = logging.getLogger("secretario.painel")


def arquivo_retrato(cfg: Config) -> Path:
    return cfg.pasta_privada / "painel" / "estado.json"


def gravar_retrato(cfg: Config, coletor: Callable[[Config], dict] = coletar, **extra) -> Path:
    dados = coletor(cfg)
    dados["retrato"] = {"intervalo_s": cfg.painel_retrato_s, **extra}
    arq = arquivo_retrato(cfg)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_name(arq.name + ".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(arq)  # troca de uma vez: quem lê nunca pega o arquivo pela metade
    return arq


class Retratista(threading.Thread):
    def __init__(self, cfg: Config, parar: threading.Event, coletor: Callable[[Config], dict] = coletar):
        super().__init__(name="retrato-painel", daemon=True)
        self.cfg, self.parar, self.coletor = cfg, parar, coletor
        self.voltas = 0
        self.ultimo_erro: Optional[str] = None

    def _uma(self, **extra) -> None:
        try:
            gravar_retrato(self.cfg, self.coletor, **extra)
            self.voltas += 1
            self.ultimo_erro = None
        except Exception as e:  # noqa: BLE001 - o retrato nunca derruba o motor
            if self.ultimo_erro != type(e).__name__:
                log.exception("painel: não consegui gravar o retrato")
            self.ultimo_erro = type(e).__name__

    def run(self) -> None:
        self._uma()
        while not self.parar.wait(self.cfg.painel_retrato_s):
            self._uma()

    def encerrar(self, quando: str) -> None:
        """Último retrato, avisando que o motor desligou de propósito (a página mostra "parado")."""
        self.join(timeout=5)
        self._uma(motor_desligado=quando)
