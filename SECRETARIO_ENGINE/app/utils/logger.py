"""Log com rotação. Segredo nunca vai para o arquivo: a máscara roda sobre a linha
inteira já formatada, inclusive o traceback. Origem: configurar_logs() e mascarar_token() da v2."""
from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path
from typing import Iterable, Optional

# Sem \b no início: na URL do Telegram o token vem colado em "bot" (".../bot123456:ABC...").
# Na v2 o \b fazia a máscara falhar nesse caso.
_RE_TOKEN_TELEGRAM = re.compile(r"(?<!\d)\d{6,}:[A-Za-z0-9_-]{30,}")
_RUIDOSAS = ("httpx", "httpcore", "telegram", "telegram.ext", "apscheduler", "hpack")


def mascarar(texto: str, segredos: Iterable[Optional[str]] = ()) -> str:
    for s in segredos:
        if s:
            texto = texto.replace(s, "***")
    return _RE_TOKEN_TELEGRAM.sub("***", texto)


class _FormatadorComMascara(logging.Formatter):
    def __init__(self, segredos: Iterable[Optional[str]]):
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self._segredos = [s for s in segredos if s]

    def format(self, record: logging.LogRecord) -> str:
        return mascarar(super().format(record), self._segredos)


def configurar_logs(pasta_logs: Path | str, segredos: Iterable[Optional[str]] = (),
                    nivel: int = logging.INFO, nome: str = "secretario") -> logging.Logger:
    """Log em <pasta_logs>/secretario.log (1 MB x 5). Chamar de novo não duplica o arquivo."""
    pasta = Path(pasta_logs)
    pasta.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger(nome)
    log.setLevel(nivel)
    destino = str((pasta / "secretario.log").resolve())
    handler = next((h for h in log.handlers
                    if isinstance(h, logging.FileHandler) and h.baseFilename == destino), None)
    if handler is None:
        handler = logging.handlers.RotatingFileHandler(destino, maxBytes=1_000_000, backupCount=5,
                                                       encoding="utf-8")
        log.addHandler(handler)
    handler.setFormatter(_FormatadorComMascara(segredos))
    for ruidosa in _RUIDOSAS:  # em INFO, as bibliotecas de rede imprimem a URL com o token
        logging.getLogger(ruidosa).setLevel(logging.WARNING)
    return log
