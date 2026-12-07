"""Perfil de planilha calculado por SCRIPT (inegociável: números só por script, nunca de cabeça).

Quem lê o anexo (o leitor em quarentena) recebe só este texto pronto e só pode citar os números que estão nele.
Cobre .xlsx/.xlsm (openpyxl) e .csv brasileiro (";" ou ",", "1.234,56", "R$ 10,00", utf-8 ou latin-1).
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

MAX_ABAS = 8
MAX_COLUNAS = 30
MAX_LINHAS = 200_000
MAX_TEXTO = 12_000
_RE_NUM_BR = re.compile(r"^-?\(?(?:R\$\s*)?-?\d{1,3}(?:\.\d{3})*(?:,\d+)?\)?$|^-?(?:R\$\s*)?-?\d+(?:,\d+)?$")


class PlanilhaErro(ValueError):
    """Planilha que não dá para abrir (formato, tamanho)."""


def numero_br(x: float) -> str:
    """1234.5 -> '1.234,50'; inteiro sem casas."""
    if float(x).is_integer() and abs(x) < 1e15:
        return f"{int(x):,}".replace(",", ".")
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _para_numero(serie):
    """Coluna de texto com cara de número brasileiro vira número (pelo menos 80% dos preenchidos)."""
    import pandas as pd
    if pd.api.types.is_numeric_dtype(serie):
        return serie
    texto = serie.dropna().astype(str).str.strip()
    texto = texto[texto != ""]
    if texto.empty or texto.str.match(_RE_NUM_BR).mean() < 0.8:
        return serie
    limpo = (serie.astype(str).str.strip().str.replace("R$", "", regex=False).str.replace(" ", "", regex=False)
             .str.replace(r"^\((.*)\)$", r"-\1", regex=True).str.replace(".", "", regex=False)
             .str.replace(",", ".", regex=False))
    return pd.to_numeric(limpo, errors="coerce")


def _ler_csv(arq: Path):
    import pandas as pd
    bruto = arq.read_bytes()
    for codif in ("utf-8-sig", "latin-1"):
        try:
            texto = bruto.decode(codif)
            break
        except UnicodeDecodeError:
            continue
    amostra = texto[:5000]
    try:
        sep = csv.Sniffer().sniff(amostra, delimiters=";,\t|").delimiter
    except csv.Error:
        sep = ";" if amostra.count(";") > amostra.count(",") else ","
    df = pd.read_csv(io.StringIO(texto), sep=sep, dtype=str, nrows=MAX_LINHAS, keep_default_na=True)
    return {"(arquivo)": df}


def _ler_excel(arq: Path):
    import pandas as pd
    try:
        abas = pd.read_excel(arq, sheet_name=None, nrows=MAX_LINHAS, engine="openpyxl")
    except Exception as e:  # noqa: BLE001
        raise PlanilhaErro(f"Não consegui abrir a planilha ({type(e).__name__}).") from None
    return dict(list(abas.items())[:MAX_ABAS])


def perfil(arq: Path) -> str:
    """Texto com o perfil da planilha. Só fatos calculados aqui; nada estimado."""
    arq = Path(arq)
    ext = arq.suffix.lower()
    if ext == ".csv":
        abas = _ler_csv(arq)
    elif ext in (".xlsx", ".xlsm"):
        abas = _ler_excel(arq)
    else:
        raise PlanilhaErro("Planilha nesse formato eu ainda não abro (mande .xlsx ou .csv).")
    linhas = [f"PERFIL CALCULADO POR SCRIPT (Python/pandas) do arquivo {arq.name}. Os números abaixo são exatos."]
    for nome, df in abas.items():
        df = df.dropna(how="all").dropna(axis=1, how="all")
        linhas.append(f"\n== Aba: {nome} · {len(df)} linhas com dados · {len(df.columns)} colunas")
        if df.empty:
            continue
        for col in list(df.columns)[:MAX_COLUNAS]:
            serie = _para_numero(df[col])
            preench = int(serie.notna().sum())
            rotulo = " ".join(str(col).split())[:60]
            import pandas as pd
            if pd.api.types.is_numeric_dtype(serie) and preench:
                s = serie.dropna()
                linhas.append(f"- {rotulo} (número, {preench} preenchidas): soma {numero_br(s.sum())}; "
                              f"média {numero_br(s.mean())}; mínimo {numero_br(s.min())}; máximo {numero_br(s.max())}")
            elif pd.api.types.is_datetime64_any_dtype(serie) and preench:
                s = serie.dropna()
                linhas.append(f"- {rotulo} (data, {preench} preenchidas): de {s.min():%d/%m/%Y} a {s.max():%d/%m/%Y}")
            else:
                cont = serie.dropna().astype(str).str.strip()
                cont = cont[cont != ""].value_counts().head(5)
                mais = "; ".join(f"{str(k)[:40]} ({v})" for k, v in cont.items())
                linhas.append(f"- {rotulo} (texto, {preench} preenchidas, {serie.nunique()} diferentes)"
                              + (f": mais frequentes {mais}" if mais else ""))
        if len(df.columns) > MAX_COLUNAS:
            linhas.append(f"(mais {len(df.columns) - MAX_COLUNAS} colunas não mostradas)")
        primeiras = df.head(3).astype(str).map(lambda v: v[:30]).to_csv(sep="|", index=False).strip()
        linhas.append("Primeiras linhas:\n" + primeiras)
    texto = "\n".join(linhas)
    return texto if len(texto) <= MAX_TEXTO else texto[:MAX_TEXTO] + "\n(perfil cortado por tamanho)"


__all__ = ["perfil", "numero_br", "PlanilhaErro"]
