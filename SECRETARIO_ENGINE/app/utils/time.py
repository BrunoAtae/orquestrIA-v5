"""Hora com fuso. Origem: fuso_horario() do config.py da v2."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo

BRASILIA_FIXO = timezone(timedelta(hours=-3))  # Brasil sem horário de verão desde 2019


def fuso_horario(nome: str) -> tzinfo:
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(nome)
    except Exception:
        return BRASILIA_FIXO


def agora(fuso: str | tzinfo = "America/Sao_Paulo") -> datetime:
    tz = fuso_horario(fuso) if isinstance(fuso, str) else fuso
    return datetime.now(tz)


def iso(dt: datetime) -> str:
    """'2026-11-24T21:00:05-03:00' (segundos, com fuso)."""
    return dt.isoformat(timespec="seconds")
