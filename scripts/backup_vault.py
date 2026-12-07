"""Backup do Vault (P-20; decisão de 24/11/2026: fica em 09_ARQUIVO/BACKUPS/).

Cria `vault_AAAA-MM-DD_HHMMSS.zip` com o Vault inteiro, menos: os próprios backups,
`07_SISTEMA_DADOS/locks` e temporários (*.tmp). Depois abre o zip e confere (integridade e contagem).
Por padrão NÃO apaga nada. `--manter N` apaga os backups mais antigos além dos N mais novos
(só arquivos vault_*.zip desta pasta).

Limite aceito pelo usuário: protege contra edição errada, não contra perder a pasta inteira no Drive.

Uso:
  C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe scripts/backup_vault.py [--vault CAMINHO] [--manter N]
"""
from __future__ import annotations

import argparse
import os
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

VAULT_PADRAO = Path("C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3")
SUBPASTA_BACKUPS = Path("09_ARQUIVO") / "BACKUPS"
EXCLUIR_PASTAS = (SUBPASTA_BACKUPS, Path("07_SISTEMA_DADOS") / "locks")


@dataclass
class Resultado:
    arquivo: Path
    arquivos: int
    bytes: int
    apagados: list[Path]


def _incluir(rel: Path) -> bool:
    if rel.name.endswith(".tmp"):
        return False
    return not any(rel == p or p in rel.parents for p in EXCLUIR_PASTAS)


def fazer_backup(vault: Path, agora: datetime, manter: int | None = None) -> Resultado:
    vault = Path(vault)
    if not (vault / "00_SISTEMA").is_dir():
        raise SystemExit(f"Não parece o Vault (falta 00_SISTEMA): {vault}")
    pasta = vault / SUBPASTA_BACKUPS
    pasta.mkdir(parents=True, exist_ok=True)
    final = pasta / f"vault_{agora:%Y-%m-%d_%H%M%S}.zip"
    if final.exists():
        raise SystemExit(f"Já existe um backup com este nome: {final.name}")
    tmp = pasta / f".{final.name}.{os.getpid()}.tmp"
    incluidos = 0
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for p in sorted(vault.rglob("*")):
                rel = p.relative_to(vault)
                if p.is_file() and _incluir(rel):
                    z.write(p, rel.as_posix())
                    incluidos += 1
        with zipfile.ZipFile(tmp) as z:  # conferência: abre e testa cada arquivo
            ruim = z.testzip()
            if ruim is not None:
                raise SystemExit(f"Backup corrompido no arquivo {ruim}. Nada foi salvo.")
            if len(z.namelist()) != incluidos:
                raise SystemExit("Backup incompleto (contagem não bate). Nada foi salvo.")
        os.replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)
    apagados: list[Path] = []
    if manter is not None:
        if manter < 1:
            raise SystemExit("--manter precisa ser 1 ou mais.")
        antigos = sorted(pasta.glob("vault_*.zip"))[:-manter]
        for a in antigos:
            a.unlink()
            apagados.append(a)
    return Resultado(final, incluidos, final.stat().st_size, apagados)


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Backup do Vault em 09_ARQUIVO/BACKUPS/")
    ap.add_argument("--vault", default=str(VAULT_PADRAO))
    ap.add_argument("--manter", type=int, default=None)
    a = ap.parse_args(argv)
    r = fazer_backup(Path(a.vault), datetime.now(), a.manter)
    mb = f"{r.bytes / 1_048_576:.2f}".replace(".", ",")
    print(f"Backup OK: {r.arquivo} | {r.arquivos} arquivos | {mb} MB | conferido")
    for x in r.apagados:
        print(f"Apagado (mais antigo que os {a.manter} mantidos): {x.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
