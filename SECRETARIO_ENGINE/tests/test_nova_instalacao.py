"""Instalador da segunda instalação (scripts/nova_instalacao.py, PLANTA seção 14). Só pastas temporárias."""
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import nova_instalacao as ni  # noqa: E402
from app.config import carregar_config  # noqa: E402


def _criar(tmp_path, **extra):
    args = dict(pessoa="Ana", nome="casa", vault=tmp_path / "Biblioteca_casa", privada=tmp_path / "privada_casa",
                cofre="secretario_casa", porta=8766, resumo="07:00", hoje=date(2026, 11, 29))
    args.update(extra)
    return ni.criar(**args)


def test_cria_biblioteca_limpa_e_config_sem_pc(tmp_path):
    config = _criar(tmp_path)
    cfg = carregar_config(config)
    assert cfg.vault == tmp_path / "Biblioteca_casa" and cfg.pasta_privada == tmp_path / "privada_casa"
    assert cfg.cofre == "secretario_casa" and cfg.acesso_ao_pc is False and cfg.p2_autoaprovado is False
    assert cfg.dados["painel_porta"] == 8766 and cfg.resumo_manha_hora == "07:00"
    textos = {p.relative_to(cfg.vault).as_posix(): p.read_text(encoding="utf-8") for p in cfg.vault.rglob("*.md")}
    assert "00_SISTEMA/CLAUDE.md" in textos and "01_MEMORIA/COMO_EU_FALO.md" in textos
    assert "Secretário de Ana" in textos["00_SISTEMA/CLAUDE.md"]
    for nome, t in textos.items():
        assert "{{" not in t, nome
        assert "atualizado: 2026-11-29" in t, nome
        for proibido in ("Vitale", "Brisa", "Alex", "Renata", "SeuUsuario", "OrquestrIA-v2", "empresa-a-", "empresa-b-"):
            assert proibido not in t, (nome, proibido)
    assert (cfg.vault / "07_SISTEMA_DADOS" / "requests").is_dir()


def test_modelo_nao_tem_dado_da_primeira_instalacao():
    for p in ni.MODELO.rglob("*"):
        if p.is_file():
            t = p.read_text(encoding="utf-8")
            for proibido in ("Vitale", "Brisa", "Alex", "Renata", "SeuUsuario", "@", "senha:"):
                assert proibido not in t, (p.name, proibido)


def test_recusa_pasta_com_conteudo(tmp_path):
    (tmp_path / "Biblioteca_casa").mkdir()
    (tmp_path / "Biblioteca_casa" / "nota.md").write_text("minha", encoding="utf-8")
    with pytest.raises(ValueError, match="não está vazia"):
        _criar(tmp_path)
    assert (tmp_path / "Biblioteca_casa" / "nota.md").read_text(encoding="utf-8") == "minha"
    assert not (tmp_path / "privada_casa").exists()


def test_recusa_cofre_e_pastas_da_primeira_instalacao(tmp_path):
    principal = carregar_config(ni.RAIZ / "SECRETARIO_ENGINE" / "config.toml")
    with pytest.raises(ValueError, match="cofre"):
        _criar(tmp_path, cofre=principal.cofre)
    with pytest.raises(ValueError, match="diferentes"):
        _criar(tmp_path, vault=principal.vault)
    with pytest.raises(ValueError, match="diferentes"):
        _criar(tmp_path, privada=principal.pasta_privada)


def test_recusa_sem_nome(tmp_path):
    with pytest.raises(ValueError, match="nome da pessoa"):
        _criar(tmp_path, pessoa="  ")
