"""Acesso ao banco da memória (F8). Interface mínima `ClienteBanco`, para trocar pelo `ClientePostgrest` da F1 na
junção sem mexer no resto da memória.

- `ClientePostgrestSimples`: PostgREST do Supabase pela chave de serviço (só no servidor), biblioteca padrão.
  A chave de serviço ignora o RLS: por isso TODA chamada desta pasta passa o `dono` explicitamente.
- `BancoMemoria`: falso em memória, com a MESMA regra da função SQL `buscar_memoria` (filtra por dono, espaço e
  modelo; ranking híbrido por vetor + palavras). Para os testes desta e das outras frentes.
Filtros: {"coluna": valor} = igual; {"coluna": ("neq", valor)} = diferente; {"coluna": ("in", [..])}; ("gt", v).
"""
from __future__ import annotations

import json
import math
import re
import threading
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional, Protocol

Transporte = Callable[[str, str, dict[str, str], Optional[bytes]], tuple[int, bytes]]


class BancoErro(Exception):
    pass


class ClienteBanco(Protocol):
    def selecionar(self, tabela: str, filtros: dict, colunas: str = "*", ordem: str = "",
                   limite: int = 1000) -> list[dict]: ...

    def inserir(self, tabela: str, linhas: list[dict], upsert: str = "") -> None: ...

    def apagar(self, tabela: str, filtros: dict) -> int: ...

    def rpc(self, funcao: str, args: dict) -> Any: ...


def _filtro_pg(col: str, v: Any) -> str:
    if isinstance(v, tuple):
        op, val = v
        if op == "in":
            return f"{col}=in.({','.join(json.dumps(x) if isinstance(x, str) else str(x) for x in val)})"
        return f"{col}={op}.{val}"
    return f"{col}=eq.{v}"


def _http(metodo, url, cab, corpo):
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class ClientePostgrestSimples:
    def __init__(self, url: str, chave_servico: str, transporte: Optional[Transporte] = None):
        if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
            raise ValueError("SUPABASE_URL precisa ser https")
        self.url = url.rstrip("/") + "/rest/v1"
        self._chave = chave_servico
        self._http = transporte or _http

    def _pedir(self, metodo: str, caminho: str, corpo: Any = None, prefer: str = "") -> Any:
        cab = {"apikey": self._chave, "Authorization": f"Bearer {self._chave}", "Content-Type": "application/json"}
        if prefer:
            cab["Prefer"] = prefer
        try:
            status, bruto = self._http(metodo, f"{self.url}/{caminho}", cab,
                                       None if corpo is None else json.dumps(corpo).encode("utf-8"))
        except Exception:  # noqa: BLE001 - rede: nunca vaza cabeçalho
            raise BancoErro("Banco indisponível.") from None
        if status >= 300:
            raise BancoErro(f"O banco recusou o pedido (HTTP {status}).")
        return json.loads(bruto) if bruto.strip() else None

    def selecionar(self, tabela, filtros, colunas="*", ordem="", limite=1000):
        q = "&".join([f"select={colunas}", *(_filtro_pg(c, v) for c, v in filtros.items()),
                      *([f"order={ordem}"] if ordem else []), f"limit={int(limite)}"])
        return self._pedir("GET", f"{tabela}?{q}") or []

    def inserir(self, tabela, linhas, upsert=""):
        if linhas:
            cam = f"{tabela}?on_conflict={upsert}" if upsert else tabela
            self._pedir("POST", cam, linhas,
                        "resolution=merge-duplicates,return=minimal" if upsert else "return=minimal")

    def apagar(self, tabela, filtros):
        if not filtros:
            raise BancoErro("apagar sem filtro não é permitido")
        r = self._pedir("DELETE", f"{tabela}?" + "&".join(_filtro_pg(c, v) for c, v in filtros.items()),
                        prefer="return=representation")
        return len(r or [])

    def rpc(self, funcao, args):
        return self._pedir("POST", f"rpc/{funcao}", args)


def _casa(linha: dict, filtros: dict) -> bool:
    for c, v in filtros.items():
        x = linha.get(c)
        if isinstance(v, tuple):
            op, val = v
            if (op == "neq" and x == val) or (op == "in" and x not in val) or (op == "gt" and not x > val):
                return False
        elif x != v:
            return False
    return True


def _palavras(t: str) -> set[str]:
    t = "".join(c for c in unicodedata.normalize("NFKD", (t or "").lower()) if not unicodedata.combining(c))
    return set(re.findall(r"[0-9a-z]{3,}", t))


def _cos(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


class BancoMemoria:
    def __init__(self):
        self.tabelas: dict[str, list[dict]] = {}
        self._id = 0
        self._trava = threading.Lock()
        self.fora_do_ar = False

    def _t(self, nome):
        if self.fora_do_ar:
            raise BancoErro("Banco indisponível.")
        return self.tabelas.setdefault(nome, [])

    def selecionar(self, tabela, filtros, colunas="*", ordem="", limite=1000):
        with self._trava:
            linhas = [dict(x) for x in self._t(tabela) if _casa(x, filtros)]
        if ordem:
            col, _, direcao = ordem.partition(".")
            linhas.sort(key=lambda x: x.get(col) or 0, reverse=direcao == "desc")
        return linhas[:limite]

    def inserir(self, tabela, linhas, upsert=""):
        with self._trava:
            t = self._t(tabela)
            for linha in linhas:
                if upsert:
                    chaves = upsert.split(",")
                    t[:] = [x for x in t if any(x.get(k) != linha.get(k) for k in chaves)]
                self._id += 1
                t.append({"id": self._id, **linha})

    def apagar(self, tabela, filtros):
        if not filtros:
            raise BancoErro("apagar sem filtro não é permitido")
        with self._trava:
            t = self._t(tabela)
            antes = len(t)
            t[:] = [x for x in t if not _casa(x, filtros)]
            return antes - len(t)

    def rpc(self, funcao, args):
        if funcao != "buscar_memoria":
            raise BancoErro(f"função desconhecida: {funcao}")
        k = min(int(args["p_k"]), 20)
        with self._trava:
            linhas = [x for x in self._t("memoria_trechos") if x["dono"] == args["p_dono"]
                      and x["espaco"] == args["p_espaco"] and x["modelo"] == args["p_modelo"]]
        por_vetor = sorted(linhas, key=lambda x: -_cos(x["vetor"], args["p_vetor"]))
        perg = _palavras(args["p_texto"])
        por_texto = sorted([x for x in linhas if perg & _palavras(x["titulo"] + " " + x["texto"])],
                           key=lambda x: -len(perg & _palavras(x["titulo"] + " " + x["texto"])))
        pontos: dict[int, float] = {}
        for lista in (por_vetor, por_texto):  # RRF com k=60, igual à função SQL
            for pos, x in enumerate(lista):
                pontos[x["id"]] = pontos.get(x["id"], 0.0) + 1.0 / (60 + pos + 1)
        por_id = {x["id"]: x for x in linhas}
        ordem = sorted(pontos, key=lambda i: -pontos[i])[:k]
        return [{"origem": por_id[i]["origem"], "origem_id": por_id[i]["origem_id"], "titulo": por_id[i]["titulo"],
                 "texto": por_id[i]["texto"], "pontos": pontos[i]} for i in ordem]


__all__ = ["ClienteBanco", "ClientePostgrestSimples", "BancoMemoria", "BancoErro"]
