"""Trava invisível anti-abuso do Secretário/Haiku e alerta de gasto ao dono (F2, Tarefa 4).

Etapa 6: Haiku e Secretário são ILIMITADOS para o usuário, sem contador na tela. Só existe uma trava contra
robô/uso anormal: limite por minuto + teto diário alto. Uso normal nunca chega nela.
Os números NÃO têm padrão aqui: vêm do script `calcular_cota` (regra 4), aprovados pelo dono.
"""
from __future__ import annotations

import logging
import threading
from collections import deque
from datetime import datetime, timedelta
from typing import Callable

from app.gateway.contrato import PAPEIS_SEM_COTA, GatewayErro
from app.gateway.livro import LivroDeCusto, inicio_do_dia, inicio_do_mes
from app.gateway.precos import dolares

log = logging.getLogger("secretario.gateway")
FALTA_NUMERO = "falta o teto anti-abuso; rode o calcular_cota e copie os números para o gateway.toml"


def _positivo(nome: str, v: object) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
        raise ValueError(f"{nome}: {FALTA_NUMERO}")
    return v


class TravaAbuso:
    def __init__(self, livro: LivroDeCusto, relogio: Callable[[], datetime], por_minuto: int, teto_dia: int):
        self.livro = livro
        self.relogio = relogio
        self.por_minuto = _positivo("trava.por_minuto", por_minuto)
        self.teto_dia = _positivo("trava.teto_dia", teto_dia)
        self._janelas: dict[str, deque] = {}
        self._trava = threading.Lock()

    def conferir(self, dono: str) -> None:
        """Barra ANTES de chamar a IA. Passou: conta esta chamada na janela do minuto."""
        agora = self.relogio()
        with self._trava:
            janela = self._janelas.setdefault(dono, deque())
            while janela and agora - janela[0] >= timedelta(seconds=60):
                janela.popleft()
            if len(janela) >= self.por_minuto:
                log.warning("trava anti-abuso: limite por minuto para um usuário")  # sem o id, sem texto
                raise GatewayErro("devagar")
            if self.livro.chamadas(dono, inicio_do_dia(agora), PAPEIS_SEM_COTA) >= self.teto_dia:
                log.warning("trava anti-abuso: teto diário para um usuário")
                raise GatewayErro("limite_do_dia")
            janela.append(agora)


class AlertaDono:
    """Avisa o dono UMA vez por mês quando o gasto do Secretário (todos os usuários) passa do limite.
    O mês avisado fica só na memória: se o servidor reiniciar, pode avisar de novo uma vez naquele mês."""

    def __init__(self, livro: LivroDeCusto, relogio: Callable[[], datetime], limite_micro_usd: int,
                 avisar: Callable[[str], None]):
        self.livro = livro
        self.relogio = relogio
        self.limite_micro_usd = _positivo("alerta.limite_micro_usd", limite_micro_usd)
        self.avisar = avisar
        self._mes_avisado: tuple[int, int] | None = None
        self._trava = threading.Lock()

    def depois_de_chamar(self) -> None:
        agora = self.relogio()
        mes = (agora.year, agora.month)
        with self._trava:
            if self._mes_avisado == mes:
                return
            total = self.livro.consumo_micro_usd(None, inicio_do_mes(agora), PAPEIS_SEM_COTA)
            if total <= self.limite_micro_usd:
                return
            self._mes_avisado = mes
        texto = (f"⚠️ Gateway: o gasto com o Secretário (Haiku) neste mês passou de US$ {dolares(self.limite_micro_usd)} "
                 f"(está em US$ {dolares(total)}). Os usuários não foram bloqueados; veja o painel de administração.")
        try:
            self.avisar(texto)
        except Exception:  # noqa: BLE001 - o aviso nunca derruba a chamada do usuário
            log.exception("não consegui avisar o dono sobre o gasto do Secretário")


__all__ = ["TravaAbuso", "AlertaDono", "FALTA_NUMERO"]
