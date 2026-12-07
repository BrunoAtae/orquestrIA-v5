"""Etiquetas das tarefas (P-55 etapa 3, pedido da Renata, 30/11/2026): "#casa", "#brisa", "#saude".

- Escritas junto com a tarefa: "lavar o quintal #casa" -> texto "lavar o quintal", etiquetas ["casa"].
- Guardadas sem # e sem acento ("#Saúde" vira "saude"); mostradas com # na frente.
- Ninguém cria etiqueta sozinho: só existe a que ela escreveu (pedido dela: "não crie categorias automaticamente").
"""
from __future__ import annotations

import re

from app.lista.lista_dia import normalizar

_RE = re.compile(r"(?<!\S)#([^\W\d_][^\s#,;.!?]*)")  # "#casa" sim; "R$#10" e "#10" não


def limpar_nome(nome: str) -> str:
    return normalizar(nome.lstrip("#")).replace(" ", "-")[:30]


def extrair(texto: str) -> tuple[str, list[str]]:
    """('lavar o quintal #casa #fds') -> ('lavar o quintal', ['casa', 'fds'])."""
    tags: list[str] = []
    for m in _RE.finditer(texto):
        t = limpar_nome(m.group(1))
        if t and t not in tags:
            tags.append(t)
    limpo = " ".join(_RE.sub(" ", texto).split()).strip(" ,;:-")
    return (limpo or texto.strip()), tags


def da_lista(texto: str) -> list[str]:
    """'casa brisa' ou '#casa, #brisa' -> ['casa', 'brisa']."""
    saida = []
    for p in re.split(r"[\s,;]+", texto):
        t = limpar_nome(p)
        if t and t not in saida:
            saida.append(t)
    return saida


def mostrar(tags: list[str]) -> str:
    return "  " + " ".join(f"#{t}" for t in tags) if tags else ""


__all__ = ["extrair", "da_lista", "mostrar", "limpar_nome"]
