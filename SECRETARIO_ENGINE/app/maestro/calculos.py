"""Cálculos por receita (F6, Tarefa 6). Regra 4: números só por script.

A IA vê só o cabeçalho e uma amostra do CSV e devolve uma RECEITA: uma lista de operações de uma lista FECHADA.
O Python executa a receita com pandas sobre o arquivo inteiro. Código escrito pela IA nunca é executado
(sem eval, sem exec, sem rodar .py gerado). Operação fora da lista → recusa.
"""
from __future__ import annotations

import io
import re
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd

LIMITE_LINHAS_SAIDA = 500
AMOSTRA = 20
OPERACOES = ("filtrar", "agrupar", "resumir", "ordenar", "limitar", "percentual")
AGREGACOES = {"soma": "sum", "media": "mean", "contar": "count", "minimo": "min", "maximo": "max"}
COMPARACOES = ("==", "!=", ">", ">=", "<", "<=", "contem")

SCHEMA_RECEITA = {"type": "object", "required": ["passos"], "properties": {"passos": {"type": "array", "items": {
    "type": "object", "required": ["op"], "properties": {
        "op": {"type": "string", "enum": list(OPERACOES)},
        "coluna": {"type": "string"}, "colunas": {"type": "array", "items": {"type": "string"}},
        "comparacao": {"type": "string", "enum": list(COMPARACOES)},
        "agregacoes": {"type": "array", "items": {"type": "object", "required": ["op", "coluna"], "properties": {
            "op": {"type": "string", "enum": list(AGREGACOES)}, "coluna": {"type": "string"}}}},
        "desc": {"type": "boolean"}, "n": {"type": "integer"}}}}}}


class CalculoErro(Exception):
    pass


def ler_csv(dados: bytes) -> pd.DataFrame:
    try:
        return pd.read_csv(io.BytesIO(dados), sep=None, engine="python")
    except Exception as e:  # noqa: BLE001 - arquivo torto vira frase
        raise CalculoErro(f"não consegui ler o arquivo de dados como CSV ({type(e).__name__})") from None


def amostra(df: pd.DataFrame) -> str:
    return df.head(AMOSTRA).to_csv(index=False)


def _coluna(df: pd.DataFrame, nome: Any) -> str:
    if not isinstance(nome, str) or nome not in df.columns:
        raise CalculoErro(f"a coluna {nome!r} não existe nos dados")
    return nome


def _agregar(df: pd.DataFrame, agregacoes: Any, grupos: list[str] | None) -> pd.DataFrame:
    if not isinstance(agregacoes, list) or not agregacoes:
        raise CalculoErro("faltou dizer o que calcular (agregacoes)")
    partes = {}
    for a in agregacoes:
        op = a.get("op") if isinstance(a, dict) else None
        if op not in AGREGACOES:
            raise CalculoErro("não sei fazer esse cálculo ainda")
        col = _coluna(df, a.get("coluna"))
        nome = f"{op}_{col}"
        serie = df.groupby(grupos, dropna=False)[col] if grupos else df[col]
        partes[nome] = getattr(serie, AGREGACOES[op])()
    if grupos:
        return pd.DataFrame(partes).reset_index()
    return pd.DataFrame({k: [v] for k, v in partes.items()})


def executar_receita(df: pd.DataFrame, receita: dict) -> pd.DataFrame:
    passos = receita.get("passos") if isinstance(receita, dict) else None
    if not isinstance(passos, list) or not passos or len(passos) > 20:
        raise CalculoErro("a receita precisa de 1 a 20 passos")
    for p in passos:
        op = p.get("op") if isinstance(p, dict) else None
        if op not in OPERACOES:
            raise CalculoErro("não sei fazer esse cálculo ainda")
        if op == "filtrar":
            col, comp, valor = _coluna(df, p.get("coluna")), p.get("comparacao"), p.get("valor")
            if comp not in COMPARACOES:
                raise CalculoErro("comparação desconhecida")
            if comp == "contem":
                df = df[df[col].astype(str).str.contains(str(valor), case=False, regex=False, na=False)]
            else:
                mascara = {"==": df[col] == valor, "!=": df[col] != valor, ">": df[col] > valor,
                           ">=": df[col] >= valor, "<": df[col] < valor, "<=": df[col] <= valor}[comp]
                df = df[mascara]
        elif op == "agrupar":
            grupos = [_coluna(df, c) for c in (p.get("colunas") or [])]
            if not grupos:
                raise CalculoErro("agrupar precisa de colunas")
            df = _agregar(df, p.get("agregacoes"), grupos)
        elif op == "resumir":
            df = _agregar(df, p.get("agregacoes"), None)
        elif op == "ordenar":
            df = df.sort_values(_coluna(df, p.get("coluna")), ascending=not bool(p.get("desc")))
        elif op == "limitar":
            n = p.get("n")
            if not isinstance(n, int) or isinstance(n, bool) or n < 1:
                raise CalculoErro("limitar precisa de um número inteiro")
            df = df.head(n)
        elif op == "percentual":
            col = _coluna(df, p.get("coluna"))
            total = df[col].sum()
            df = df.assign(**{f"{col}_pct": (df[col] / total * 100).round(2) if total else 0})
    return df.head(LIMITE_LINHAS_SAIDA).reset_index(drop=True)


def tabela_markdown(df: pd.DataFrame) -> str:
    cab = "| " + " | ".join(str(c) for c in df.columns) + " |"
    sep = "| " + " | ".join("---" for _ in df.columns) + " |"
    linhas = ["| " + " | ".join(_fmt(v) for v in linha) + " |" for linha in df.itertuples(index=False)]
    return "\n".join([cab, sep, *linhas])


def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.2f}".rstrip("0").rstrip(".") if v == v else ""
    return str(v)


_RE_NUMERO = re.compile(r"(?<![\w.,])-?\d[\d.,]*\d|(?<![\w.,])\d")


def _decimal(texto: str) -> Decimal | None:
    t = texto.strip()
    if "," in t and "." in t:  # 1.234,56 (pt-BR) ou 1,234.56
        t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") else t.replace(",", "")
    elif "," in t:
        t = t.replace(",", ".") if len(t.split(",")[-1]) != 3 else t.replace(",", "")
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def numeros_fora_da_tabela(texto: str, df: pd.DataFrame) -> list[str]:
    """Números do texto (com 3+ dígitos ou com casas decimais) que não estão na tabela calculada."""
    valores = set()
    for v in df.select_dtypes("number").to_numpy().ravel():
        try:
            d = Decimal(str(v))
        except InvalidOperation:
            continue
        valores.add(d.quantize(Decimal("0.01")))
        valores.add(d.quantize(Decimal("1")))
    fora = []
    for m in _RE_NUMERO.findall(texto):
        d = _decimal(m)
        if d is None:
            continue
        digitos = len(m.replace(".", "").replace(",", "").lstrip("-"))
        if digitos < 3 and d == d.to_integral_value():
            continue  # "2 regiões", "3 meses": não é número calculado
        if d.quantize(Decimal("0.01")) not in valores and d.quantize(Decimal("1")) not in valores:
            fora.append(m)
    return fora


__all__ = ["executar_receita", "ler_csv", "amostra", "tabela_markdown", "numeros_fora_da_tabela", "CalculoErro",
           "SCHEMA_RECEITA", "OPERACOES"]
