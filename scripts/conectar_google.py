"""Conecta o Google (Agenda e Gmail) à v3. O USUÁRIO roda isto (mexer em credencial é P2).

    C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe scripts/conectar_google.py [caminho/credentials.json]

1. Usa o cliente OAuth ("App para computador") do credentials.json; sem arquivo, oferece reaproveitar
   o cliente que a v2 já guardou no cofre do Windows (serviço "secretario").
2. Abre o navegador para você autorizar: Agenda (eventos), Gmail (rascunho/envio e leitura para conferir).
3. Guarda o refresh token no cofre do Windows (serviço "secretario_v3"). Nada vai para o Vault.
4. Confere lendo a sua agenda de hoje.
Aviso (P-01): com o app do Google em modo "Teste", a autorização vence em 7 dias. Para não vencer,
publique o app no Google Cloud ("Em produção"), mesmo sem verificação, só para você.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "SECRETARIO_ENGINE"))

from app.config import ConfigErro, carregar_config, config_dos_argumentos  # noqa: E402
from app.integrations.base import CofreKeyring, IntegracaoErro  # noqa: E402
from app.integrations.calendar import AgendaGoogle  # noqa: E402
from app.integrations.google_auth import GoogleAuth, autorizar  # noqa: E402
from app.utils.time import fuso_horario  # noqa: E402


def _cliente_da_v2() -> str | None:
    try:
        import keyring
        bruto = keyring.get_password("secretario", "google_credentials")
    except Exception:  # noqa: BLE001
        return None
    if not bruto:
        return None
    c = json.loads(bruto)
    return json.dumps({"installed": {"client_id": c["client_id"], "client_secret": c["client_secret"]}})


def main(argv: list[str]) -> int:
    # Segunda instalação (PLANTA, seção 14): --config C:/.../config.toml grava no cofre DAQUELA instalação.
    arquivo, argv = config_dos_argumentos(argv)
    try:
        cfg = carregar_config(arquivo)
    except ConfigErro as e:
        print(f"Configuração inválida: {e}")
        return 2
    print(f"Conectar o Google à v3 (Agenda e Gmail). Cofre: {cfg.cofre}\n")
    if len(argv) > 1:
        cred = Path(argv[1]).read_text(encoding="utf-8")
    else:
        cred = _cliente_da_v2()
        if not cred:
            print("Não achei o cliente da v2. Baixe o credentials.json no Google Cloud (App para computador) "
                  "e rode de novo passando o caminho do arquivo.")
            return 1
        if input("Reaproveitar o cliente OAuth que a v2 já usa? [S/n] ").strip().lower() == "n":
            print("Nada mudou.")
            return 0
    cofre = CofreKeyring(cfg.cofre)
    print("Vou abrir o navegador. Autorize com a sua conta Google e volte aqui.")
    try:
        escopos = autorizar(cofre, cred)
    except IntegracaoErro as e:
        print(f"Não deu certo: {e}")
        return 1
    print("Autorizado. Escopos: " + ", ".join(s.rsplit("/", 1)[-1] for s in escopos))
    fuso = fuso_horario(cfg.dados["fuso"])
    hoje = datetime.now(fuso).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        evs = AgendaGoogle(GoogleAuth(cofre)).eventos(hoje, hoje + timedelta(days=1))
    except IntegracaoErro as e:
        print(f"Conectou, mas a leitura de teste falhou: {e}")
        return 1
    print(f"Conferido: li a sua agenda de hoje ({len(evs)} evento(s)). Pronto.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
