"""Hora: sempre com fuso; formato ISO de segundos."""
from datetime import datetime, timedelta, timezone

from app.utils.time import agora, fuso_horario, iso


def test_agora_tem_fuso_de_brasilia():
    dt = agora("America/Sao_Paulo")
    assert dt.tzinfo is not None
    assert dt.utcoffset() == timedelta(hours=-3)


def test_fuso_invalido_cai_para_menos_3():
    assert fuso_horario("Lugar/Inexistente").utcoffset(None) == timedelta(hours=-3)


def test_iso_em_segundos():
    dt = datetime(2026, 11, 24, 21, 0, 5, 123456, tzinfo=timezone(timedelta(hours=-3)))
    assert iso(dt) == "2026-11-24T21:00:05-03:00"
