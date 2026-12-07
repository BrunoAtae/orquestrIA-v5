"""Ferramenta de apoio para ajustar o mapa de celulas quando o PDF real chegar.

Mostra o que o robo ENXERGA (nao altera nada, nao envia nada):

  C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe -m app.rotinas.inspecionar pdf  caminho\\arquivo.pdf
  C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe -m app.rotinas.inspecionar pdf  caminho\\arquivo.pdf --colunas "Cliente,Valor" --valor "Valor (R$)"
  C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe -m app.rotinas.inspecionar planilha caminho\\planilha_base.xlsx
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _pdf(args) -> int:
    import pdfplumber

    from .pdf_tabelas import conferir, fmt_brl, ler_documento

    caminho = Path(args.arquivo)
    with pdfplumber.open(str(caminho)) as pdf:
        print(f"PDF: {caminho.name}  ({len(pdf.pages)} pagina(s))")
        for n, page in enumerate(pdf.pages[: args.paginas], 1):
            print(f"\n=== Pagina {n}: texto como o robo le (primeiras {args.linhas} linhas) ===")
            for linha in (page.extract_text() or "").splitlines()[: args.linhas]:
                print("  " + linha)
            tabs = page.extract_tables()
            print(f"--- tabelas com bordas encontradas: {len(tabs)}")
            for i, t in enumerate(tabs[:2], 1):
                print(f"  tabela {i}, cabecalho provavel: {t[0] if t else []}")
    if args.colunas and args.valor:
        cab = [c.strip() for c in args.colunas.split(",") if c.strip()]
        try:
            d = ler_documento(caminho, cab, args.valor)
        except Exception as e:
            print(f"\nNAO consegui montar a tabela: {e}")
            return 1
        ok, expl = conferir(d)
        print(f"\n=== Leitura com o mapa informado (estrategia: {d.estrategia}) ===")
        print("Colunas:", d.cabecalho)
        print("Linhas de dados:", len(d.linhas))
        for l in d.linhas[:5]:
            print("  ", l)
        print("Soma das linhas:", fmt_brl(d.soma_linhas))
        print("Total impresso :", fmt_brl(d.total_pdf) if d.total_pdf is not None else "(nao achei)")
        print("Conferencia    :", "BATE" if ok else f"NAO BATE - {expl}")
        return 0 if ok else 2
    print("\nDica: acrescente --colunas \"palavra1,palavra2\" --valor \"Nome da coluna de valor\" para ver a leitura da tabela.")
    return 0


def _planilha(args) -> int:
    from openpyxl import load_workbook

    wb = load_workbook(args.arquivo)  # formulas aparecem como texto "=..."
    for ws in wb.worksheets:
        print(f"\n=== Aba '{ws.title}' (use este nome no mapa) ===")
        n = 0
        for linha in ws.iter_rows():
            for c in linha:
                if c.value not in (None, ""):
                    print(f"  {c.coordinate}: {str(c.value)[:70]}")
                    n += 1
                    if n >= args.max:
                        break
            if n >= args.max:
                print("  ...")
                break
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mostra o que o robo enxerga num PDF ou numa planilha")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pdf")
    p.add_argument("arquivo")
    p.add_argument("--colunas", help="palavras que aparecem no cabecalho, separadas por virgula")
    p.add_argument("--valor", help="nome da coluna de valor (a que e somada)")
    p.add_argument("--paginas", type=int, default=2)
    p.add_argument("--linhas", type=int, default=40)
    p.set_defaults(fn=_pdf)
    q = sub.add_parser("planilha")
    q.add_argument("arquivo")
    q.add_argument("--max", type=int, default=120)
    q.set_defaults(fn=_planilha)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
