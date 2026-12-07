"""Ajuda dos testes de SQL: ler o texto e, se `ORQUESTRIA_PG_TESTE` apontar para um Postgres, aplicar de verdade.

`ORQUESTRIA_PG_TESTE` = argumentos do psql (ex.: "-h /tmp -p 5433 -U postgres"). Sem a variável, o teste é pulado.
Cada aplicação usa um banco novo e descartável.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import uuid
from pathlib import Path

import pytest

PASTA_NUVEM = Path(__file__).resolve().parents[1] / "nuvem"
BASE_SUPABASE = Path(__file__).resolve().parent / "sql" / "supabase_minimo.sql"


def ler_sql(nome: str) -> str:
    return (PASTA_NUVEM / nome).read_text(encoding="utf-8").lower()


def trecho_create_table(sql: str, tabela: str) -> str:
    m = re.search(rf"create table if not exists public\.{tabela}\s*\((.*?)\n\);", sql, re.S)
    assert m, f"não achei create table de {tabela}"
    return m.group(1)


class Banco:
    def __init__(self, args: list[str], nome: str):
        self.args, self.nome = args, nome

    def psql(self, sql: str, *, erro_ok: bool = False) -> str:
        r = subprocess.run(["psql", *self.args, "-d", self.nome, "-v", "ON_ERROR_STOP=1", "-qAt", "-c", sql],
                           capture_output=True, text=True, timeout=60)
        if r.returncode and not erro_ok:
            raise AssertionError(r.stderr)
        return (r.stdout + (r.stderr if erro_ok else "")).strip()

    def arquivo(self, caminho: Path) -> None:
        r = subprocess.run(["psql", *self.args, "-d", self.nome, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(caminho)],
                           capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr)


@pytest.fixture
def banco():
    alvo = os.environ.get("ORQUESTRIA_PG_TESTE")
    if not alvo:
        pytest.skip("sem ORQUESTRIA_PG_TESTE (Postgres de teste)")
    args = shlex.split(alvo)
    nome = "t_" + uuid.uuid4().hex[:12]
    subprocess.run(["psql", *args, "-d", "postgres", "-qc", f"create database {nome}"], check=True,
                   capture_output=True)
    b = Banco(args, nome)
    b.arquivo(BASE_SUPABASE)
    yield b
    subprocess.run(["psql", *args, "-d", "postgres", "-qc", f"drop database {nome} with (force)"],
                   capture_output=True)
