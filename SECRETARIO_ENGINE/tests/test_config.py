"""Configuração: padrões, config.toml, .env fora do Vault, sem segredo no config."""
from pathlib import Path

import pytest

from app.config import ConfigErro, carregar_config, ler_env


def _toml(tmp_path: Path, texto: str) -> Path:
    arq = tmp_path / "config.toml"
    arq.write_text(texto, encoding="utf-8")
    return arq


def test_padroes_sem_arquivo(tmp_path):
    cfg = carregar_config(arquivo=tmp_path / "nao_existe.toml")
    assert cfg.fuso_nome == "America/Sao_Paulo"
    assert cfg.vault == Path("C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3")
    assert cfg.pasta_estado == cfg.vault / "07_SISTEMA_DADOS"
    assert cfg.env_path == Path.home() / ".orquestria" / ".env"
    assert cfg.pasta_logs == Path.home() / ".orquestria" / "logs"


def test_le_toml_e_aceita_barra_invertida_entre_aspas_simples(tmp_path):
    vault = tmp_path / "vault"
    privada = tmp_path / "privada"
    arq = _toml(tmp_path, f"vault = '{vault}'\npasta_privada = '{privada}'\n")
    cfg = carregar_config(arquivo=arq)
    assert cfg.vault == vault
    assert cfg.env_path == privada / ".env"


def test_chave_desconhecida_e_erro(tmp_path):
    arq = _toml(tmp_path, "vautl = 'x'\n")
    with pytest.raises(ConfigErro, match="vautl"):
        carregar_config(arquivo=arq)


def test_segredo_no_config_e_recusado(tmp_path):
    arq = _toml(tmp_path, "telegram_token = '123'\n")
    with pytest.raises(ConfigErro, match=".env"):
        carregar_config(arquivo=arq)


def test_toml_quebrado_vira_mensagem_em_portugues(tmp_path):
    arq = _toml(tmp_path, "vault = \n")
    with pytest.raises(ConfigErro, match="erro de escrita"):
        carregar_config(arquivo=arq)


def test_env_dentro_do_vault_e_recusado(tmp_path):
    vault = tmp_path / "vault"
    arq = _toml(tmp_path, f"vault = '{vault}'\npasta_privada = '{vault / 'segredos'}'\n")
    with pytest.raises(ConfigErro, match="Vault"):
        carregar_config(arquivo=arq)


def test_sobrescrever_para_testes(tmp_path):
    cfg = carregar_config(arquivo=tmp_path / "x.toml",
                          sobrescrever={"vault": str(tmp_path / "v"), "pasta_privada": str(tmp_path / "p")})
    assert cfg.pasta_estado == tmp_path / "v" / "07_SISTEMA_DADOS"


def test_ler_env(tmp_path):
    env = tmp_path / ".env"
    env.write_text("# comentário\nTELEGRAM_TOKEN='abc'\nVAZIA=\nsem_igual\n", encoding="utf-8")
    assert ler_env(env) == {"TELEGRAM_TOKEN": "abc", "VAZIA": ""}
    assert ler_env(tmp_path / "nao_existe") == {}
