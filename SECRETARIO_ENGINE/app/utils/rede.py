"""Rede: tentar o IPv4 antes do IPv6.

Medido em 28/11/2026 neste PC: conectar ao api.telegram.org pelo IPv6 esperava 21 s e falhava; pelo IPv4,
0,2 s. Como o Python tenta o IPv6 primeiro, toda chamada ao Telegram levava ~22 s, e o Telegram recusa a
resposta a um clique depois de ~15 s ("query is too old"): os botões pareciam não funcionar.
Aqui só se muda a ORDEM dos endereços; o IPv6 continua na lista, de reserva.

Onde é ligado: na entrada do motor (`app/motor.py`, `rodar`), para valer para tudo. O `TelegramAPI` também chama,
para o supervisor e o `scripts/configurar_telegram.py`, que usam o Telegram sem o motor. Chamar de novo não muda nada.
"""
from __future__ import annotations

import socket

_original = socket.getaddrinfo


def _ipv4_primeiro(*args, **kwargs):
    enderecos = _original(*args, **kwargs)
    return sorted(enderecos, key=lambda e: 0 if e[0] == socket.AF_INET else 1)  # sorted é estável


def preferir_ipv4() -> None:
    """Liga para o processo todo (Telegram, Google). Chamar de novo não muda nada."""
    socket.getaddrinfo = _ipv4_primeiro
