"""Abre o navegador do Secretário para VOCÊ fazer login uma vez em cada site (P-41, 29/11/2026).

    C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe scripts/navegador_login.py [site ...]

- O perfil fica em `~/.orquestria/navegador/perfil` (fora do Drive). É só do Secretário: não mexe no seu Chrome/Edge.
- Você digita as senhas. O Secretário nunca digita senha, nunca paga e nunca aceita termos por você.
- Abre uma aba por site. Faça o login e feche a janela quando terminar: o login fica guardado no perfil.
- Sem argumentos, abre todos os sites da lista. Com argumentos, só os citados (ex.: `mercadolivre shopee`).
"""
from __future__ import annotations

import sys
from pathlib import Path

SITES = {
    "mercadolivre": "https://www.mercadolivre.com.br/",
    "shopee": "https://seller.shopee.com.br/",
    "tiktokshop": "https://seller-br.tiktok.com/",
    # "hub": endereço A CONFIRMAR com o usuário (P-38)
}
PERFIL = Path.home() / ".orquestria" / "navegador" / "perfil"


def main(argv: list[str]) -> int:
    escolhidos = argv or list(SITES)
    desconhecidos = [s for s in escolhidos if s not in SITES]
    if desconhecidos:
        print(f"Não conheço: {', '.join(desconhecidos)}. Sites: {', '.join(SITES)}")
        return 2
    from playwright.sync_api import sync_playwright
    PERFIL.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(PERFIL), headless=False, no_viewport=True)
        primeira = ctx.pages[0] if ctx.pages else ctx.new_page()
        for i, nome in enumerate(escolhidos):
            pagina = primeira if i == 0 else ctx.new_page()
            pagina.goto(SITES[nome], timeout=60000)
        print("Faça o login em cada aba e feche a janela do navegador quando terminar.")
        try:
            ctx.wait_for_event("close", timeout=0)  # espera você fechar a janela
        except Exception:  # noqa: BLE001 - fechar à força também conta como terminar
            pass
    print(f"Pronto. Login guardado em {PERFIL}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
