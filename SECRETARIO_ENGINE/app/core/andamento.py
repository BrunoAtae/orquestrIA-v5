"""Andamento do trabalho longo (PLANTA, etapa 4, 29/11/2026): "comecei", "tarefa 2 de 5", "revisando", "terminei".

- Cada passo fica em `07_SISTEMA_DADOS/andamento/<pedido>.json` (só o Python escreve), para o painel mostrar
  na área "Agora" o que está rodando, onde e para quê.
- Se o Telegram está ligado (`avisar`), o passo também chega como mensagem curta. Falha ao avisar nunca
  derruba o trabalho: o passo continua gravado.
Recuperação: se o motor cair no meio, o passo pode ser registrado de novo ao retomar (aviso repetido, nunca
ação repetida).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Optional

from app.utils.arquivos import gravar_atomico, ler_json, para_json

log = logging.getLogger("secretario.andamento")

MAX_PASSOS = 60


class Andamento:
    def __init__(self, pasta_estado: Path, relogio: Callable[[], Any]):
        self.pasta = Path(pasta_estado) / "andamento"
        self.relogio = relogio
        self.avisar: Optional[Callable[[str], None]] = None  # ligado quando o Telegram liga

    def _arq(self, rid: str) -> Path:
        if not rid or any(c in rid for c in "/\\.:"):
            raise ValueError(f"pedido inválido: {rid!r}")
        return self.pasta / f"{rid}.json"

    def ler(self, rid: str) -> dict:
        arq = self._arq(rid)
        try:
            return ler_json(arq) if arq.exists() else {"pedido": rid, "passos": []}
        except (OSError, ValueError):
            return {"pedido": rid, "passos": []}

    def registrar(self, rid: str, texto: str, *, titulo: str = "", fim: bool = False, avisar: bool = True) -> None:
        d = self.ler(rid)
        if titulo:
            d["titulo"] = titulo[:160]
        d["passos"] = (d.get("passos") or [])[-(MAX_PASSOS - 1):] + [
            {"em": self.relogio().isoformat(timespec="seconds"), "texto": texto[:300]}]
        d["terminou"] = bool(fim)
        try:
            self.pasta.mkdir(parents=True, exist_ok=True)
            gravar_atomico(self._arq(rid), para_json(d))
        except OSError as e:
            log.warning("andamento %s não gravou: %s", rid, e)
        if avisar and self.avisar is not None:
            try:
                self.avisar(texto)
            except Exception as e:  # noqa: BLE001 - aviso nunca derruba o trabalho
                log.warning("andamento %s não avisou: %s", rid, type(e).__name__)

    def recentes(self, limite: int = 10) -> list[dict]:
        """Os mais novos primeiro: pedido, título, último passo, quando e se terminou."""
        if not self.pasta.exists():
            return []
        arqs = sorted(self.pasta.glob("REQ-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limite]
        saida = []
        for a in arqs:
            d = self.ler(a.stem)
            ultimo = (d.get("passos") or [{}])[-1]
            saida.append({"pedido": a.stem, "titulo": d.get("titulo", ""), "texto": ultimo.get("texto", ""),
                          "em": ultimo.get("em", ""), "terminou": bool(d.get("terminou")),
                          "passos": len(d.get("passos") or [])})
        return saida
