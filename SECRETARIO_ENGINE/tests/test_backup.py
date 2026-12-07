"""Backup do Vault (scripts/backup_vault.py): conteúdo certo, exclusões, conferência, nada apagado por padrão."""
import importlib.util
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "backup_vault.py"
_spec = importlib.util.spec_from_file_location("backup_vault", _SCRIPT)
backup = importlib.util.module_from_spec(_spec)
sys.modules["backup_vault"] = backup  # dataclass precisa do módulo registrado
_spec.loader.exec_module(backup)


def _vault(tmp_path: Path) -> Path:
    v = tmp_path / "vault"
    for rel, txt in [("00_SISTEMA/CLAUDE.md", "a"), ("02_PROJETOS/x/RESUMO_ATUAL.md", "b"),
                     ("07_SISTEMA_DADOS/requests/REQ-20261124-0001.json", "{}"),
                     ("07_SISTEMA_DADOS/locks/motor.lock", "1"),
                     ("07_SISTEMA_DADOS/requests/.x.tmp", ""),
                     ("09_ARQUIVO/BACKUPS/vault_2026-01-01_000000.zip", "velho")]:
        p = v / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
    return v


def test_backup_inclui_o_certo_e_exclui_travas_tmp_e_backups(tmp_path):
    v = _vault(tmp_path)
    r = backup.fazer_backup(v, datetime(2026, 11, 24, 22, 0, 0))
    assert r.arquivo.name == "vault_2026-11-24_220000.zip"
    with zipfile.ZipFile(r.arquivo) as z:
        nomes = set(z.namelist())
    assert nomes == {"00_SISTEMA/CLAUDE.md", "02_PROJETOS/x/RESUMO_ATUAL.md",
                     "07_SISTEMA_DADOS/requests/REQ-20261124-0001.json"}
    assert r.arquivos == 3 and r.apagados == []
    assert (v / "09_ARQUIVO/BACKUPS/vault_2026-01-01_000000.zip").exists()  # nada apagado por padrão
    assert not list((v / "09_ARQUIVO/BACKUPS").glob("*.tmp"))


def test_manter_apaga_so_os_mais_antigos(tmp_path):
    v = _vault(tmp_path)
    backup.fazer_backup(v, datetime(2026, 11, 24, 22, 0, 0))
    r = backup.fazer_backup(v, datetime(2026, 11, 24, 23, 0, 0), manter=2)
    restantes = sorted(p.name for p in (v / "09_ARQUIVO/BACKUPS").glob("vault_*.zip"))
    assert restantes == ["vault_2026-11-24_220000.zip", "vault_2026-11-24_230000.zip"]
    assert [p.name for p in r.apagados] == ["vault_2026-01-01_000000.zip"]


def test_recusa_pasta_que_nao_e_vault(tmp_path):
    with pytest.raises(SystemExit, match="Não parece o Vault"):
        backup.fazer_backup(tmp_path, datetime(2026, 11, 24))
