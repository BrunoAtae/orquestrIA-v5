"""Medição dos modelos de embeddings (F8, Tarefa 1). Regra 4: escolha por número medido, não por opinião.

    python -m app.memory.rag.medir_modelos --perguntas perguntas.json --pasta "<Vault ou pasta de notas>"
        [--modelos nome1 nome2 ...]

`perguntas.json`: [{"pergunta": "...", "arquivo": "02_PROJETOS/frete.md"}, ...] (o dono fornece 30 reais).
Mede, para cada modelo: acerto entre os 5 primeiros, tempo para indexar, tempo por pergunta e pico de memória.
Roda tudo num banco em memória (nada vai para o Supabase).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Optional

from app.memory.rag.banco import BancoMemoria
from app.memory.rag.embedder import MODELO_PADRAO, Embedder, EmbedderFalso
from app.memory.rag.fatiador import arquivos_do_vault
from app.memory.rag.indice import IndiceMemoria

DONO = "00000000-0000-4000-8000-000000000001"
ESPACO = "00000000-0000-4000-8000-000000000002"
CANDIDATOS = [MODELO_PADRAO, "intfloat/multilingual-e5-small"]


def medir(embedder: Embedder, pasta: Path, perguntas: list[dict], k: int = 5) -> dict:
    tracemalloc.start()
    indice = IndiceMemoria(BancoMemoria(), embedder)
    arquivos, _ = arquivos_do_vault(pasta)
    t0 = time.perf_counter()
    trechos = 0
    for arq in arquivos:
        rel = arq.relative_to(pasta).as_posix()
        trechos += indice.guardar(DONO, ESPACO, "vault", rel, arq.stem, arq.read_text(encoding="utf-8", errors="replace"))
    t_indexar = time.perf_counter() - t0
    acertos, t1 = 0, time.perf_counter()
    for p in perguntas:
        achados = indice.buscar(DONO, ESPACO, p["pergunta"], k=k)
        acertos += any(a.origem_id == p["arquivo"] for a in achados)
    t_perguntas = time.perf_counter() - t1
    _, pico = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    n = len(perguntas) or 1
    return {"modelo": embedder.nome, "dimensao": embedder.dimensao, "trechos": trechos,
            "acerto_em_5": acertos, "perguntas": len(perguntas), "acerto_pct": round(100 * acertos / n, 1),
            "indexar_s": round(t_indexar, 2), "por_pergunta_ms": round(1000 * t_perguntas / n, 1),
            "pico_memoria_mb": round(pico / 1_048_576, 1)}


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Mede os modelos de embeddings candidatos.")
    ap.add_argument("--perguntas", required=True)
    ap.add_argument("--pasta", required=True)
    ap.add_argument("--modelos", nargs="*", default=CANDIDATOS)
    ap.add_argument("--falso", action="store_true", help="só o embedder falso (teste do script)")
    a = ap.parse_args(argv)
    perguntas = json.loads(Path(a.perguntas).read_text(encoding="utf-8"))
    resultados = []
    if a.falso:
        resultados.append(medir(EmbedderFalso(), Path(a.pasta), perguntas))
    else:
        from app.memory.rag.embedder import EmbedderFastEmbed
        for nome in a.modelos:
            try:
                resultados.append(medir(EmbedderFastEmbed(nome), Path(a.pasta), perguntas))
            except Exception as e:  # noqa: BLE001 - modelo que não carrega aparece na tabela, não derruba
                resultados.append({"modelo": nome, "erro": str(e)[:200]})
    print(f"{'modelo':<62}{'acerto':>9}{'indexar':>10}{'pergunta':>10}{'memória':>10}")
    for r in resultados:
        if "erro" in r:
            print(f"{r['modelo']:<62} não rodou: {r['erro']}")
        else:
            print(f"{r['modelo']:<62}{r['acerto_em_5']:>4}/{r['perguntas']:<4}{r['indexar_s']:>9}s"
                  f"{r['por_pergunta_ms']:>8}ms{r['pico_memoria_mb']:>8}MB")
    print(json.dumps(resultados, ensure_ascii=False))
    return 0 if resultados and "erro" not in resultados[0] else 1


if __name__ == "__main__":
    sys.exit(main())
