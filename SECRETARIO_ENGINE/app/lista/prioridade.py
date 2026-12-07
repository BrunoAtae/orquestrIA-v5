"""Prioridade das tarefas (P-55 etapa 2, pedido da Renata, 30/11/2026): 🔴 alta, 🟡 média, 🟢 baixa.

- `extrair(texto)`: marca escrita junto com a tarefa ("urgente pagar boleto", "lavar carro sem pressa",
  "🔴 ligar pro médico") vira prioridade e sai do texto.
- `entender(palavra)`: "alta", "urgente", "🔴", "1" -> "alta"; "normal", "média" -> "media"; "baixa",
  "sem pressa" -> "baixa"; "nenhuma", "tirar" -> "" (sem prioridade). Desconhecida -> None.
"""
from __future__ import annotations

import re
from typing import Optional

from app.lista.lista_dia import normalizar

EMOJI = {"alta": "🔴", "media": "🟡", "baixa": "🟢"}
NOME = {"alta": "alta", "media": "média", "baixa": "baixa"}
ORDEM = {"alta": 0, "media": 1, "": 2, "baixa": 3}  # sem prioridade fica entre a média e a baixa

_PALAVRAS = {
    "alta": {"alta", "urgente", "urgencia", "prioridade", "prioritario", "prioritaria", "importante", "1", "🔴"},
    "media": {"media", "normal", "mediana", "2", "🟡"},
    "baixa": {"baixa", "sem pressa", "quando der", "tranquila", "tranquilo", "pode esperar", "3", "🟢"},
    "": {"nenhuma", "sem prioridade", "tirar", "tira", "limpar", "nada"},
}

_INICIO = [
    ("alta", re.compile(r"^\s*(?:🔴|!!+|urgente\s*[:!\-]?|prioridade\s*[:!\-])\s*", re.I)),
    ("media", re.compile(r"^\s*🟡\s*")),
    ("baixa", re.compile(r"^\s*(?:🟢|sem pressa\s*[:\-])\s*", re.I)),
]
_FIM = [
    ("alta", re.compile(r"\s*(?:🔴|!!+|[\(\[]?\s*urgente\s*[\)\]]?|[\(\[]\s*prioridade\s*[\)\]])\s*$", re.I)),
    ("media", re.compile(r"\s*🟡\s*$")),
    ("baixa", re.compile(r"\s*(?:🟢|[\(\[]?\s*(?:sem pressa|quando der)\s*[\)\]]?)\s*$", re.I)),
]


def extrair(texto: str) -> tuple[str, str]:
    """('urgente pagar boleto') -> ('pagar boleto', 'alta'). Sem marca: (texto, '')."""
    t = texto.strip()
    for prio, regra in _INICIO + _FIM:
        novo = regra.sub("", t, count=1)
        if novo != t and novo.strip():
            return novo.strip(" ,;:-"), prio
    return t, ""


def entender(palavra: str) -> Optional[str]:
    p = palavra.strip()
    chave = p if p in {"🔴", "🟡", "🟢"} else normalizar(p)
    for prio, palavras in _PALAVRAS.items():
        if chave in palavras:
            return prio
    return None


__all__ = ["EMOJI", "NOME", "ORDEM", "extrair", "entender"]
