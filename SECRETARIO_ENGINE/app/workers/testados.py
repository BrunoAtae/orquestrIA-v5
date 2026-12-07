"""Código já testado neste PC (02/12/2026, pedido do usuário: "4 minutos toda vez que eu atualizar?").

Antes, o mesmo código era testado duas vezes: no ramo, antes do pedido de revisão, e de novo no `/atualizar`, depois
do Merge (~4 min calado). Agora, toda vez que a bateria INTEIRA passa numa pasta do Git sem nenhuma mudança fora de
commit, o hash da árvore do Git (a "impressão digital" de todos os arquivos, `HEAD^{tree}`) é anotado aqui. No
`/atualizar`, se a árvore que veio do GitHub já está anotada, os testes não são repetidos: é exatamente o mesmo
conteúdo, byte a byte. Árvore diferente (por exemplo, dois pedidos juntados no GitHub): roda tudo, como antes.

- Só anota rodada completa: sem `-k`, sem `-m`, sem `--lf` e sem escolher arquivo ou teste.
- Fica em `~/.orquestria/testados.txt` (fora do Vault; só o Python escreve). `ORQUESTRIA_TESTADOS` troca o arquivo
  (usado nos testes).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("secretario.programar")

GIT = shutil.which("git") or "git"
MAX_LINHAS = 200
_HASH = re.compile(r"^[0-9a-f]{40}$")


def arquivo_testados() -> Path:
    return Path(os.environ.get("ORQUESTRIA_TESTADOS") or Path.home() / ".orquestria" / "testados.txt")


def _git(repo: Path, *args: str) -> Optional[str]:
    try:
        r = subprocess.run([GIT, "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def arvore_limpa(repo: Path) -> Optional[str]:
    """Hash da árvore do commit atual, só se não há NADA fora de commit (nem arquivo novo); senão None."""
    status = _git(repo, "status", "--porcelain")
    if status is None or status != "":
        return None
    arvore = _git(repo, "rev-parse", "HEAD^{tree}")
    return arvore if arvore and _HASH.match(arvore) else None


def ja_testado(arvore: str, arq: Optional[Path] = None) -> bool:
    if not arvore or not _HASH.match(arvore):
        return False
    try:
        linhas = (arq or arquivo_testados()).read_text(encoding="utf-8").split()
    except OSError:
        return False
    return arvore in linhas


def anotar(arvore: str, arq: Optional[Path] = None) -> None:
    if not _HASH.match(arvore or ""):
        return
    arq = arq or arquivo_testados()
    try:
        velhas = arq.read_text(encoding="utf-8").split() if arq.exists() else []
        novas = ([a for a in velhas if a != arvore] + [arvore])[-MAX_LINHAS:]
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(".tmp")
        tmp.write_text("\n".join(novas) + "\n", encoding="utf-8")
        os.replace(tmp, arq)
    except OSError as e:  # anotar nunca derruba nada: na pior hipótese o /atualizar testa de novo
        log.warning("não consegui anotar a árvore testada: %s", type(e).__name__)


def rodada_completa(config: Any, pasta_engine: Path) -> bool:
    """A bateria inteira, sem filtro: só ela prova a árvore toda."""
    op = config.option
    if getattr(op, "keyword", "") or getattr(op, "markexpr", "") or getattr(op, "lf", False) \
            or getattr(op, "failedfirst", False) or getattr(op, "deselect", None):
        return False
    pasta = pasta_engine.resolve()
    aceitos = {pasta, (pasta / "tests").resolve()}
    for a in config.args or []:
        if "::" in a:
            return False
        if (pasta / a).resolve() not in aceitos and Path(a).resolve() not in aceitos:
            return False
    return True


def anotar_se_passou(session: Any, exitstatus: int, pasta_engine: Path) -> Optional[str]:
    """Chamado no fim do pytest (conftest). Devolve a árvore anotada ou None."""
    if exitstatus != 0 or session.testsfailed or not session.testscollected:
        return None
    if not rodada_completa(session.config, pasta_engine):
        return None
    arvore = arvore_limpa(pasta_engine.parent)
    if arvore:
        anotar(arvore)
    return arvore


__all__ = ["arvore_limpa", "ja_testado", "anotar", "anotar_se_passou", "rodada_completa", "arquivo_testados"]
