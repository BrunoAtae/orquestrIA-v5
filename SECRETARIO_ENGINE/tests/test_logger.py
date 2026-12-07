"""Log: segredo nunca vai para o arquivo, nem dentro de erro (traceback)."""
import logging

from app.utils.logger import configurar_logs, mascarar

TOKEN = "1234567890:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsawQ"


def test_mascarar_token_telegram_mesmo_sem_informar():
    assert TOKEN not in mascarar(f"url https://api.telegram.org/bot{TOKEN}/getMe")


def test_mascarar_segredo_informado():
    assert mascarar("senha=abc123xyz", segredos=["abc123xyz"]) == "senha=***"


def test_segredo_vazio_nao_apaga_texto():
    assert mascarar("nada aqui", segredos=["", None]) == "nada aqui"


def test_arquivo_de_log_nao_guarda_segredo(tmp_path):
    log = configurar_logs(tmp_path, segredos=["minha-chave-secreta"], nome="teste_log_1")
    log.info("token %s e chave %s", TOKEN, "minha-chave-secreta")
    try:
        raise RuntimeError(f"falhou com {TOKEN}")
    except RuntimeError:
        log.exception("erro")
    for h in log.handlers:
        h.flush()
    texto = (tmp_path / "secretario.log").read_text(encoding="utf-8")
    assert "minha-chave-secreta" not in texto
    assert TOKEN not in texto
    assert "***" in texto
    assert "RuntimeError" in texto


def test_configurar_duas_vezes_nao_duplica_linhas(tmp_path):
    configurar_logs(tmp_path, nome="teste_log_2")
    log = configurar_logs(tmp_path, nome="teste_log_2")
    log.info("uma vez")
    for h in log.handlers:
        h.flush()
    texto = (tmp_path / "secretario.log").read_text(encoding="utf-8")
    assert texto.count("uma vez") == 1
    assert sum(isinstance(h, logging.FileHandler) for h in log.handlers) == 1
