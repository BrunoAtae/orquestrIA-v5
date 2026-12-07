"""Módulo: o vigia (avisos sem você perguntar). O trabalho fica em `app/workers/vigia.py`; aqui só a ficha.

- Não tem tipo de pedido nem comando: ele só LÊ (e-mail importante novo e compromisso chegando) e avisa no
  Telegram. Nada é feito por ele; agir é sempre por pedido.
- Liga com `vigia_ligado` (padrão: sim). Sem Telegram, não roda (não teria para quem avisar).
- Usa o Gmail e a Agenda que o motor já montou (`servicos.integracoes`).
"""
from __future__ import annotations

from typing import Callable, Optional

from app.modulos.base import Ligacoes, Modulo, Servicos
from app.workers.vigia import Vigia


class ModuloVigia(Modulo):
    nome = "vigia"
    mexe_no_pc = False

    def __init__(self, vigia: Optional[Vigia]):
        self.vigia = vigia
        self.avisar: Optional[Callable[[str], object]] = None

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloVigia":
        cfg = servicos.cfg
        if not cfg.vigia_ligado:
            return cls(None)
        integ = servicos.integracoes or {}
        return cls(Vigia(cfg.pasta_estado, servicos.relogio, gmail=integ.get("gmail"), agenda=integ.get("agenda"),
                         fuso=cfg.fuso, a_cada_min=cfg.vigia_a_cada_min, antes_min=cfg.vigia_antes_min))

    def tarefas(self):
        return {}

    def ligar(self, ligacoes: Ligacoes) -> None:
        self.avisar = ligacoes.avisar_dono

    def rodada(self) -> None:
        if self.vigia is not None and self.avisar is not None:
            self.vigia.verificar(self.avisar)


__all__ = ["ModuloVigia"]
