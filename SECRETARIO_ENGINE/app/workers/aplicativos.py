"""Abrir aplicativo do PC (PLANTA, etapa 3, 29/11/2026): lista fixa de nome → programa, sem IA com acesso ao PC.

Como faz (sem IA, sem senha):
1. O nome vem de uma lista fechada (APLICATIVOS + `aplicativos_extras` do config). Nada da mensagem vira comando.
2. Acha o primeiro caminho que existe no disco e abre o programa (sem argumentos).
3. Só conclui quando o processo aparece rodando (prova). Não achou o programa: diz onde procurou.
"""
from __future__ import annotations

import logging
import os
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.maos import abrir_programa, processo_rodando
from app.maos.fichas import FICHAS, Ficha

log = logging.getLogger("secretario.aplicativos")

# Os aplicativos agora são fichas (app/maos/fichas.py): aqui ficam só os que abrem por programa (.exe).
Aplicativo = Ficha
APLICATIVOS: dict[str, Aplicativo] = {k: f for k, f in FICHAS.items() if f.caminhos}
APELIDOS = {"navegador": "navegador", "internet": "navegador", "o navegador": "navegador",
            "edge": "edge", "microsoft edge": "edge", "brave": "brave", "chrome": "chrome", "google chrome": "chrome",
            "excel": "excel", "planilha": "excel", "a planilha": "excel", "word": "word", "powerpoint": "powerpoint",
            "power point": "powerpoint", "ppt": "powerpoint"}


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(t.split()).strip(" .!?")


def catalogo(extras: Optional[dict] = None) -> dict[str, Aplicativo]:
    """A lista fixa mais os `aplicativos_extras` do config (apelido → caminho do .exe)."""
    todos = dict(APLICATIVOS)
    for apelido, caminho in (extras or {}).items():
        exe = Path(str(caminho))
        todos[_normal(apelido)] = Aplicativo(str(apelido), (str(exe),), exe.stem)
    return todos


def qual_app(texto: str, extras: Optional[dict] = None) -> Optional[str]:
    t = _normal(texto)
    for artigo in ("o ", "a "):
        if t.startswith(artigo) and t[len(artigo):] in catalogo(extras):
            return t[len(artigo):]
    if t in catalogo(extras):
        return t
    return APELIDOS.get(t)


rodando = processo_rodando  # nome antigo


class AppNaoAbriu(Exception):
    codigo = "app_nao_abriu"


class PayloadApp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app: str = Field(min_length=2, max_length=40)


class TarefaAbrirApp:
    def __init__(self, extras: Optional[dict] = None, abrir: Callable[[str], None] = abrir_programa,
                 esta_rodando: Callable[[str], bool] = rodando, existe: Callable[[str], bool] = os.path.isfile,
                 espera_s: float = 20, dormir: Callable[[float], None] = time.sleep):
        self.extras, self.abrir, self.esta_rodando, self.existe = extras or {}, abrir, esta_rodando, existe
        self.espera_s, self.dormir = espera_s, dormir

    def executar(self, req: TaskRequest, ctx) -> dict[str, Any]:
        p = PayloadApp.model_validate(req.payload or {})
        apps = catalogo(self.extras)
        if p.app not in apps:
            raise ValueError(f"aplicativo fora da lista: {p.app}")
        app = apps[p.app]
        exe = next((c for c in app.caminhos if self.existe(c)), None)
        if exe is None:
            raise AppNaoAbriu(f"🖥️ Não achei o {app.nome} neste PC. Procurei em: " + "; ".join(app.caminhos))
        ja = self.esta_rodando(app.processo)
        self.abrir(exe)  # refazer é seguro: abre outra janela do mesmo programa
        abriu, passou = ja, 0.0
        while not abriu and passou < self.espera_s:
            self.dormir(1.0)
            passou += 1.0
            abriu = self.esta_rodando(app.processo)
        log.info("abrir app %s: abriu=%s (já estava: %s)", p.app, abriu, ja)
        if not abriu:
            raise AppNaoAbriu(f"🖥️ Mandei abrir o {app.nome}, mas ele não apareceu em {int(self.espera_s)} s.")
        return {"message": f"🖥️ Abri o {app.nome}.", "app": p.app, "abriu": True, "exe": exe, "ja_aberto": ja}

    def verificar(self, req, resultado, ctx) -> Evidence:
        ok = bool(resultado.get("abriu"))
        return Evidence(verified=ok, verification_method="processo_rodando" if ok else "sem_prova",
                        details={k: resultado.get(k) for k in ("app", "exe", "ja_aberto")})
