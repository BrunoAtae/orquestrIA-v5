"""Registro das operações no Vault (FLUXO.md, Fluxo A, passo 9): `04_OPERACOES/<PASTA>/AAAA-MM.md`.

Uma linha por pedido (idempotente: o mesmo request_id não entra duas vezes). Nota nova nasce com
frontmatter completo. Segredo nunca entra aqui (só o que o usuário pediu e o id externo).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from app.utils.arquivos import gravar_atomico

TITULOS = {"LEMBRETES": "Lembretes", "EMAILS": "E-mails", "AGENDA": "Agenda"}


def registrar(vault: Path, pasta: str, request_id: str, texto: str, quando: datetime) -> Path:
    arq = Path(vault) / "04_OPERACOES" / pasta / f"{quando:%Y-%m}.md"
    atual = arq.read_text(encoding="utf-8") if arq.exists() else ""
    if f"`{request_id}`" in atual:
        return arq
    if not atual:
        titulo = TITULOS.get(pasta, pasta.title())
        atual = (f"---\nid: operacoes-{pasta.lower()}-{quando:%Y-%m}\ntipo: operacao\nstatus: ativo\n"
                 f"atualizado: {quando:%Y-%m-%d}\norigem: \"secretario v3 (Python)\"\n"
                 f"tags: [operacoes, {pasta.lower()}]\n---\n\n# {titulo}: {quando:%m/%Y}\n\n"
                 "Escrito só pelo Python do Secretário. Uma linha por pedido.\n\n")
    else:
        atual = _atualizar_data(atual, quando)
    linha = " ".join(texto.split())[:400]
    gravar_atomico(arq, atual.rstrip("\n") + f"\n- {quando:%d/%m/%Y %H:%M} · `{request_id}` · {linha}\n")
    return arq


def _atualizar_data(texto: str, quando: datetime) -> str:
    linhas = texto.split("\n")
    for i, l in enumerate(linhas[:12]):
        if l.startswith("atualizado:"):
            linhas[i] = f"atualizado: {quando:%Y-%m-%d}"
            break
    return "\n".join(linhas)


def tem_registro(vault: Path, pasta: str, request_id: str, quando: datetime) -> bool:
    arq = Path(vault) / "04_OPERACOES" / pasta / f"{quando:%Y-%m}.md"
    return arq.exists() and f"`{request_id}`" in arq.read_text(encoding="utf-8")
