"""MODO DEMO: a rede do servidor. Só existe o PostgREST local; qualquer outro endereço é recusado.

O cliente da produção (`ClientePostgrest`) pede `<SUPABASE_URL>/rest/v1/<tabela>`. No Supabase, o `/rest/v1` é o
PostgREST; aqui o PostgREST está na raiz do container `postgrest`, então o prefixo é tirado. Auth, Storage, Google,
Firebase, Anthropic e qualquer outra máquina: recusado com erro de rede (o servidor trata como "fora do ar"), para o
demo nunca falar com a internet nem por engano.
"""
from __future__ import annotations

import urllib.parse
from typing import Callable, Optional

from app.nuvem.supabase import _http

Transporte = Callable[[str, str, dict, Optional[bytes]], tuple[int, bytes]]


class RedeDesligada(OSError):
    """O demo não sai da máquina."""


class TransporteDemo:
    def __init__(self, base_postgrest: str, interno: Transporte = _http):
        base = (base_postgrest or "").strip().rstrip("/")
        partes = urllib.parse.urlsplit(base)
        if partes.scheme not in ("http", "https") or not partes.netloc:
            raise ValueError(f"endereço do PostgREST do demo inválido: {base_postgrest!r}")
        self.base = base
        self._origem = (partes.scheme, partes.netloc)
        self._interno = interno
        self.recusados: list[str] = []   # para o diagnóstico e os testes: quem tentou sair

    def traduzir(self, url: str) -> str:
        partes = urllib.parse.urlsplit(url)
        if (partes.scheme, partes.netloc) != self._origem or not (partes.path == "/rest/v1" or
                                                                  partes.path.startswith("/rest/v1/")):
            self.recusados.append(f"{partes.scheme}://{partes.netloc}{partes.path}")
            raise RedeDesligada(f"modo demo: rede externa desligada ({partes.netloc}{partes.path})")
        caminho = partes.path[len("/rest/v1"):] or "/"
        return urllib.parse.urlunsplit((partes.scheme, partes.netloc, caminho, partes.query, ""))

    def __call__(self, metodo: str, url: str, cabecalhos: dict, corpo: Optional[bytes]) -> tuple[int, bytes]:
        return self._interno(metodo, self.traduzir(url), cabecalhos, corpo)


__all__ = ["TransporteDemo", "RedeDesligada"]
