"""Configura o Telegram da v3 (o USUÁRIO roda isto: mexer em credencial é P2).

    C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe scripts/configurar_telegram.py

1. Pede o token do bot (digitado sem aparecer na tela) e confere com o Telegram (getMe).
2. Grava TELEGRAM_TOKEN em C:/Users/SeuUsuario/.orquestria/.env (fora do Drive e do Vault).
3. Opcional: copia o seu TELEGRAM_USER_ID do .env da v2 (o número, não o token). Sem ele, o motor
   mostra um código de pareamento e você manda "/start <código>" ao bot.

Recomendação: um bot NOVO só para a v3 (no @BotFather, /newbot). Usar o mesmo bot da v2 com as duas
versões ligadas dá conflito (o Telegram entrega cada mensagem a um só programa).
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "SECRETARIO_ENGINE"))

from app.config import ConfigErro, carregar_config, config_dos_argumentos, ler_env  # noqa: E402
from app.telegram.api import TelegramAPI, TelegramErro  # noqa: E402

ENV_V3 = Path.home() / ".orquestria" / ".env"
ENV_V2 = RAIZ.parent / "OrquestrIA-v2" / "projetos" / "secretario" / ".env"


def gravar_env(caminho: Path, chave: str, valor: str) -> None:
    """Troca (ou acrescenta) só a linha da chave; o resto do arquivo fica como está."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    linhas = caminho.read_text(encoding="utf-8").splitlines() if caminho.exists() else []
    novas, achou = [], False
    for linha in linhas:
        if linha.split("=", 1)[0].strip() == chave:
            novas.append(f"{chave}={valor}")
            achou = True
        else:
            novas.append(linha)
    if not achou:
        novas.append(f"{chave}={valor}")
    caminho.write_text("\n".join(novas) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    # Segunda instalação (PLANTA, seção 14): --config C:/.../config.toml grava o .env DAQUELA instalação e
    # nunca oferece o ID de usuário da v2 (ele é do dono da primeira instalação).
    arquivo, _ = config_dos_argumentos(list(argv if argv is not None else sys.argv[1:]))
    try:
        cfg = carregar_config(arquivo)
    except ConfigErro as e:
        print(f"Configuração inválida: {e}")
        return 2
    env_arq = cfg.env_path
    primeira = env_arq.resolve() == ENV_V3.resolve()
    print("Configurar o Telegram do Secretário v3")
    print(f"Arquivo de segredos: {env_arq}\n")
    atual = ler_env(env_arq)
    if atual.get("TELEGRAM_TOKEN"):
        if input("Já existe um token. Trocar? [s/N] ").strip().lower() != "s":
            print("Nada mudou.")
            return 0
    token = getpass.getpass("Cole o token do bot (não aparece na tela) e aperte Enter: ").strip()
    try:
        info = TelegramAPI(token)._chamar("getMe", {}, timeout=20)
    except (ValueError, TelegramErro) as e:
        print(f"O Telegram não aceitou o token: {e}. Nada foi gravado.")
        return 1
    nome = info.get("username", "?")
    if not primeira and ler_env(ENV_V3).get("TELEGRAM_TOKEN", "") == token:
        print("\nEste é o MESMO bot da primeira instalação. Cada instalação precisa do seu bot "
              "(crie outro no @BotFather). Nada foi gravado.")
        return 1
    v2 = ler_env(ENV_V2).get("TELEGRAM_TOKEN", "")
    if primeira and v2 and v2 == token:
        print("\nATENÇÃO: este é o MESMO bot da v2. Com as duas ligadas, uma vai roubar as mensagens da outra.")
        if input("Gravar mesmo assim? [s/N] ").strip().lower() != "s":
            print("Nada foi gravado.")
            return 1
    gravar_env(env_arq, "TELEGRAM_TOKEN", token)
    print(f"Token conferido e gravado: bot @{nome}.")

    if not atual.get("TELEGRAM_USER_ID"):
        uid = ler_env(ENV_V2).get("TELEGRAM_USER_ID", "") if primeira else ""
        if uid and input(f"Usar o seu ID de usuário da v2 ({uid})? [S/n] ").strip().lower() != "n":
            gravar_env(env_arq, "TELEGRAM_USER_ID", uid)
            print("ID gravado: só você será atendido.")
        else:
            print("Sem ID: ao ligar, o motor mostra um código; mande ao bot  /start <código>.")
    print(f"\nPronto. Ligue o motor e mande /ajuda ao @{nome}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
