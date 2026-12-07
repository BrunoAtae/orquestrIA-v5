"""Área de trabalho isolada e temporária (F6, Tarefa 4). Uma pasta nova por trabalho, criada pelo Python,
apagada no fim (sempre no `finally`). Nenhum caminho vem do texto do usuário sem passar por `nome_seguro`."""
from __future__ import annotations

import secrets
import shutil
import threading
from pathlib import Path

from app.maestro.plano import nome_seguro

LIMITE_ARQUIVO = 2 * 1024 * 1024     # 2 MB por arquivo
LIMITE_TRABALHO = 20 * 1024 * 1024   # 20 MB por trabalho


class AreaErro(Exception):
    pass


class AreaTrabalho:
    def __init__(self, pasta: Path):
        self.pasta = pasta
        self._total = 0
        self._trava = threading.Lock()  # executores em paralelo gravam ao mesmo tempo

    @classmethod
    def criar(cls, base: Path | str, request_id: str) -> "AreaTrabalho":
        seguro = "".join(c if c.isalnum() or c in "-_" else "_" for c in request_id)[:60]
        pasta = Path(base) / f"{seguro}-{secrets.token_hex(4)}"
        pasta.mkdir(parents=True, exist_ok=False)
        return cls(pasta)

    def _caminho(self, nome: str) -> Path:
        try:
            rel = nome_seguro(nome)
        except ValueError as e:
            raise AreaErro(str(e)) from None
        alvo = (self.pasta / rel).resolve()
        if self.pasta.resolve() not in alvo.parents:
            raise AreaErro(f"fora da área do trabalho: {nome!r}")
        return alvo

    def gravar(self, nome: str, conteudo: str | bytes) -> Path:
        dados = conteudo.encode("utf-8") if isinstance(conteudo, str) else bytes(conteudo)
        if len(dados) > LIMITE_ARQUIVO:
            raise AreaErro(f"arquivo grande demais: {nome!r}")
        alvo = self._caminho(nome)
        with self._trava:
            if self._total + len(dados) > LIMITE_TRABALHO:
                raise AreaErro("o trabalho passou do limite de tamanho")
            self._total += len(dados)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(dados)
        return alvo

    def ler(self, nome: str) -> str:
        alvo = self._caminho(nome)
        return alvo.read_text(encoding="utf-8", errors="replace") if alvo.is_file() else ""

    def ler_bytes(self, nome: str) -> bytes:
        return self._caminho(nome).read_bytes()

    def existe(self, nome: str) -> bool:
        return self._caminho(nome).is_file()

    def apagar(self) -> None:
        shutil.rmtree(self.pasta, ignore_errors=True)


__all__ = ["AreaTrabalho", "AreaErro", "LIMITE_ARQUIVO", "LIMITE_TRABALHO"]
