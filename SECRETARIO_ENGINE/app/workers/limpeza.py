"""Limpeza semanal do cache do Windows (pedido do usuário, 26/11/2026: "a cada semana teria que ser limpo a pasta
cache do windows").

O que limpa: os arquivos temporários do usuário (%LOCALAPPDATA%/Temp) e os do Windows (C:/Windows/Temp).
- Só arquivos parados há mais de `idade_dias` (padrão 2): o que está em uso agora fica.
- Arquivo travado ou sem permissão: pula e conta, não é erro.
- Fica de fora a pasta Temp/claude (as sessões do Claude Code que podem estar abertas).
- É cache: apaga de vez (mandar para a Lixeira só mudaria o lixo de lugar).
- Os números (MB, quantidade) são contados por este código.
Avisa com uma janela na tela e com a mensagem final do pedido no Telegram.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any, Iterable

from pydantic import BaseModel, ConfigDict

from app.core.contracts import Evidence, TaskRequest

log = logging.getLogger("secretario.limpeza")

PASTAS_CACHE = (Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "Temp",
                Path(os.environ.get("SystemRoot", "C:/Windows")) / "Temp")
FORA = ("claude",)  # subpastas do Temp que nunca entram


def _mb(b: int) -> str:
    return f"{b / 1024 / 1024:.0f} MB" if b >= 1024 * 1024 else f"{b / 1024:.0f} KB"


def limpar(pastas: Iterable[Path], idade_dias: float = 2, agora: float | None = None) -> dict:
    limite = (agora if agora is not None else time.time()) - idade_dias * 86400
    total = {"bytes": 0, "apagados": 0, "em_uso": 0, "pastas": []}
    for raiz in pastas:
        raiz = Path(raiz)
        if not raiz.is_dir():
            continue
        total["pastas"].append(str(raiz))
        for dirpath, dirnames, arquivos in os.walk(raiz, topdown=False, onerror=lambda e: None):
            atual = Path(dirpath)
            rel = atual.relative_to(raiz).parts
            if rel and rel[0].lower() in FORA:
                continue
            for nome in arquivos:
                arq = atual / nome
                try:
                    st = arq.lstat()
                    if st.st_mtime > limite:
                        continue
                    arq.unlink()
                    total["bytes"] += st.st_size
                    total["apagados"] += 1
                except OSError:
                    total["em_uso"] += 1
            if atual != raiz:
                try:
                    if atual.stat().st_mtime <= limite:
                        atual.rmdir()  # pasta parada: só sai se ficou vazia (rmdir recusa a cheia)
                except OSError:
                    pass
    return total


class PayloadLimpeza(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TarefaLimparCache:
    def __init__(self, apagador=None, pastas=PASTAS_CACHE, idade_dias: float = 2):
        self.apagador, self.pastas, self.idade_dias = apagador, tuple(pastas), idade_dias

    def executar(self, req: TaskRequest, ctx) -> dict[str, Any]:
        PayloadLimpeza.model_validate(req.payload or {})
        # refazer depois de uma queda é seguro: o que já saiu não conta de novo
        r = ctx.diario.passo("limpar", lambda: limpar(self.pastas, self.idade_dias), verificar=lambda: None)
        msg = (f"🧹 Limpei o cache do Windows: liberei {_mb(r['bytes'])} ({r['apagados']} arquivos temporários).")
        if r["em_uso"]:
            msg += f"\n{r['em_uso']} estavam em uso ou protegidos pelo Windows e ficaram."
        msg += "\nPastas: " + ", ".join(r["pastas"])
        if self.apagador is not None:
            self.apagador.mostrar_na_tela(msg.removeprefix("🧹 "), titulo="Secretário v3: limpeza do cache")
        return {"message": msg, **r}

    def verificar(self, req, resultado, ctx) -> Evidence:
        ok = isinstance(resultado.get("bytes"), int) and bool(resultado.get("pastas"))
        return Evidence(verified=ok, verification_method="contagem_do_python",
                        details={k: resultado.get(k) for k in ("bytes", "apagados", "em_uso")})


__all__ = ["TarefaLimparCache", "limpar", "PASTAS_CACHE"]
