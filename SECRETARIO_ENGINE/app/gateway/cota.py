"""Cota mensal do Maestro e estimativa em % (F2, Tarefa 5). Etapa 5 e 6 do plano:
- só o Maestro gasta cota; o usuário vê só PORCENTAGEM (nunca token nem dinheiro);
- a estimativa arredonda para CIMA (nunca promete menos do que vai gastar);
- esgotou: o Gateway não chama a IA e oferece versão mais simples ou esperar o próximo mês;
- mês = mês do calendário no fuso do relógio do sistema (America/Sao_Paulo).
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.gateway.contrato import PAPEIS_MAESTRO, GatewayErro
from app.gateway.livro import LivroDeCusto, inicio_do_mes
from app.gateway.precos import TabelaPrecos


class ItemEstimativa(BaseModel):
    model_config = ConfigDict(extra="forbid")
    papel: str = Field(pattern=r"^maestro_(planejador|executor|revisor)$")
    modelo: Optional[str] = None  # vazio = o modelo padrão do papel (o Gateway preenche)
    tokens_entrada: int = Field(ge=0)
    tokens_saida: int = Field(ge=0)


class EstimativaMaestro(BaseModel):
    """A F6 monta a partir do plano (uma linha por chamada prevista)."""
    model_config = ConfigDict(extra="forbid")
    itens: list[ItemEstimativa] = Field(min_length=1, max_length=200)


class EstimativaCota(BaseModel):
    custo_pct: int
    cabe: bool
    restante_pct_depois: int


class SituacaoCota(BaseModel):
    usado_pct: int
    restante_pct: int


def _pct_para_cima(parte: int, todo: int) -> int:
    return -(-parte * 100 // todo)


class CotaMaestro:
    def __init__(self, livro: LivroDeCusto, precos: TabelaPrecos, relogio: Callable[[], datetime],
                 cota_mensal_micro_usd: Callable[[str], int], admin_id: Optional[str] = None,
                 admin_sem_cota: bool = False):
        self.livro = livro
        self.precos = precos
        self.relogio = relogio
        self.cota_mensal = cota_mensal_micro_usd  # plano único hoje: o mesmo valor para todos
        self.admin_id = admin_id
        self.admin_sem_cota = admin_sem_cota

    def _cota(self, dono: str) -> int:
        v = self.cota_mensal(dono)
        return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0

    def _usado(self, dono: str) -> int:
        return self.livro.consumo_micro_usd(dono, inicio_do_mes(self.relogio()), PAPEIS_MAESTRO)

    def _sem_cota(self, dono: str) -> bool:
        return self.admin_sem_cota and self.admin_id is not None and dono == self.admin_id

    def situacao(self, dono: str) -> SituacaoCota:
        if self._sem_cota(dono):
            return SituacaoCota(usado_pct=0, restante_pct=100)
        cota = self._cota(dono)
        if not cota:
            return SituacaoCota(usado_pct=100, restante_pct=0)
        usado = min(_pct_para_cima(self._usado(dono), cota), 100)
        return SituacaoCota(usado_pct=usado, restante_pct=100 - usado)

    def estimar(self, dono: str, est: EstimativaMaestro) -> EstimativaCota:
        custo = 0
        for item in est.itens:
            if not item.modelo:
                raise ValueError("item da estimativa sem modelo (use Gateway.estimar_maestro, que preenche)")
            custo += self.precos.custo_micro_usd(item.modelo, item.tokens_entrada, item.tokens_saida)
        if self._sem_cota(dono):
            return EstimativaCota(custo_pct=0, cabe=True, restante_pct_depois=100)
        cota = self._cota(dono)
        if not cota:
            return EstimativaCota(custo_pct=100, cabe=False, restante_pct_depois=0)
        usado = self._usado(dono)
        return EstimativaCota(custo_pct=_pct_para_cima(custo, cota), cabe=usado + custo <= cota,
                              restante_pct_depois=max(0, 100 - _pct_para_cima(usado + custo, cota)))

    def conferir_antes_de_chamar(self, dono: str) -> None:
        if self._sem_cota(dono):
            return
        cota = self._cota(dono)
        if not cota or self._usado(dono) >= cota:
            raise GatewayErro("cota_maestro")


__all__ = ["CotaMaestro", "EstimativaMaestro", "ItemEstimativa", "EstimativaCota", "SituacaoCota"]
