"""F1: cliente genérico do PostgREST (a API REST do Supabase), para o SERVIDOR na nuvem.

Usa a chave de serviço (`SUPABASE_CHAVE_SERVICO`), que ignora o RLS: por isso quem usa este cliente SEMPRE filtra
por `dono` explicitamente (o RLS é a segunda tranca). Só biblioteca padrão, no mesmo estilo de `supabase.py`, e com
um `Transporte` que os testes trocam por um falso (`tests/fakes/postgrest_falso.py`).

Filtros: `{"dono": x}` vira `dono=eq.x`; uma tupla `(operador, valor)` vira `operador.valor`
(`("in", [a, b])` → `in.("a","b")`; também `neq`, `lt`, `lte`, `gt`, `gte`, `is`).
Erros viram `NuvemErro` com frase curta e sem a chave: rede/5xx = "Supabase fora do ar", 409 = "conflito".
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
from typing import Any, Mapping, Optional

from app.nuvem.supabase import NuvemErro, Transporte, _http

OPERADORES = frozenset({"eq", "neq", "lt", "lte", "gt", "gte", "in", "is"})


def _texto(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _filtro(valor: Any) -> str:
    if isinstance(valor, tuple):
        op, v = valor
        if op not in OPERADORES:
            raise ValueError(f"operador de filtro desconhecido: {op}")
        if op == "in":
            itens = ",".join('"' + _texto(x).replace('"', '\\"') + '"' for x in v)
            return f"in.({itens})"
        return f"{op}.{_texto(v)}"
    return f"eq.{_texto(valor)}"


class ClientePostgrest:
    def __init__(self, url: str, chave_servico: str, transporte: Optional[Transporte] = None):
        url = (url or "").strip().rstrip("/")
        if not url.startswith(("https://", "http://")):
            raise NuvemErro("SUPABASE_URL deve começar com https://")
        if not (chave_servico or "").strip():
            raise NuvemErro("falta a SUPABASE_CHAVE_SERVICO")
        self.url = url
        self.base = url + "/rest/v1"
        self._chave = chave_servico.strip()
        self._http = transporte or _http

    def __repr__(self) -> str:  # nunca mostra a chave
        return f"ClientePostgrest({self.url!r})"

    # ------------------------------------------------------------ montagem
    @staticmethod
    def _consulta(filtros: Mapping[str, Any], extras: Optional[list[tuple[str, str]]] = None) -> str:
        pares = [(k, _filtro(v)) for k, v in filtros.items()] + list(extras or [])
        if not pares:
            return ""
        return "?" + urllib.parse.urlencode(pares, safe=".,()\"*", quote_via=urllib.parse.quote)

    def _limpar(self, texto: str) -> str:
        return texto.replace(self._chave, "***") if self._chave else texto

    def _pedir(self, metodo: str, caminho: str, corpo: Any = None, prefer: str = "") -> Any:
        cab = {"apikey": self._chave, "Authorization": f"Bearer {self._chave}", "Accept": "application/json"}
        dados = None
        if corpo is not None:
            cab["Content-Type"] = "application/json"
            dados = json.dumps(corpo, ensure_ascii=False, default=str).encode("utf-8")
        if prefer:
            cab["Prefer"] = prefer
        try:
            status, resposta = self._http(metodo, self.base + caminho, cab, dados)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise NuvemErro(f"Supabase fora do ar ({type(e).__name__})") from None
        if status == 0 or status >= 500:
            raise NuvemErro(f"Supabase fora do ar (respondeu {status})")
        if status == 409:
            raise NuvemErro("conflito")
        if status >= 300:
            texto = self._limpar(resposta[:200].decode("utf-8", "replace"))
            raise NuvemErro(f"o Supabase respondeu {status}: {texto}")
        if not resposta:
            return None
        try:
            return json.loads(resposta.decode("utf-8"))
        except ValueError:
            raise NuvemErro("o Supabase devolveu uma resposta que não entendi") from None

    # ------------------------------------------------------------ operações
    def selecionar(self, tabela: str, filtros: Mapping[str, Any], ordem: str = "",
                   limite: Optional[int] = None) -> list[dict]:
        extras = []
        if ordem:
            extras.append(("order", ordem))
        if limite is not None:
            extras.append(("limit", str(int(limite))))
        return self._pedir("GET", f"/{tabela}{self._consulta(filtros, extras)}") or []

    def inserir(self, tabela: str, linhas: dict | list[dict], conflito_ignorar: bool = False,
                on_conflict: str = "", mesclar: bool = False) -> list[dict]:
        """Com `conflito_ignorar`, linha repetida (chave primária, ou as colunas de `on_conflict`) é pulada
        sem erro e não volta na resposta. Com `mesclar`, a linha repetida é atualizada (upsert)."""
        if conflito_ignorar and mesclar:
            raise ValueError("escolha ignorar OU mesclar")
        prefer = "return=representation"
        if conflito_ignorar:
            prefer = "resolution=ignore-duplicates," + prefer
        elif mesclar:
            prefer = "resolution=merge-duplicates," + prefer
        extras = [("on_conflict", on_conflict)] if on_conflict else []
        return self._pedir("POST", f"/{tabela}{self._consulta({}, extras)}", linhas, prefer=prefer) or []

    def atualizar(self, tabela: str, filtros: Mapping[str, Any], campos: dict) -> list[dict]:
        """Devolve as linhas mudadas; lista vazia = nenhuma linha casou com os filtros."""
        if not filtros:
            raise ValueError("atualizar sem filtro mudaria a tabela inteira")
        return self._pedir("PATCH", f"/{tabela}{self._consulta(filtros)}", campos, prefer="return=representation") or []

    def apagar(self, tabela: str, filtros: Mapping[str, Any]) -> int:
        if not filtros:
            raise ValueError("apagar sem filtro apagaria a tabela inteira")
        return len(self._pedir("DELETE", f"/{tabela}{self._consulta(filtros)}", prefer="return=representation") or [])

    def rpc(self, funcao: str, args: Optional[dict] = None) -> Any:
        return self._pedir("POST", f"/rpc/{funcao}", args or {})


__all__ = ["ClientePostgrest", "NuvemErro"]
