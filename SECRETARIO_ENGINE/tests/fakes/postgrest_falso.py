"""Supabase falso em memória, para os testes: entende o que o `ClientePostgrest` manda.

Entende: `eq`, `neq`, `lt`, `lte`, `gt`, `gte`, `in`, `is`; `order`; `limit`; `on_conflict`;
`Prefer: return=representation` e `resolution=ignore-duplicates|merge-duplicates`; conflito de chave (409);
coluna de identidade (`id` automático); e as RPCs registradas em `RPCS` (as da F1 já vêm).
`.fora_do_ar = True` simula queda (status 503). Cada chamada é atômica (trava).

As tabelas e suas chaves ficam em `ESQUEMA` (as frentes acrescentam as suas).
"""
from __future__ import annotations

import csv
import io
import json
import threading
import urllib.parse
from datetime import date, datetime, timezone
from typing import Any, Callable

# tabela -> {"pk": (colunas), "unicos": [(colunas), ...], "identidade": "id" ou None, "agora": [colunas de data]}
ESQUEMA: dict[str, dict[str, Any]] = {
    "espacos": {"pk": ("id",), "agora": ["criado_em"]},
    "membros": {"pk": ("espaco", "usuario"), "agora": ["criado_em"]},
    "pedidos": {"pk": ("request_id",), "padroes": {"arquivado": False}},
    "contador_pedidos": {"pk": ("dia",)},
    "idempotencia": {"pk": ("dono", "chave_hash")},
    "efeitos": {"pk": ("request_id", "passo"), "agora": ["em"]},
    "aprovacoes": {"pk": ("request_id", "rodada", "tipo"), "agora": ["criado_em"]},
    "registro_operacao": {"pk": ("id",), "identidade": "id", "agora": ["em"]},
    "registro_auditoria": {"pk": ("id",), "identidade": "id", "agora": ["em"]},
    "registro_custo": {"pk": ("id",), "identidade": "id", "agora": ["em"]},
    "dispositivos": {"pk": ("dono", "token"), "agora": ["criado_em", "atualizado_em"]},
    "pcs": {"pk": ("pc_id",), "agora": ["criado_em"], "padroes": {"permitido": False, "visto_em": None}},
    "trabalhos_pc": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"],
                     "padroes": {"estado": "aguardando", "resumo": None, "entregue_em": None, "feito_em": None,
                                 "avisado_em": None}},
    "config_admin": {"pk": ("chave",)},
    # F5: Secretário
    "lembretes": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"], "unicos": [("request_id", "ordem")],
                  "padroes": {"ordem": 0, "tipo": "lembrete", "repeticao": None, "ativo": True}},
    "contas": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"], "unicos": [("request_id", "ordem")],
               "padroes": {"ordem": 0, "linha_digitavel": None, "paga": False}},
    "aniversarios": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"], "unicos": [("request_id", "ordem")],
                     "padroes": {"ordem": 0, "ano": None}},
    "compras": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"], "unicos": [("request_id", "ordem")],
                "padroes": {"ordem": 0, "secao": "outros", "situacao": "lista"}},
    "notas": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"], "unicos": [("request_id", "ordem")],
              "padroes": {"ordem": 0}},
    "preferencias_avisos": {"pk": ("dono",), "agora": ["atualizado_em"]},
    "avisos_enviados": {"pk": ("id",), "identidade": "id", "agora": ["enviado_em"],
                        "unicos": [("item_tipo", "item_id", "marco", "alvo")], "padroes": {"situacao": "enviado"}},
    # F7: integrações
    "credenciais_integracao": {"pk": ("dono", "provedor", "chave"), "agora": ["atualizado_em"]},
    "conexoes": {"pk": ("dono", "provedor"), "agora": ["conectado_em"], "padroes": {"escopos": [], "situacao": "ok"}},
    "oauth_states": {"pk": ("nonce",), "padroes": {"usado": False}},
    # aprendizado da noite (018)
    "perfil_aprendido": {"pk": ("dono",), "agora": ["atualizado_em"]},
    "aprendizado_propostas": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"],
                              "unicos": [("dono", "tipo", "chave")],
                              "padroes": {"situacao": "pendente", "decidido_em": None}},
    "presets": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"], "unicos": [("dono", "gatilho")],
                "padroes": {"proposta_id": None}},
    "aprendizado_feito": {"pk": ("dono",), "agora": ["em"]},
    "licoes_maestro": {"pk": ("id",), "identidade": "id", "agora": ["criado_em"], "unicos": [("hash",)],
                       "padroes": {"situacao": "pendente", "decidido_em": None, "origem_pedido": None}},
}

PRIORIDADE = {"high": 0, "normal": 1, "low": 2}


def _texto(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _data(t: str):
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if d.tzinfo is None:
        return None if len(t) > 10 else date.fromisoformat(t)
    return d


def _comparar(v: Any, t: str) -> int:
    """-1/0/1 entre o valor da linha e o texto do filtro."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        a, b = float(v), float(t)
    else:
        da, db = _data(_texto(v)), _data(t)
        if da is not None and db is not None and type(da) is type(db):
            a, b = da, db
        else:
            a, b = _texto(v), t
    return (a > b) - (a < b)


def _lista_in(t: str) -> list[str]:
    miolo = t[t.index("(") + 1: t.rindex(")")]
    return next(csv.reader(io.StringIO(miolo), quotechar='"', escapechar="\\")) if miolo else []


def _casa(linha: dict, coluna: str, filtro: str) -> bool:
    op, _, t = filtro.partition(".")
    v = linha.get(coluna)
    if op == "is":
        return _texto(v) == t
    if op == "in":
        return _texto(v) in _lista_in(filtro)
    if v is None:
        return False
    c = _comparar(v, t)
    return {"eq": c == 0, "neq": c != 0, "lt": c < 0, "lte": c <= 0, "gt": c > 0, "gte": c >= 0}[op]


def _rpc_novo_request_id(f: "PostgrestFalso", args: dict) -> str:
    dia = str(args["dia"])[:10]
    linhas = [x for x in f.tabelas.setdefault("contador_pedidos", []) if x["dia"] == dia]
    if linhas:
        linhas[0]["ultimo"] += 1
        n = linhas[0]["ultimo"]
    else:
        n = 1
        f.tabelas["contador_pedidos"].append({"dia": dia, "ultimo": 1})
    return f"REQ-{dia.replace('-', '')}-{n:04d}"


def _rpc_pegar_proximo_pedido(f: "PostgrestFalso", _args: dict):
    fila = [p for p in f.tabelas.get("pedidos", []) if p.get("status") == "queued" and not p.get("arquivado")]
    fila.sort(key=lambda p: (PRIORIDADE.get(p.get("priority"), 1), _data(p["created_at"]) or p["created_at"],
                             p["request_id"]))
    return fila[0]["dados"] if fila else None


def _rpc_pegar_trabalho_pc(f: "PostgrestFalso", args: dict):
    """Igual ao SQL: marca o PC como visto e entrega (marca 'entregue') o trabalho aguardando mais antigo."""
    pc, dono = str(args["p_pc"]), str(args["p_dono"])
    agora = f.agora().isoformat()
    for linha in f.tabelas.get("pcs", []):
        if str(linha["pc_id"]) == pc and str(linha["dono"]) == dono:
            linha["visto_em"] = agora
    fila = sorted((t for t in f.tabelas.get("trabalhos_pc", []) if str(t["pc_id"]) == pc
                   and str(t["dono"]) == dono and t.get("estado") == "aguardando"), key=lambda t: t["id"])
    if not fila:
        return None
    t = fila[0]
    t["estado"], t["entregue_em"] = "entregue", agora
    return {"id": t["id"], "request_id": t.get("request_id"), "tipo": t["tipo"], "payload": t.get("payload") or {}}


def _rpc_somar_custo(f: "PostgrestFalso", args: dict):
    """Igual ao 017_custo_por_papel.sql: soma e conta desde p_desde, por dono (nulo = todos) e papéis (nulo = todos)."""
    desde = _data(str(args["p_desde"]))
    dono, papeis = args.get("p_dono"), args.get("p_papeis")
    linhas = [x for x in f.tabelas.get("registro_custo", [])
              if (dono is None or str(x["dono"]) == str(dono)) and (papeis is None or x.get("papel") in papeis)
              and (x.get("em") is None or _data(str(x["em"])) >= desde)]
    return [{"custo_micro_usd": sum(int(x["custo_micro_usd"]) for x in linhas), "chamadas": len(linhas)}]


def _rpc_buscar_licoes(falso: "PostgrestFalso", a: dict) -> list[dict]:
    """Como a função do 019: só as aprovadas do mesmo modelo, ordenadas por vetor (cosseno) e palavras em comum."""
    import math
    import re
    import unicodedata

    def palavras(t):
        t = "".join(c for c in unicodedata.normalize("NFKD", (t or "").lower()) if not unicodedata.combining(c))
        return set(re.findall(r"[0-9a-z]{3,}", t))

    def cos(x, y):
        nx, ny = math.sqrt(sum(v * v for v in x)), math.sqrt(sum(v * v for v in y))
        return sum(p * q for p, q in zip(x, y)) / (nx * ny) if nx and ny else 0.0
    base = [x for x in falso.tabela("licoes_maestro") if x.get("situacao") == "aprovada"
            and x.get("modelo") == a["p_modelo"]]
    perg = palavras(a["p_texto"])
    base.sort(key=lambda x: -(cos(x["vetor"], a["p_vetor"]) + len(perg & palavras(x["titulo"] + " " + x["texto"]))))
    return [{"id": x["id"], "titulo": x["titulo"], "texto": x["texto"], "pontos": 1.0}
            for x in base[:min(int(a["p_k"]), 10)]]


RPCS: dict[str, Callable[["PostgrestFalso", dict], Any]] = {
    "buscar_licoes": _rpc_buscar_licoes,
    "somar_custo": _rpc_somar_custo,
    "novo_request_id": _rpc_novo_request_id,
    "pegar_proximo_pedido": _rpc_pegar_proximo_pedido,
    "pegar_trabalho_pc": _rpc_pegar_trabalho_pc,
}


class PostgrestFalso:
    def __init__(self, agora: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.tabelas: dict[str, list[dict]] = {}
        self.fora_do_ar = False
        self.chamadas: list[tuple[str, str]] = []
        self.agora = agora
        self.rpcs = dict(RPCS)
        self._seq: dict[str, int] = {}
        self._trava = threading.RLock()

    # ------------------------------------------------------------ ajuda para os testes
    def tabela(self, nome: str) -> list[dict]:
        return self.tabelas.setdefault(nome, [])

    # ------------------------------------------------------------ transporte
    def __call__(self, metodo: str, url: str, cab: dict, corpo: bytes | None) -> tuple[int, bytes]:
        with self._trava:
            self.chamadas.append((metodo, url))
            if self.fora_do_ar:
                return 503, b'{"message":"fora"}'
            partes = urllib.parse.urlsplit(url)
            caminho = partes.path.split("/rest/v1/", 1)[1]
            params = urllib.parse.parse_qsl(partes.query, keep_blank_values=True)
            dados = json.loads(corpo.decode("utf-8")) if corpo else None
            prefer = cab.get("Prefer", "")
            try:
                if caminho.startswith("rpc/"):
                    nome = caminho[4:]
                    if nome not in self.rpcs:
                        return 404, b'{"message":"funcao nao existe"}'
                    return 200, json.dumps(self.rpcs[nome](self, dados or {}), default=str).encode()
                if metodo == "GET":
                    return 200, self._json(self._selecionar(caminho, params))
                if metodo == "POST":
                    return 201, self._json(self._inserir(caminho, dados, params, prefer))
                if metodo == "PATCH":
                    return 200, self._json(self._atualizar(caminho, params, dados))
                if metodo == "DELETE":
                    return 200, self._json(self._apagar(caminho, params))
            except _Conflito:
                return 409, b'{"code":"23505","message":"duplicate key"}'
            return 405, b"{}"

    @staticmethod
    def _json(linhas: list[dict]) -> bytes:
        return json.dumps(linhas, default=str).encode("utf-8")

    # ------------------------------------------------------------ operações
    def _filtrar(self, tabela: str, params: list[tuple[str, str]]) -> list[dict]:
        linhas = self.tabela(tabela)
        filtros = [(k, v) for k, v in params if k not in ("order", "limit", "select", "on_conflict")]
        return [x for x in linhas if all(_casa(x, k, v) for k, v in filtros)]

    def _selecionar(self, tabela: str, params: list[tuple[str, str]]) -> list[dict]:
        linhas = self._filtrar(tabela, params)
        p = dict(params)
        for termo in reversed([t for t in p.get("order", "").split(",") if t]):
            col, _, direcao = termo.partition(".")
            presentes = [x for x in linhas if x.get(col) is not None]
            nulos = [x for x in linhas if x.get(col) is None]
            presentes.sort(key=lambda x: _ChaveOrdem(x[col]), reverse=direcao.startswith("desc"))
            linhas = presentes + nulos
        if "limit" in p:
            linhas = linhas[: int(p["limit"])]
        return [dict(x) for x in linhas]

    def _chaves(self, tabela: str, on_conflict: str) -> list[tuple[str, ...]]:
        esq = ESQUEMA.get(tabela, {})
        if on_conflict:
            return [tuple(c.strip() for c in on_conflict.split(","))]
        return [tuple(esq["pk"])] + [tuple(u) for u in esq.get("unicos", [])] if esq.get("pk") else \
            [tuple(u) for u in esq.get("unicos", [])]

    def _inserir(self, tabela: str, dados: Any, params: list[tuple[str, str]], prefer: str) -> list[dict]:
        esq = ESQUEMA.get(tabela, {})
        on_conflict = dict(params).get("on_conflict", "")
        novas = dados if isinstance(dados, list) else [dados]
        saida = []
        for linha in novas:
            linha = dict(linha)
            ident = esq.get("identidade")
            if ident and ident not in linha:
                self._seq[tabela] = self._seq.get(tabela, 0) + 1
                linha[ident] = self._seq[tabela]
            for col in esq.get("agora", []):
                linha.setdefault(col, self.agora().isoformat())
            for col, valor in esq.get("padroes", {}).items():
                linha.setdefault(col, valor() if callable(valor) else valor)
            existente = self._existente(tabela, linha, on_conflict)
            if existente is not None:
                if "ignore-duplicates" in prefer:
                    continue
                if "merge-duplicates" in prefer:
                    existente.update(linha)
                    saida.append(dict(existente))
                    continue
                raise _Conflito()
            self.tabela(tabela).append(linha)
            saida.append(dict(linha))
        return saida

    def _existente(self, tabela: str, linha: dict, on_conflict: str):
        for chave in self._chaves(tabela, on_conflict):
            if not all(c in linha for c in chave):
                continue
            for x in self.tabela(tabela):
                if all(_texto(x.get(c)) == _texto(linha.get(c)) for c in chave):
                    return x
        return None

    def _atualizar(self, tabela: str, params: list[tuple[str, str]], campos: dict) -> list[dict]:
        mudadas = self._filtrar(tabela, params)
        for x in mudadas:
            x.update(campos)
        return [dict(x) for x in mudadas]

    def _apagar(self, tabela: str, params: list[tuple[str, str]]) -> list[dict]:
        alvo = self._filtrar(tabela, params)
        ids = {id(x) for x in alvo}
        self.tabelas[tabela] = [x for x in self.tabela(tabela) if id(x) not in ids]
        return [dict(x) for x in alvo]


class _Conflito(Exception):
    pass


class _ChaveOrdem:
    """Ordena número como número, data como data e o resto como texto."""

    def __init__(self, v: Any):
        self.v = v

    def __lt__(self, outro: "_ChaveOrdem") -> bool:
        return _comparar(self.v, _texto(outro.v)) < 0
