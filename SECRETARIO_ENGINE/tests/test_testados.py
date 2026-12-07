"""Código já testado neste PC (02/12/2026): o /atualizar não repete os ~4 min de testes para a mesma árvore."""
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.workers.testados import (anotar, anotar_se_passou, arquivo_testados, arvore_limpa, ja_testado,
                                  rodada_completa)

A = "a" * 40
B = "b" * 40


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    (r / "SECRETARIO_ENGINE" / "tests").mkdir(parents=True)
    (r / "SECRETARIO_ENGINE" / "x.py").write_text("x = 1\n", encoding="utf-8")
    _git(r.parent, "init", "-q", str(r))
    _git(r, "add", "-A")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "um")
    return r


def test_anota_e_consulta(tmp_path):
    arq = tmp_path / "t.txt"
    assert not ja_testado(A, arq)
    anotar(A, arq)
    anotar(A, arq)  # repetir não duplica
    assert ja_testado(A, arq) and not ja_testado(B, arq)
    assert arq.read_text(encoding="utf-8").split() == [A]


@pytest.mark.parametrize("ruim", ["", "abc", "z" * 40, A + "\n" + B])
def test_hash_torto_nao_entra_nem_passa(tmp_path, ruim):
    arq = tmp_path / "t.txt"
    anotar(ruim, arq)
    assert not arq.exists() and not ja_testado(ruim, arq)


def test_guarda_so_as_ultimas_200(tmp_path):
    arq = tmp_path / "t.txt"
    for i in range(205):
        anotar(f"{i:040x}", arq)
    linhas = arq.read_text(encoding="utf-8").split()
    assert len(linhas) == 200 and linhas[-1] == f"{204:040x}" and not ja_testado(f"{0:040x}", arq)


def test_durante_os_testes_o_arquivo_e_temporario():
    assert "testados" in os.environ["ORQUESTRIA_TESTADOS"]
    assert arquivo_testados() != Path.home() / ".orquestria" / "testados.txt"


def test_arvore_so_com_pasta_limpa(repo):
    arvore = arvore_limpa(repo)
    assert arvore == _git(repo, "rev-parse", "HEAD^{tree}")
    (repo / "SECRETARIO_ENGINE" / "x.py").write_text("x = 2\n", encoding="utf-8")  # mudança fora de commit
    assert arvore_limpa(repo) is None
    _git(repo, "checkout", "-q", "--", ".")
    (repo / "SECRETARIO_ENGINE" / "novo.py").write_text("y = 1\n", encoding="utf-8")  # arquivo novo, sem commit
    assert arvore_limpa(repo) is None


def _config(args=(), **op):
    base = {"keyword": "", "markexpr": "", "lf": False, "failedfirst": False, "deselect": None}
    return SimpleNamespace(args=list(args), option=SimpleNamespace(**{**base, **op}))


@pytest.mark.parametrize("args,op,completa", [
    ((), {}, True), ((".",), {}, True), (("tests",), {}, True),
    (("tests/test_playlists.py",), {}, False), (("tests/test_x.py::test_y",), {}, False),
    ((), {"keyword": "spotify"}, False), ((), {"markexpr": "lento"}, False), ((), {"lf": True}, False),
    ((), {"deselect": ["tests/a.py::b"]}, False)])
def test_so_a_bateria_inteira_conta(repo, monkeypatch, args, op, completa):
    pasta = repo / "SECRETARIO_ENGINE"
    monkeypatch.chdir(pasta)
    assert rodada_completa(_config(args, **op), pasta) is completa


def test_anota_no_fim_so_se_tudo_passou(repo, monkeypatch):
    pasta = repo / "SECRETARIO_ENGINE"
    monkeypatch.chdir(pasta)
    sessao = SimpleNamespace(testsfailed=0, testscollected=10, config=_config())
    assert anotar_se_passou(SimpleNamespace(**{**vars(sessao), "testsfailed": 1}), 1, pasta) is None
    assert anotar_se_passou(SimpleNamespace(**{**vars(sessao), "config": _config(keyword="x")}), 0, pasta) is None
    arvore = anotar_se_passou(sessao, 0, pasta)
    assert arvore and ja_testado(arvore)
