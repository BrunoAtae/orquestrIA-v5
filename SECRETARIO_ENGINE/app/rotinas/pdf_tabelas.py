"""Leitura de tabelas de PDF "exportado do Excel" (texto selecionavel) com pdfplumber.

Duas estrategias, na ordem:
  1. tabela com linhas/bordas (extract_tables);
  2. por POSICAO das palavras (PDFs sem bordas): as colunas nascem do cabecalho.
Os numeros saem sempre do texto do PDF; nada e "adivinhado".
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

import pdfplumber


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.casefold().split())


def parse_brl(txt) -> Optional[Decimal]:
    """'R$ 1.234,56' -> Decimal('1234.56'); '(1.234,56)' e '-1.234,56' sao negativos.
    Devolve None se nao for numero."""
    if txt is None:
        return None
    s = str(txt).strip()
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-") or s.endswith("-")
    s = re.sub(r"[R$\s()\-+]", "", s).replace(" ", "")
    if not s or not re.fullmatch(r"[\d.,]+", s):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # 1.234 (milhar)
        s = s.replace(".", "")
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


def parse_data_br(txt) -> Optional["date"]:  # noqa: F821
    from datetime import date

    m = re.fullmatch(r"\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\s*", str(txt or ""))
    if not m:
        return None
    d, mo, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if a < 100:
        a += 2000
    try:
        return date(a, mo, d)
    except ValueError:
        return None


@dataclass
class Documento:
    """Resultado da leitura de UM pdf."""
    arquivo: str
    cabecalho: list[str] = field(default_factory=list)
    linhas: list[dict[str, str]] = field(default_factory=list)  # so linhas de dados
    total_pdf: Optional[Decimal] = None
    soma_linhas: Decimal = Decimal("0")
    ilegiveis: list[str] = field(default_factory=list)  # linhas com valor que nao deu para ler
    texto: str = ""
    estrategia: str = ""


def _limpar(c) -> str:
    return " ".join(str(c or "").replace("\n", " ").split())


def _tabelas_com_linhas(page) -> list[list[list[str]]]:
    try:
        tabs = page.extract_tables()
    except Exception:
        return []
    return [[[_limpar(c) for c in linha] for linha in t] for t in tabs if t]


def _achar_cabecalho(linhas: list[list[str]], exigidos: list[str]) -> Optional[int]:
    req = [norm(e) for e in exigidos]
    for i, linha in enumerate(linhas):
        junto = " | ".join(norm(c) for c in linha)
        if all(r in junto for r in req):
            return i
    return None


def _linhas_de_palavras(page, tol: float = 3.0) -> list[list[dict]]:
    palavras = page.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5)
    palavras.sort(key=lambda w: (round(w["top"]), w["x0"]))
    linhas: list[list[dict]] = []
    for w in palavras:
        if linhas and abs(linhas[-1][0]["top"] - w["top"]) <= tol:
            linhas[-1].append(w)
        else:
            linhas.append([w])
    for l in linhas:
        l.sort(key=lambda w: w["x0"])
    return linhas


def _agrupar_por_lacuna(palavras: list[dict], gap: float) -> list[list[dict]]:
    grupos: list[list[dict]] = []
    for w in palavras:
        if grupos and w["x0"] - grupos[-1][-1]["x1"] <= gap:
            grupos[-1].append(w)
        else:
            grupos.append([w])
    return grupos


def _tabela_por_posicao(page, exigidos: list[str], gap: float,
                        ancoras_prev: Optional[list[tuple[float, float]]]):
    """Devolve (cabecalho, linhas, ancoras) ou None."""
    linhas_p = _linhas_de_palavras(page)
    req = [norm(e) for e in exigidos]
    idx_cab = None
    for i, l in enumerate(linhas_p):
        if all(r in norm(" ".join(w["text"] for w in l)) for r in req):
            idx_cab = i
            break
    if idx_cab is None:
        if ancoras_prev is None:
            return None
        cabecalho, ancoras, inicio = None, ancoras_prev, 0
    else:
        grupos = _agrupar_por_lacuna(linhas_p[idx_cab], gap)
        cabecalho = [" ".join(w["text"] for w in g) for g in grupos]
        ancoras = [(g[0]["x0"], g[-1]["x1"]) for g in grupos]
        inicio = idx_cab + 1
    # fronteiras no meio da lacuna entre colunas vizinhas
    fronteiras = [-1e9] + [(ancoras[i][1] + ancoras[i + 1][0]) / 2 for i in range(len(ancoras) - 1)] + [1e9]
    saida: list[list[str]] = []
    for l in linhas_p[inicio:]:
        cel = [[] for _ in ancoras]
        for w in l:
            cx = (w["x0"] + w["x1"]) / 2
            for c in range(len(ancoras)):
                if fronteiras[c] <= cx < fronteiras[c + 1]:
                    cel[c].append(w["text"])
                    break
        saida.append([" ".join(c) for c in cel])
    return cabecalho, saida, ancoras


def ler_documento(caminho: Path, cabecalho_contem: list[str], coluna_valor: str,
                  rotulo_total: str = "total", gap_colunas: float = 7.0) -> Documento:
    """Le um PDF e separa linhas de dados, total impresso e soma calculada."""
    doc = Documento(arquivo=Path(caminho).name)
    cabecalho: list[str] = []
    todas: list[list[str]] = []
    textos: list[str] = []
    estrategia = ""
    ancoras = None
    with pdfplumber.open(str(caminho)) as pdf:
        for page in pdf.pages:
            textos.append(page.extract_text() or "")
            achou = False
            for tab in _tabelas_com_linhas(page):
                i = _achar_cabecalho(tab, cabecalho_contem)
                if i is not None:
                    if not cabecalho:
                        cabecalho = tab[i]
                    todas.extend(tab[i + 1:])
                    achou = True
                    estrategia = estrategia or "linhas"
                elif cabecalho and len(tab[0]) == len(cabecalho):  # continuacao sem cabecalho
                    todas.extend(tab)
                    achou = True
            if achou:
                continue
            r = _tabela_por_posicao(page, cabecalho_contem, gap_colunas, ancoras)
            if r:
                cab, linhas, ancoras = r
                if cab and not cabecalho:
                    cabecalho = cab
                todas.extend(linhas)
                estrategia = estrategia or "posicao"
    doc.texto = "\n".join(textos)
    doc.estrategia = estrategia
    if not cabecalho:
        raise ValueError(f"Nao encontrei a tabela com as colunas {cabecalho_contem} em {doc.arquivo}")
    doc.cabecalho = cabecalho
    normas = [norm(c) for c in cabecalho]
    if norm(coluna_valor) not in normas:
        raise ValueError(f"A coluna '{coluna_valor}' nao existe no PDF {doc.arquivo} (colunas: {cabecalho})")
    iv = normas.index(norm(coluna_valor))
    rt = norm(rotulo_total)
    for cels in todas:
        cels = (cels + [""] * len(cabecalho))[: len(cabecalho)]
        if not any(cels):
            continue
        rot = next((c for c in cels if c), "")
        nrot = norm(rot)
        if nrot.startswith(rt):
            v = parse_brl(cels[iv])
            if v is None:  # total fora da coluna esperada: ultimo numero da linha
                for c in reversed(cels):
                    v = parse_brl(c)
                    if v is not None:
                        break
            if v is not None:
                doc.total_pdf = v
            continue
        if nrot.startswith(("subtotal", "sub-total", "sub total")):
            continue
        if not cels[iv]:
            continue  # linha de continuacao de texto
        v = parse_brl(cels[iv])
        if v is None:
            doc.ilegiveis.append(" | ".join(c for c in cels if c)[:120])
            continue
        doc.linhas.append(dict(zip(cabecalho, cels)))
        doc.soma_linhas += v
    if doc.total_pdf is None:  # total impresso fora da tabela (texto solto)
        for linha in reversed(doc.texto.splitlines()):
            m = re.match(rf"\s*{re.escape(rotulo_total)}\b.*?(-?[\d.]+,\d{{2}})\s*$", linha, re.IGNORECASE)
            if m:
                doc.total_pdf = parse_brl(m.group(1))
                break
    return doc


def conferir(doc: Documento, tolerancia: Decimal = Decimal("0.01")) -> tuple[bool, str]:
    """(bateu?, explicacao em portugues)"""
    if doc.ilegiveis:
        return False, f"{len(doc.ilegiveis)} linha(s) com valor ilegivel em {doc.arquivo}"
    if not doc.linhas:
        return False, f"nenhuma linha de dados em {doc.arquivo}"
    if doc.total_pdf is None:
        return False, f"nao achei o total impresso em {doc.arquivo}"
    dif = abs(doc.soma_linhas - doc.total_pdf)
    if dif > tolerancia:
        return False, (f"em {doc.arquivo} a soma das linhas ({fmt_brl(doc.soma_linhas)}) "
                       f"nao bate com o total do PDF ({fmt_brl(doc.total_pdf)}); diferenca {fmt_brl(dif)}")
    return True, "ok"


def fmt_brl(v: Decimal) -> str:
    s = f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if v < 0 else "") + "R$ " + s
