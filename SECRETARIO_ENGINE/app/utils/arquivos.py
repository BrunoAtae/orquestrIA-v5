"""Gravação segura de arquivos.

- `gravar_atomico`: escreve num temporário e troca de uma vez (quem lê vê o arquivo velho ou o novo,
  nunca um pedaço). Tenta de novo se o Drive ou o antivírus estiver segurando o arquivo.
- `criar_exclusivo`: cria só se não existir (dois processos nunca ganham o mesmo nome).
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

_TENTATIVAS = 6


def _tmp_ao_lado(destino: Path, texto: str) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(f".{destino.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)
        f.flush()
        os.fsync(f.fileno())
    return tmp


def _com_tentativas(acao) -> Any:
    for i in range(_TENTATIVAS):
        try:
            return acao()
        except PermissionError:  # Drive/antivírus segurando o arquivo por um instante
            if i == _TENTATIVAS - 1:
                raise
            time.sleep(0.05 * 2 ** i)


def gravar_atomico(destino: Path | str, texto: str) -> None:
    destino = Path(destino)
    tmp = _tmp_ao_lado(destino, texto)
    try:
        _com_tentativas(lambda: os.replace(tmp, destino))
    finally:
        tmp.unlink(missing_ok=True)


def criar_exclusivo(destino: Path | str, texto: str) -> bool:
    """True se criou; False se o arquivo já existia (nada é sobrescrito)."""
    destino = Path(destino)
    tmp = _tmp_ao_lado(destino, texto)

    def _criar() -> bool:
        try:
            if os.name == "nt":
                os.rename(tmp, destino)  # no Windows, rename falha se o destino existe
            else:
                os.link(tmp, destino)    # idem no POSIX
            return True
        except FileExistsError:
            return False

    try:
        return _com_tentativas(_criar)
    finally:
        tmp.unlink(missing_ok=True)


def mover(origem: Path | str, destino: Path | str) -> None:
    """Move de uma vez (mesmo disco), tentando de novo se o Drive estiver segurando o arquivo."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    _com_tentativas(lambda: os.replace(origem, destino))


def para_json(dados: Any) -> str:
    return json.dumps(dados, ensure_ascii=False, indent=2, default=str) + "\n"


def ler_json(caminho: Path | str) -> Any:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))
