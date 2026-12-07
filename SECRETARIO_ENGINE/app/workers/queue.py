"""Fila: derivada do status QUEUED (não há cópia separada). Ordem: prioridade, depois o mais antigo."""
from __future__ import annotations

from typing import Optional

from app.core.contracts import Status, TaskRequest
from app.core.state_manager import Estado

PRIORIDADE = {"high": 0, "normal": 1, "low": 2}


def ordenar(pedidos: list[TaskRequest]) -> list[TaskRequest]:
    return sorted(pedidos, key=lambda r: (PRIORIDADE[r.priority], r.created_at, r.request_id))


def proximo(estado: Estado) -> Optional[TaskRequest]:
    return estado.proximo_da_fila()  # F1: cada armazém sabe achar o próximo (arquivos ou banco)
