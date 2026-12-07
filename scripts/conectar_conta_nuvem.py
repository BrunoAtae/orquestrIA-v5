"""Conecta a SUA conta Google (ou Spotify) no servidor do Railway, pelo PC, enquanto o app não tem a tela "Conexões".

Como usar (Prompt de Comando, na pasta onde está este arquivo):
    python conectar_conta_nuvem.py google      (liga a sua conta Google)
    python conectar_conta_nuvem.py spotify     (liga a sua conta Spotify)
    python conectar_conta_nuvem.py conversar   (conversa com o Secretário, como no app)

O programa pergunta o endereço do servidor, o endereço e a chave PÚBLICA do Supabase, e o seu e-mail e senha
(a mesma do app). A senha vai só para o Supabase, não aparece na tela e não fica guardada.
Depois ele abre o navegador: escolha a conta, permita, e volte aqui.

Só usa o que já vem com o Python (não precisa instalar nada).
"""
from __future__ import annotations

import getpass
import json
import sys
import time
import urllib.error
import urllib.request
import webbrowser

PROVEDORES = {"google": "Google", "spotify": "Spotify"}


def pedir_web(metodo: str, url: str, cab: dict, corpo: bytes | None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def limpar_endereco(url: str, sufixos: tuple[str, ...] = ()) -> str:
    limpo = (url or "").strip().rstrip("/")
    for s in sufixos:
        if limpo.endswith(s):
            limpo = limpo[: -len(s)].rstrip("/")
    if limpo and not limpo.startswith("http"):
        limpo = "https://" + limpo
    return limpo


def _json(dados: bytes) -> dict:
    try:
        x = json.loads(dados or b"{}")
        return x if isinstance(x, (dict, list)) else {}
    except ValueError:
        return {}


class Falha(Exception):
    pass


def entrar(pedir, supabase: str, chave_publica: str, email: str, senha: str) -> str:
    url = limpar_endereco(supabase, ("/rest/v1", "/auth/v1")) + "/auth/v1/token?grant_type=password"
    st, corpo = pedir("POST", url, {"apikey": chave_publica, "Content-Type": "application/json"},
                      json.dumps({"email": email.strip(), "password": senha}).encode())
    if st == 200 and _json(corpo).get("access_token"):
        return _json(corpo)["access_token"]
    if st in (400, 401) and b"invalid" in corpo.lower() and b"api" not in corpo.lower():
        raise Falha("E-mail ou senha errados (os mesmos do app).")
    if st in (401, 403):
        raise Falha("O Supabase recusou a chave pública. Confira se colou a chave anon/publishable certa.")
    raise Falha(f"O Supabase respondeu {st}. Confira o endereço do Supabase.")


def pedir_link(pedir, servidor: str, token: str, provedor: str) -> str:
    st, corpo = pedir("POST", f"{servidor}/v1/integracoes/{provedor}/conectar",
                      {"Authorization": f"Bearer {token}"}, b"")
    dados = _json(corpo)
    if st == 200 and dados.get("url"):
        return dados["url"]
    if st == 404:
        raise Falha("O servidor não tem a rota de conexões. Confira o endereço do servidor (o do Railway).")
    raise Falha(dados.get("erro") or f"O servidor respondeu {st}.")


def conexoes(pedir, servidor: str, token: str) -> list[dict]:
    st, corpo = pedir("GET", f"{servidor}/v1/integracoes", {"Authorization": f"Bearer {token}"}, None)
    if st != 200:
        raise Falha(_json(corpo).get("erro") or f"O servidor respondeu {st}.")
    return list(_json(corpo) or [])


FINAIS = {"completed", "failed", "interrupted"}


def esperar_resposta(pedir, servidor: str, token: str, request_id: str, dormir=time.sleep,
                     voltas: int = 60) -> dict:
    """Acompanha o pedido até terminar ou pedir o seu OK (uns 2 minutos no máximo)."""
    dados: dict = {}
    for _ in range(voltas):
        st, corpo = pedir("GET", f"{servidor}/v1/pedidos/{request_id}", {"Authorization": f"Bearer {token}"}, None)
        dados = _json(corpo) if st == 200 else {}
        if dados.get("status") in FINAIS or dados.get("precisa_ok"):
            return dados
        dormir(2)
    return dados


def conversar(pedir, servidor: str, token: str, perguntar, mostrar, dormir=time.sleep) -> int:
    cab = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    mostrar("\nPronto. Escreva para o Secretário (ex.: o que tenho amanhã?). Para sair, aperte Enter vazio.")
    while True:
        texto = perguntar("\nVocê: ").strip()
        if not texto:
            return 0
        st, corpo = pedir("POST", f"{servidor}/v1/mensagens", cab, json.dumps({"texto": texto}).encode())
        if st != 202:
            mostrar("Não deu certo: " + (_json(corpo).get("erro") or f"o servidor respondeu {st}."))
            continue
        rid = _json(corpo)["request_id"]
        dados = esperar_resposta(pedir, servidor, token, rid, dormir)
        while dados.get("precisa_ok"):
            sim = perguntar(f"Secretário: preciso do seu OK ({dados.get('motivo_ok') or 'confirmar'}). "
                            "Pode? (s/n): ").strip().lower().startswith("s")
            acao = "aprovar" if sim else "recusar"
            pedir("POST", f"{servidor}/v1/pedidos/{rid}/{acao}", cab, b"{}")
            dados = esperar_resposta(pedir, servidor, token, rid, dormir)
        resposta = dados.get("resultado") or dados.get("erro")
        if not resposta:
            resposta = "ainda trabalhando nisso; confira depois." if dados else "não consegui ler a resposta."
        mostrar("Secretário: " + resposta)


def principal(argv: list[str], pedir=pedir_web, perguntar=input, senha_oculta=getpass.getpass,
              abrir=webbrowser.open, mostrar=print, dormir=time.sleep) -> int:
    provedor = (argv[1] if len(argv) > 1 else "google").strip().lower()
    if provedor not in PROVEDORES and provedor != "conversar":
        mostrar("Use: python conectar_conta_nuvem.py google   (ou spotify, ou conversar)")
        return 2
    nome = PROVEDORES.get(provedor, "")
    try:
        servidor = limpar_endereco(perguntar("Endereço do servidor (o do Railway, ex.: https://xxx.up.railway.app): "),
                                   ("/vivo", "/v1"))
        supabase = perguntar("Endereço do Supabase (https://xxxx.supabase.co): ")
        chave = perguntar("Chave PÚBLICA do Supabase (anon/publishable, NÃO a secreta): ").strip()
        email = perguntar("Seu e-mail (o do app): ")
        senha = senha_oculta("Sua senha (não aparece enquanto digita): ")
        token = entrar(pedir, supabase, chave, email, senha)
        if provedor == "conversar":
            return conversar(pedir, servidor, token, perguntar, mostrar, dormir)
        link = pedir_link(pedir, servidor, token, provedor)
        mostrar(f"\nAbrindo o navegador. Escolha a sua conta {nome} e permita.")
        mostrar("Se o navegador não abrir, copie este link e cole nele:\n" + link + "\n")
        abrir(link)
        perguntar(f"Quando aparecer \"Pronto! Sua conta {nome} está conectada.\", aperte Enter aqui...")
        lista = [x for x in conexoes(pedir, servidor, token) if x.get("provedor") == provedor]
    except Falha as e:
        mostrar(f"\nNão deu certo: {e}")
        return 1
    except (urllib.error.URLError, OSError) as e:
        mostrar(f"\nNão consegui falar com o endereço digitado ({e.__class__.__name__}). Confira e tente de novo.")
        return 1
    if lista and lista[0].get("situacao", "ok") == "ok":
        conta = lista[0].get("conta_exibicao") or ""
        mostrar(f"\nConectado! {nome}: {conta}".rstrip())
        return 0
    mostrar(f"\nO servidor ainda não mostra o {nome} conectado. Se o navegador mostrou erro, mande o print.")
    return 1


if __name__ == "__main__":
    sys.exit(principal(sys.argv))
