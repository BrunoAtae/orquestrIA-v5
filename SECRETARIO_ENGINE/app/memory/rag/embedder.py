"""Embedder: texto → vetor (F8, Tarefa 1). Roda no PRÓPRIO servidor, de graça (nenhum texto sai para serviço pago).

Candidatos (escolha por medição em `medir_modelos.py`, ver planning/frentes/F8_ESCOLHA_DO_MODELO.md):
- sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (384 dimensões, Apache-2.0): padrão proposto.
- intfloat/multilingual-e5-small (384, MIT): pede prefixos "query: " e "passage: ", se o fastembed instalado tiver.
O `EmbedderFalso` (por hash de palavras, determinístico) serve para os testes desta e das outras frentes.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from pathlib import Path
from typing import Optional, Protocol, Sequence

MODELO_PADRAO = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
PREFIXOS = {"intfloat/multilingual-e5-small": ("query: ", "passage: "),
            "intfloat/multilingual-e5-large": ("query: ", "passage: ")}
_RE_PALAVRA = re.compile(r"[0-9a-z]{2,}")


class Embedder(Protocol):
    nome: str
    dimensao: int

    def vetores_de_trechos(self, textos: Sequence[str]) -> list[list[float]]: ...

    def vetor_da_pergunta(self, texto: str) -> list[float]: ...


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t.lower()) if not unicodedata.combining(c))


class EmbedderFalso:
    """Saco de palavras com hash: textos com palavras em comum ficam parecidos. Só para testes."""

    def __init__(self, dimensao: int = 384, nome: str = "falso"):
        self.dimensao = dimensao
        self.nome = nome

    def _vetor(self, texto: str) -> list[float]:
        v = [0.0] * self.dimensao
        for w in _RE_PALAVRA.findall(_sem_acento(texto)):
            i = int.from_bytes(hashlib.sha256(w.encode()).digest()[:4], "big") % self.dimensao
            v[i] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def vetores_de_trechos(self, textos):
        return [self._vetor(t) for t in textos]

    def vetor_da_pergunta(self, texto):
        return self._vetor(texto)


class EmbedderFastEmbed:
    """`fastembed` (ONNX, sem placa de vídeo e sem torch). Carrega o modelo na primeira vez."""

    def __init__(self, nome_modelo: str = MODELO_PADRAO, pasta_cache: Optional[Path | str] = None):
        try:
            from fastembed import TextEmbedding  # noqa: PLC0415 - dependência só da nuvem
        except ImportError as e:
            raise RuntimeError("falta a biblioteca fastembed (pedido à F3: requirements-nuvem.txt)") from e
        self.nome = nome_modelo
        self._modelo = TextEmbedding(model_name=nome_modelo, cache_dir=str(pasta_cache) if pasta_cache else None)
        self._q, self._p = PREFIXOS.get(nome_modelo, ("", ""))
        self.dimensao = len(self.vetor_da_pergunta("teste"))

    def vetores_de_trechos(self, textos):
        return [list(map(float, v)) for v in self._modelo.embed([self._p + t for t in textos])]

    def vetor_da_pergunta(self, texto):
        return list(map(float, next(iter(self._modelo.embed([self._q + texto])))))


__all__ = ["Embedder", "EmbedderFalso", "EmbedderFastEmbed", "MODELO_PADRAO", "PREFIXOS"]
