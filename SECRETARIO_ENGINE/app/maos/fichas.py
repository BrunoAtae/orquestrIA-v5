"""Fichas dos aplicativos: cada app é DADO, não código (02/12/2026).

Uma ficha diz como achar o app, quais links diretos ele entende e como o motor confere que deu certo. As mãos
(`app/maos/__init__.py`) são as mesmas para todos; app novo = ficha nova aqui (e um apelido, se quiser), não um
módulo novo. A conferência é obrigatória: o motor nunca diz "pronto" sem prova (um teste recusa ficha sem ela).

Jeitos de conferir (CONFERIR):
- "processo_rodando": o processo do app aparece no `tasklist` (abrir programa);
- "titulo_janela": o título da janela principal muda para o que foi pedido (Spotify: "Artista - Música").
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping
from urllib.parse import quote

CONFERIR = frozenset({"processo_rodando", "titulo_janela"})

_PF = os.environ.get("ProgramFiles", r"C:\Program Files")
_PF86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
_LOCAL = os.environ.get("LOCALAPPDATA", "")


@dataclass(frozen=True)
class Ficha:
    nome: str                                     # como aparece para você
    caminhos: tuple[str, ...] = ()                # onde procurar o .exe, na ordem (vazio = abre por link)
    processo: str = ""                            # nome do processo (sem .exe)
    links: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))  # ação -> modelo do link
    conferir: str = "processo_rodando"            # como o motor prova que deu certo (ver CONFERIR)

    def link(self, acao: str, valor: str = "") -> str:
        """O link pronto da ação, com o valor seguro para link (espaço vira %20; nada vira comando)."""
        return self.links[acao].format(valor=quote(valor))


def _links(**kv: str) -> Mapping[str, str]:
    return MappingProxyType(dict(kv))


_OFFICE = (rf"{_PF}\Microsoft Office\root\Office16", rf"{_PF86}\Microsoft Office\root\Office16")
_EDGE = Ficha("Microsoft Edge", (rf"{_PF86}\Microsoft\Edge\Application\msedge.exe",
                                 rf"{_PF}\Microsoft\Edge\Application\msedge.exe"), "msedge")

FICHAS: dict[str, Ficha] = {
    "navegador": _EDGE,  # o navegador padrão deste PC (29/11/2026: MSEdgeHTM)
    "edge": _EDGE,
    "brave": Ficha("Brave", (rf"{_PF}\BraveSoftware\Brave-Browser\Application\brave.exe",
                             rf"{_LOCAL}\BraveSoftware\Brave-Browser\Application\brave.exe"), "brave"),
    "chrome": Ficha("Google Chrome", (rf"{_PF}\Google\Chrome\Application\chrome.exe",
                                      rf"{_PF86}\Google\Chrome\Application\chrome.exe",
                                      rf"{_LOCAL}\Google\Chrome\Application\chrome.exe"), "chrome"),
    "excel": Ficha("Excel", tuple(rf"{p}\EXCEL.EXE" for p in _OFFICE), "EXCEL"),
    "word": Ficha("Word", tuple(rf"{p}\WINWORD.EXE" for p in _OFFICE), "WINWORD"),
    "powerpoint": Ficha("PowerPoint", tuple(rf"{p}\POWERPNT.EXE" for p in _OFFICE), "POWERPNT"),
    # Spotify abre pelo link (o Windows sabe onde ele está, inclusive a versão da Microsoft Store).
    "spotify": Ficha("Spotify", (), "Spotify", _links(abrir="spotify:", buscar="spotify:search:{valor}"),
                     "titulo_janela"),
}
