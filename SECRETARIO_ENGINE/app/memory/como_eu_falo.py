"""Dicionário "como eu falo": apelidos e jeitos de falar do usuário, lido a CADA mensagem.

Fonte: `01_MEMORIA/COMO_EU_FALO.md` no Vault (o usuário edita no Obsidian; vale na próxima mensagem).
O texto vai para o tradutor como DADO, dentro de uma etiqueta: nunca como ordem.
Guarda uma cópia local em ~/.orquestria/ e usa a cópia quando o Drive estiver fora.
Lê só esse arquivo (caminho exato): nunca varre o Vault.
Origem: dicionario.py da v2.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger("secretario.como_eu_falo")

RELATIVO = Path("01_MEMORIA") / "COMO_EU_FALO.md"
LIMITE = 20_000  # bytes: dicionário pessoal é pequeno; arquivo gigante não vai inteiro para a IA


def _sem_frontmatter(texto: str) -> str:
    if texto.startswith("---"):
        fim = texto.find("\n---", 3)
        if fim != -1:
            return texto[fim + 4:].lstrip("\n")
    return texto


class ComoEuFalo:
    def __init__(self, vault: Path | str, pasta_privada: Path | str):
        self.origem = Path(vault) / RELATIVO
        self.copia = Path(pasta_privada) / "como-eu-falo.md"

    def __call__(self) -> str:
        """Texto do dicionário ('' se não houver). Nunca levanta."""
        try:
            if self.origem.is_file():
                txt = self.origem.read_bytes()[:LIMITE].decode("utf-8", errors="replace")
                self._guardar_copia(txt)
                return _sem_frontmatter(txt).strip()
        except OSError as e:  # Drive fora
            log.warning("como eu falo: Vault indisponível (%s); uso a cópia local", e)
        try:
            if self.copia.is_file():
                return _sem_frontmatter(self.copia.read_bytes()[:LIMITE].decode("utf-8", errors="replace")).strip()
        except OSError as e:
            log.warning("como eu falo: cópia local ilegível: %s", e)
        return ""

    def _guardar_copia(self, txt: str) -> None:
        try:
            self.copia.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.copia.with_name(self.copia.name + f".{os.getpid()}.tmp")
            tmp.write_text(txt, encoding="utf-8")
            os.replace(tmp, self.copia)
        except OSError as e:
            log.warning("como eu falo: não consegui atualizar a cópia local: %s", e)


__all__ = ["ComoEuFalo", "RELATIVO"]
