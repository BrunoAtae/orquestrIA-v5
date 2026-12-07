"""Recuperação depois de o programa cair (Vault: 00_SISTEMA/FLUXO.md, "Recuperação após desligar").

Na partida, com a trava de instância nas mãos (ninguém mais está rodando):
1. Pedidos em RUNNING ou VERIFYING ficaram órfãos -> INTERRUPTED ("o programa caiu no meio").
2. Cada INTERRUPTED é decidido:
   - efeito incerto (não dá para saber se algo externo aconteceu) -> pede ajuda (AWAITING_APPROVAL);
   - quedas esgotadas (`max_tentativas` quedas de verdade) -> pede ajuda;
   - senão -> retoma (QUEUED). O diário de efeitos garante que nada já feito seja repetido.
   Desligar na mão (Ctrl+C) não conta como queda: o pedido só é retomado.
3. Devolve o "resumo do que perdeu" (o Telegram avisa a partir da Fase 3).
Origem: "resumo do que perdeu" do nucleo.py da v2.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from app.core.contracts import Status, TaskRequest
from app.core.permissions import Aprovacoes
from app.core.state_manager import Estado

log = logging.getLogger("secretario.recuperacao")

EM_VOO = (Status.RUNNING, Status.VERIFYING)
MOTIVO_QUEDA = "o programa caiu"
MOTIVO_PARADA = "parado pelo usuário"


def quedas(req: TaskRequest) -> int:
    """Quantas vezes o programa caiu de verdade durante este pedido (parada na mão não conta)."""
    return sum(1 for h in req.history if h.para is Status.INTERRUPTED and h.motivo.startswith(MOTIVO_QUEDA))


@dataclass
class Resumo:
    interrompidos: list[str] = field(default_factory=list)
    retomados: list[str] = field(default_factory=list)
    pediram_ajuda: list[str] = field(default_factory=list)

    def texto(self) -> str:
        if not self.interrompidos:
            return "Nada ficou pela metade."
        partes = [f"{len(self.interrompidos)} pedido(s) ficaram pela metade quando o programa parou."]
        if self.retomados:
            partes.append(f"Retomados: {', '.join(self.retomados)}.")
        if self.pediram_ajuda:
            partes.append(f"Precisam da sua decisão: {', '.join(self.pediram_ajuda)}.")
        return " ".join(partes)

    def como_dict(self) -> dict:
        return {"interrompidos": self.interrompidos, "retomados": self.retomados,
                "pediram_ajuda": self.pediram_ajuda, "texto": self.texto()}


class Recuperacao:
    def __init__(self, estado: Estado, aprovacoes: Aprovacoes, relogio: Callable[[], datetime],
                 max_tentativas: int = 3):
        self.estado = estado
        self.aprovacoes = aprovacoes
        self.relogio = relogio
        self.max_tentativas = max_tentativas

    def decidir(self, req: TaskRequest) -> TaskRequest:
        """INTERRUPTED -> QUEUED (retoma) ou AWAITING_APPROVAL (pede ajuda)."""
        motivo = req.history[-1].motivo if req.history else ""
        agora = self.relogio()
        if motivo.startswith("efeito_incerto"):
            ajuda = f"Não sei se o passo terminou antes da queda. Posso refazer? ({motivo[:200]})"
        elif quedas(req) >= self.max_tentativas:
            ajuda = f"O programa caiu {quedas(req)} vezes no meio deste pedido. Tento de novo?"
        else:
            return self.estado.salvar(req.transitar(Status.QUEUED, agora, "retomado após a queda"))
        self.aprovacoes.solicitar(req, ajuda, agora, tipo="ajuda")
        return self.estado.salvar(req.transitar(Status.AWAITING_APPROVAL, agora, "pedido de ajuda: " + ajuda[:300]))

    def na_partida(self) -> Resumo:
        resumo = Resumo()
        # F1 (4b): no Supabase, só o que está parado há mais de 2 min (outra cópia do servidor pode estar viva)
        orfaos = getattr(self.estado, "em_voo_orfaos", None)
        for req in (orfaos() if orfaos is not None else self.estado.listar(EM_VOO)):
            req = self.estado.salvar(req.transitar(Status.INTERRUPTED, self.relogio(),
                                                   f"{MOTIVO_QUEDA} durante '{req.status}'"))
            resumo.interrompidos.append(req.request_id)
        for req in self.estado.listar({Status.INTERRUPTED}):
            if req.request_id not in resumo.interrompidos:
                resumo.interrompidos.append(req.request_id)
            depois = self.decidir(req)
            (resumo.retomados if depois.status is Status.QUEUED else resumo.pediram_ajuda).append(req.request_id)
        log.info("recuperação: %s", resumo.texto())
        return resumo
