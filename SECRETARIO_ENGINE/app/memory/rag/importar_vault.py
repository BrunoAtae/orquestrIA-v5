"""Importador OPCIONAL e de uso único do Vault do dono (F8, Tarefa 7). Pendência 5 do Plano Mestre: quem decide
rodar é o dono. Roda no PC (onde o Vault está), falando com o Supabase pelas variáveis de ambiente.

    python -m app.memory.rag.importar_vault --dono <uuid> --espaco <uuid> --pasta "<Vault>"            (simula)
    python -m app.memory.rag.importar_vault --dono <uuid> --espaco <uuid> --pasta "<Vault>" --confirmar

Nunca entram: 07_SISTEMA_DADOS/, 09_ARQUIVO/, pastas com ponto, cópias de conflito do Drive, nota `privado: true`
e trecho com segredo. Repetir não duplica (hash). Nada do Vault vai para o repositório.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Optional

from app.memory.rag.fatiador import arquivos_do_vault, fatiar, privado
from app.memory.rag.indice import IndiceMemoria, MemoriaErro, conferir_dono


def importar(pasta: Path, dono: str, espaco: str, indice: Optional[IndiceMemoria], confirmar: bool,
             registros: Any = None) -> dict:
    dono, espaco = conferir_dono(dono, espaco)
    arquivos, pulados = arquivos_do_vault(pasta)
    pulados["privado"] = 0
    trechos = gravados = 0
    for arq in arquivos:
        texto = arq.read_text(encoding="utf-8", errors="replace")
        if privado(texto):
            pulados["privado"] += 1
            continue
        rel = arq.relative_to(pasta).as_posix()
        partes = fatiar(texto, arq.stem, "vault", rel)
        trechos += len(partes)
        if confirmar and partes:
            if indice is None:
                raise MemoriaErro("para gravar, falta o índice (banco e embedder)")
            gravados += indice.guardar(dono, espaco, "vault", rel, arq.stem, texto)
    if confirmar and registros is not None:
        registros.auditoria(dono, espaco, "dono", "importou_vault", "memoria", {"trechos": gravados})
    return {"arquivos": len(arquivos) - pulados["privado"], "trechos": trechos, "gravados": gravados,
            "pulados": pulados, "simulacao": not confirmar}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Importa (uma vez) o Vault do dono para a memória.")
    ap.add_argument("--dono", required=True)
    ap.add_argument("--espaco", required=True)
    ap.add_argument("--pasta", required=True)
    ap.add_argument("--confirmar", action="store_true", help="sem isto, só mostra o que faria")
    a = ap.parse_args(argv)
    pasta = Path(a.pasta)
    if not pasta.is_dir():
        print(f"Pasta não encontrada: {pasta}", file=sys.stderr)
        return 2
    indice = None
    if a.confirmar:
        from app.memory.rag.banco import ClientePostgrestSimples
        from app.memory.rag.embedder import EmbedderFastEmbed
        url, chave = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_CHAVE_SERVICO", "")
        if not url or not chave:
            print("Faltam SUPABASE_URL e SUPABASE_CHAVE_SERVICO no ambiente.", file=sys.stderr)
            return 2
        indice = IndiceMemoria(ClientePostgrestSimples(url, chave), EmbedderFastEmbed())
    try:
        r = importar(pasta, a.dono, a.espaco, indice, a.confirmar)
    except MemoriaErro as e:
        print(str(e), file=sys.stderr)
        return 2
    print(("SIMULAÇÃO (nada gravado). " if r["simulacao"] else "Importado. ")
          + f"Arquivos: {r['arquivos']} · trechos: {r['trechos']} · gravados: {r['gravados']}")
    for motivo, n in r["pulados"].items():
        print(f"  pulados ({motivo}): {n}")
    if r["simulacao"]:
        print("Para gravar de verdade, rode de novo com --confirmar.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
