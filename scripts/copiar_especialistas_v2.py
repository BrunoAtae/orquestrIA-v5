"""Copia os especialistas das empresas (chefe-*, empresa-a-*, empresa-b-*) da v2 para a v3 e ajusta os caminhos (P-08).

    C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe scripts/copiar_especialistas_v2.py [--forcar]

- Só COPIA: nada na v2 é alterado (regra de convivência do PLANO).
- Troca `conhecimento/` (pasta da v2) por `<Vault>/06_CONHECIMENTO/EMPRESA/`.
- Não sobrescreve um arquivo já copiado, a menos que receba --forcar.
- Confere no fim: nenhum `conhecimento/` sobrou e todo arquivo citado existe no Vault.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ORIGEM = RAIZ.parent / "OrquestrIA-v2" / ".claude" / "agents"
DESTINO = RAIZ / ".claude" / "agents"
BASE_VAULT = "C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3/06_CONHECIMENTO/EMPRESA/"
_RE = re.compile(r"(?<![A-Za-z_/])conhecimento/")
_RE_CITADO = re.compile(re.escape(BASE_VAULT) + r"([A-Za-z0-9_./-]+\.md)")


def main(forcar: bool = False) -> int:
    arquivos = sorted(p for p in ORIGEM.glob("*.md") if p.name.startswith(("chefe-", "empresa-a-", "empresa-b-")))
    DESTINO.mkdir(parents=True, exist_ok=True)
    copiados = pulados = 0
    faltando: set[str] = set()
    for p in arquivos:
        alvo = DESTINO / p.name
        texto = _RE.sub(BASE_VAULT, p.read_text(encoding="utf-8"))
        if alvo.exists() and not forcar:
            pulados += 1
        else:
            alvo.write_text(texto, encoding="utf-8", newline="\n")
            copiados += 1
        if _RE.search(texto):
            print(f"AVISO: sobrou 'conhecimento/' em {p.name}")
        for rel in _RE_CITADO.findall(texto):
            if not (Path(BASE_VAULT) / rel).is_file():
                faltando.add(rel)
    print(f"Especialistas na v2: {len(arquivos)}. Copiados agora: {copiados}. Já existiam: {pulados}.")
    print("Arquivos citados que não existem no Vault: " + (", ".join(sorted(faltando)) if faltando else "nenhum"))
    return 0 if not faltando else 1


if __name__ == "__main__":
    sys.exit(main("--forcar" in sys.argv))
