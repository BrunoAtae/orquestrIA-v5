"""Fatiador (F8, Tarefa 3): corta um texto em trechos por título (#, ##, ###) e por parágrafo, até 1.500 caracteres.

Nunca vira trecho: nota com `privado: true` no frontmatter e pedaço com palavra de segredo (a mesma regra de
`app/workers/tarefas_jarvis.py`: senha, token, cartão, código de verificação…).
Também lista os arquivos do Vault que podem ser importados (Tarefa 7).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from app.workers.tarefas_jarvis import _RE_SEGREDO

PASTAS_PROIBIDAS = frozenset({"07_SISTEMA_DADOS", "09_ARQUIVO"})
_RE_CONFLITO = re.compile(r" \(\d+\)\.md$", re.I)  # cópias de conflito do Google Drive ("nota (1).md")
_RE_TITULO = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
TAMANHO_TRECHO = 1500
TAMANHO_MAX_ARQUIVO = 1_000_000


@dataclass(frozen=True)
class TrechoNovo:
    origem: str
    origem_id: str
    titulo: str
    texto: str

    @property
    def hash(self) -> str:
        return hashlib.sha256(f"{self.titulo}\n{self.texto}".encode("utf-8")).hexdigest()


def tem_segredo(texto: str) -> bool:
    return bool(_RE_SEGREDO.search(texto or ""))


def _frontmatter(texto: str) -> tuple[dict[str, str], str]:
    if not texto.startswith("---"):
        return {}, texto
    fim = texto.find("\n---", 3)
    if fim < 0:
        return {}, texto
    campos = {}
    for linha in texto[3:fim].splitlines():
        if ":" in linha:
            k, _, v = linha.partition(":")
            campos[k.strip().lower()] = v.strip().strip("\"'").lower()
    resto = texto[fim + 4:]
    return campos, resto.split("\n", 1)[1] if "\n" in resto else ""


def privado(texto: str) -> bool:
    return _frontmatter(texto)[0].get("privado") in ("true", "sim", "yes", "1")


def _dividir(bloco: str) -> list[str]:
    if len(bloco) <= TAMANHO_TRECHO:
        return [bloco]
    partes, atual = [], ""
    for par in re.split(r"\n\s*\n", bloco):
        par = par.strip()
        while len(par) > TAMANHO_TRECHO:  # parágrafo gigante: corta seco
            if atual:
                partes.append(atual)
                atual = ""
            partes.append(par[:TAMANHO_TRECHO])
            par = par[TAMANHO_TRECHO:]
        if not par:
            continue
        if atual and len(atual) + len(par) + 2 > TAMANHO_TRECHO:
            partes.append(atual)
            atual = par
        else:
            atual = f"{atual}\n\n{par}" if atual else par
    if atual:
        partes.append(atual)
    return partes


def fatiar(texto: str, titulo: str, origem: str, origem_id: str) -> list[TrechoNovo]:
    if privado(texto):
        return []
    _, corpo = _frontmatter(texto)
    base = (titulo or "").strip()[:200] or "nota"
    secoes: list[tuple[str, list[str]]] = []
    pilha: list[str] = []
    atual: list[str] = []
    tit = base
    for linha in corpo.splitlines():
        m = _RE_TITULO.match(linha)
        if m:
            secoes.append((tit, atual))
            pilha = pilha[:len(m.group(1)) - 1] + [m.group(2).strip()]
            tit = " > ".join([base] + [x for x in pilha if x != base])
            atual = []
        else:
            atual.append(linha)
    secoes.append((tit, atual))
    saida = []
    for t, linhas in secoes:
        bloco = "\n".join(linhas).strip()
        if not bloco or tem_segredo(t):
            continue
        for parte in _dividir(bloco):
            if not tem_segredo(parte):
                saida.append(TrechoNovo(origem, origem_id, t[:300], parte[:2000]))
    return saida


def arquivos_do_vault(vault: Path) -> tuple[list[Path], dict[str, int]]:
    """Os .md que podem ser importados, e quantos foram pulados por motivo."""
    ok, pulados = [], {"pasta_proibida": 0, "pasta_oculta": 0, "copia_de_conflito": 0, "grande_demais": 0}
    for p in sorted(Path(vault).rglob("*.md")):
        rel = p.relative_to(vault)
        if rel.parts[0] in PASTAS_PROIBIDAS:
            pulados["pasta_proibida"] += 1
        elif any(x.startswith(".") for x in rel.parts):
            pulados["pasta_oculta"] += 1
        elif _RE_CONFLITO.search(p.name):
            pulados["copia_de_conflito"] += 1
        elif p.is_file() and p.stat().st_size > TAMANHO_MAX_ARQUIVO:
            pulados["grande_demais"] += 1
        elif p.is_file():
            ok.append(p)
    return ok, pulados


__all__ = ["TrechoNovo", "fatiar", "privado", "tem_segredo", "arquivos_do_vault", "PASTAS_PROIBIDAS"]
