"""Ciclo de vida: trava contra duas cópias rodando ao mesmo tempo.

A trava é do próprio Windows (msvcrt.locking): se o processo morrer, o sistema solta sozinho,
então nunca sobra trava "velha". Copiada do supervisor.py da v2 (TravaInstancia), que já funciona.
O laço que religa o programa sozinho está em app/supervisor.py (Fase 7).
"""
from __future__ import annotations

import os
from pathlib import Path

CODIGO_CONFIG = 2
CODIGO_JA_RODANDO = 3
def arquivo_religar(cfg) -> Path:
    """Pedido de religar com código novo (programar_aplicar grava; o laço vê, sai com 4 e o supervisor religa)."""
    return Path(cfg.pasta_privada) / "RELIGAR"


CODIGO_RELIGAR = 4  # o motor saiu de propósito para carregar código novo (programar_aplicar): o supervisor religa já


class JaEmExecucao(Exception):
    """Outra cópia já está rodando (mensagem em português)."""


class TravaInstancia:
    def __init__(self, caminho: Path | str) -> None:
        self.caminho = Path(caminho)
        self._f = None

    def adquirir(self) -> "TravaInstancia":
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.caminho, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            raise JaEmExecucao("Já existe outra cópia do motor rodando. Não liguei de novo para não "
                               "executar nada em dobro.") from None
        self._f = f
        try:
            f.seek(0)
            f.truncate(0)
            f.write(str(os.getpid()).encode())
            f.flush()
        except OSError:
            pass
        return self

    def liberar(self) -> None:
        f, self._f = self._f, None
        if f is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        f.close()

    def __enter__(self) -> "TravaInstancia":
        return self.adquirir()

    def __exit__(self, *exc) -> None:
        self.liberar()
