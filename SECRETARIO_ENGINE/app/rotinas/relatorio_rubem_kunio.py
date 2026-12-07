"""Rotina mensal (PC): PDFs de vendas e comissao -> planilha base -> e-mail.

Fluxo: ler PDFs (pdfplumber) -> CONFERIR soma x total impresso -> preencher uma
COPIA da planilha base (openpyxl) pelo mapa mapas/rubem_kunio.yaml -> e-mail com anexo
(em ensaio: .eml em saida/ensaio/AAAA-MM-DD/). Nada e enviado se a conferencia falhar
ou se houver texto suspeito de ordem escondida no PDF.
"""
from __future__ import annotations

import re
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string

from . import email_util
from .base import (Contexto, Resultado, agora, detectar_injecao, estado_carregar, estado_salvar,
                   msg_ensaio, nome_seguro, pasta_ensaio, sha256_arquivo)
from .pdf_tabelas import Documento, conferir, fmt_brl, ler_documento, parse_brl, parse_data_br

ID = "relatorio_rubem_kunio"
MAX_PDF_MB = 30


class MapaInvalido(Exception):
    pass


def mes_anterior(hoje: date) -> str:
    a, m = (hoje.year, hoje.month - 1) if hoje.month > 1 else (hoje.year - 1, 12)
    return f"{a:04d}-{m:02d}"


def carregar_mapa(ctx: Contexto) -> dict:
    arq = ctx.raiz / "mapas" / "rubem_kunio.yaml"
    if not arq.exists():
        raise MapaInvalido(f"Nao achei o mapa de celulas: {arq}")
    try:
        mapa = yaml.safe_load(arq.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise MapaInvalido(f"O mapa rubem_kunio.yaml tem erro de escrita: {e}") from e
    if not isinstance(mapa, dict) or not isinstance(mapa.get("documentos"), dict) or not mapa["documentos"]:
        raise MapaInvalido("O mapa rubem_kunio.yaml precisa ter a secao 'documentos'.")
    for nome, d in mapa["documentos"].items():
        for chave in ("arquivo", "cabecalho_contem", "coluna_valor", "destinos"):
            if chave not in d:
                raise MapaInvalido(f"No mapa, o documento '{nome}' esta sem '{chave}'.")
    return mapa


def _celula(ref: str):
    try:
        col, linha = coordinate_from_string(str(ref))
        return column_index_from_string(col), linha
    except Exception as e:
        raise MapaInvalido(f"Celula invalida no mapa: {ref!r}") from e


def _aba(wb, nome: str):
    if nome not in wb.sheetnames:
        raise MapaInvalido(f"A planilha base nao tem a aba '{nome}' (abas: {', '.join(wb.sheetnames)}).")
    return wb[nome]


def _converter(valor: str, formato: str | None):
    if formato == "moeda":
        v = parse_brl(valor)
        return float(v) if v is not None else valor
    if formato == "inteiro":
        s = re.sub(r"\D", "", str(valor))
        return int(s) if s else valor
    if formato == "data":
        d = parse_data_br(valor)
        return d if d else valor
    return valor


def _escrever_celula(ws, ref: str, valor, formato: str | None = None, sobrescrever=True):
    col, lin = _celula(ref)
    c = ws.cell(row=lin, column=col)
    if isinstance(c.value, str) and c.value.startswith("="):
        raise MapaInvalido(f"A celula {ws.title}!{ref} tem uma formula; o mapa nao pode apontar para ela.")
    if not sobrescrever and c.value not in (None, ""):
        raise MapaInvalido(f"A celula {ws.title}!{ref} ja tem conteudo ({str(c.value)[:30]!r}); ajuste o mapa.")
    c.value = valor
    if formato == "moeda":
        c.number_format = "#,##0.00"
    elif formato == "data":
        c.number_format = "DD/MM/YYYY"


def preencher_planilha(wb, mapa: dict, docs: dict[str, list[Documento]], mes: str) -> dict:
    """Aplica os destinos do mapa. Devolve resumo (numeros calculados) ou levanta MapaInvalido."""
    resumo: dict = {}
    for nome, cfg in mapa["documentos"].items():
        lista = docs[nome]
        linhas = [l for d in lista for l in d.linhas]
        formatos = cfg.get("formatos", {}) or {}
        norm_fmt = {k.casefold(): v for k, v in formatos.items()}
        soma = sum((d.soma_linhas for d in lista), Decimal("0"))
        total_pdf = sum((d.total_pdf or Decimal("0") for d in lista), Decimal("0"))
        resumo[nome] = {"linhas": len(linhas), "soma": soma, "total_pdf": total_pdf, "grupos": {}}
        for dest in cfg["destinos"]:
            tipo = dest.get("tipo")
            ws = _aba(wb, dest.get("aba", ""))
            if tipo == "linhas":
                col0, lin0 = _celula(dest["inicio"])
                cols = {k.casefold(): column_index_from_string(v) for k, v in dest["colunas"].items()}
                for i, linha in enumerate(linhas):
                    linha_n = {k.casefold(): v for k, v in linha.items()}
                    for nome_col, idx in cols.items():
                        if nome_col not in linha_n:
                            raise MapaInvalido(f"A coluna '{nome_col}' do mapa nao existe no PDF de {nome}.")
                        _escrever_celula(ws, f"{_letra(idx)}{lin0 + i}",
                                         _converter(linha_n[nome_col], norm_fmt.get(nome_col)),
                                         norm_fmt.get(nome_col), sobrescrever=False)
            elif tipo == "celula":
                fonte = dest.get("fonte", "soma_linhas")
                if fonte == "soma_linhas":
                    v, fmt = float(soma), "moeda"
                elif fonte == "total_pdf":
                    v, fmt = float(total_pdf), "moeda"
                elif fonte == "contagem_linhas":
                    v, fmt = len(linhas), None
                elif fonte == "mes":
                    v, fmt = f"{mes[5:7]}/{mes[:4]}", None
                elif fonte == "texto":
                    v, fmt = str(dest.get("texto", "")), None
                else:
                    raise MapaInvalido(f"Fonte desconhecida no mapa: {fonte!r}")
                _escrever_celula(ws, dest["celula"], v, fmt)
            elif tipo == "por_grupo":
                colg = dest["coluna_grupo"].casefold()
                colv = (dest.get("coluna_soma") or cfg["coluna_valor"]).casefold()
                somas: dict[str, Decimal] = {}
                for l in linhas:
                    ln = {k.casefold(): v for k, v in l.items()}
                    g = ln.get(colg, "").strip()
                    somas[g] = somas.get(g, Decimal("0")) + (parse_brl(ln.get(colv)) or Decimal("0"))
                grupos = {k.casefold(): (k, ref) for k, ref in dest["grupos"].items()}
                sem_destino = [g for g in somas if g.casefold() not in grupos]
                if sem_destino:
                    raise MapaInvalido(
                        f"No PDF de {nome} tem '{', '.join(sem_destino)}' mas o mapa nao diz onde colocar; "
                        f"nao vou deixar ninguem de fora do relatorio.")
                for chave, (nome_g, ref) in grupos.items():
                    v = next((s for g, s in somas.items() if g.casefold() == chave), Decimal("0"))
                    _escrever_celula(ws, ref, float(v), "moeda")
                    resumo[nome]["grupos"][nome_g] = v
            else:
                raise MapaInvalido(f"Tipo de destino desconhecido no mapa: {tipo!r}")
    return resumo


def _letra(idx: int) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(idx)


def executar(ctx: Contexto) -> Resultado:
    p = ctx.parametros
    try:
        mapa = carregar_mapa(ctx)
    except MapaInvalido as e:
        return Resultado.erro(str(e))
    mes = str(p.get("mes") or mes_anterior(agora(ctx.config).date()))
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
        return Resultado.aviso(f"O mes '{mes}' nao esta no formato AAAA-MM (ex.: 2026-10).")
    pasta_pdfs = ctx.caminho(p.get("pasta_pdfs") or mapa.get("pasta_pdfs", "entrada_rotinas/rubem_kunio"))
    base_xlsx = ctx.caminho(p.get("planilha_base") or mapa.get("planilha_base", ""))

    if not base_xlsx.is_file():
        return Resultado.aviso(f"Falta a planilha base ({base_xlsx.name}). Coloque-a em {base_xlsx.parent}.")
    # 1) achar os PDFs
    achados: dict[str, list[Path]] = {}
    faltando = []
    for nome, cfg in mapa["documentos"].items():
        padrao = str(cfg["arquivo"]).replace("{mes}", mes)
        arqs = sorted(f for f in pasta_pdfs.glob(padrao) if f.is_file()) if pasta_pdfs.is_dir() else []
        if not arqs:
            faltando.append(padrao)
        achados[nome] = arqs
    if faltando:
        return Resultado.aviso(f"Faltam PDFs de {mes[5:]}/{mes[:4]} em {pasta_pdfs}: {', '.join(faltando)}. Nao enviei nada.",
                               detalhes={"faltando": faltando, "mes": mes})

    # 2) ler + conferir + procurar ordens escondidas
    docs: dict[str, list[Documento]] = {}
    tol = Decimal(str(mapa.get("tolerancia", 0.01)))
    problemas, suspeitas = [], []
    conferencias = []
    for nome, arqs in achados.items():
        docs[nome] = []
        cfg = mapa["documentos"][nome]
        for arq in arqs:
            if arq.stat().st_size > MAX_PDF_MB * 1024 * 1024:
                return Resultado.aviso(f"O PDF {arq.name} e grande demais (> {MAX_PDF_MB} MB). Nao enviei nada.")
            try:
                doc = ler_documento(arq, cfg["cabecalho_contem"], cfg["coluna_valor"],
                                    cfg.get("rotulo_total", "total"), float(mapa.get("gap_colunas", 7)))
            except Exception as e:
                return Resultado.aviso(f"Nao consegui ler o PDF {arq.name}: {str(e)[:160]}. Nao enviei nada.",
                                       detalhes={"arquivo": arq.name})
            docs[nome].append(doc)
            for s in detectar_injecao(doc.texto):
                suspeitas.append(f"{arq.name}: \"{s}\"")
            ok, expl = conferir(doc, tol)
            conferencias.append({"arquivo": arq.name, "linhas": len(doc.linhas), "soma": str(doc.soma_linhas),
                                 "total_pdf": None if doc.total_pdf is None else str(doc.total_pdf),
                                 "bateu": ok, "estrategia": doc.estrategia})
            if not ok:
                problemas.append(expl)
    if suspeitas:
        ctx.log.warning("Texto suspeito (tratado so como dado) em %s", suspeitas)
        return Resultado.aviso(
            "Achei no PDF um texto que parece dar ordens ao robo; tratei so como dado e NAO enviei nada. "
            "Confira o arquivo: " + "; ".join(suspeitas)[:300],
            detalhes={"suspeitas_injecao": suspeitas, "conferencias": conferencias, "enviado": False, "mes": mes})
    if problemas:
        return Resultado.aviso("Conferencia falhou, NAO enviei: " + "; ".join(problemas),
                               detalhes={"conferencias": conferencias, "enviado": False, "mes": mes})

    # 3) preencher uma COPIA da planilha base
    nome_saida = nome_seguro(str(mapa.get("nome_saida", "relatorio_{mes}.xlsx")).replace("{mes}", mes))
    pasta_dest = pasta_ensaio(ctx) if ctx.ensaio else (ctx.pasta_saida / "rubem_kunio")
    pasta_dest.mkdir(parents=True, exist_ok=True)
    copia = pasta_dest / nome_saida
    hash_antes = sha256_arquivo(base_xlsx)
    shutil.copyfile(base_xlsx, copia)
    try:
        wb = load_workbook(copia)
        resumo = preencher_planilha(wb, mapa, docs, mes)
        wb.save(copia)
    except MapaInvalido as e:
        copia.unlink(missing_ok=True)
        return Resultado.erro(f"O mapa de celulas nao combina com a planilha/PDF: {e}")
    except Exception as e:
        copia.unlink(missing_ok=True)
        return Resultado.erro(f"Nao consegui preencher a planilha: {type(e).__name__}: {str(e)[:160]}")
    assert sha256_arquivo(base_xlsx) == hash_antes  # a original nunca muda

    numeros = {k: {"linhas": v["linhas"], "soma": str(v["soma"]),
                   "por_grupo": {g: str(s) for g, s in v["grupos"].items()}} for k, v in resumo.items()}
    base_det = {"mes": mes, "conferencias": conferencias, "numeros": numeros, "planilha": str(copia), "enviado": False}

    # 4) anti-duplicidade (so em modo real)
    estado = estado_carregar(ctx, ID)
    if not ctx.ensaio and estado.get("enviados", {}).get(mes) and not p.get("reenviar"):
        return Resultado.aviso(f"O relatorio de {mes[5:]}/{mes[:4]} ja foi enviado antes. Para reenviar, peca 'reenviar'.",
                               [str(copia)], **base_det)

    # 5) e-mail
    dests = email_util.normalizar_destinatarios(p.get("destinatarios"))
    mes_br = f"{mes[5:]}/{mes[:4]}"
    tv = resumo.get("vendas", {}).get("soma")
    tc = resumo.get("comissao", {}).get("soma")
    linhas_corpo = [f"Segue o relatorio mensal de {mes_br} (planilha em anexo).", ""]
    if tv is not None:
        linhas_corpo.append(f"Vendas: {fmt_brl(tv)}")
    if tc is not None:
        linhas_corpo.append(f"Comissao: {fmt_brl(tc)}")
    linhas_corpo += ["", "Conferido: a soma das linhas bate com o total de cada PDF.", "Enviado automaticamente pelo secretario."]
    res = email_util.enviar_ou_ensaio(
        ctx, dests, str(p.get("assunto", "Relatorio mensal Rubem e Kunio - {mes}")).replace("{mes}", mes_br),
        "\n".join(linhas_corpo), [copia],
        f"o relatorio {mes_br} (vendas {fmt_brl(tv) if tv is not None else '-'}, "
        f"comissao {fmt_brl(tc) if tc is not None else '-'})",
        f"relatorio_rubem_kunio_{mes}", arquivos_extra=[str(copia)])
    res.detalhes.update({k: v for k, v in base_det.items() if k != "enviado"})
    if res.status == "ok" and not ctx.ensaio:
        estado.setdefault("enviados", {})[mes] = agora(ctx.config).isoformat()
        estado_salvar(ctx, ID, estado)
    if res.status == "aviso":
        res.arquivos = [str(copia)]
    return res
