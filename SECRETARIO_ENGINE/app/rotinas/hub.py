"""Subir arquivos no hub (site com login) com Playwright/Chromium.

* Seletores em mapas/ataehub.yaml (marcados "A CONFIRMAR COM O USUARIO" enquanto desconhecidos).
* Login com a senha do keyring (chave 'ataehub'); sessao (cookies) salva em dados/sessao_ataehub/.
* Em ensaio PARA antes do clique final e tira print.
* Seletor nao achado -> erro claro "o hub mudou de layout, entre manualmente" + print.
* So navega para o dominio de url_base (nao segue links para outros sites).
* API sincrona do Playwright: chame de uma thread (asyncio.to_thread), nunca dentro de um loop.
"""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

import yaml

from .base import Contexto, Resultado, agora, msg_ensaio, pasta_ensaio

PENDENTE = "A CONFIRMAR"


class HubErro(Exception):
    """Erro com mensagem pronta para o usuario."""


class SeletorNaoEncontrado(HubErro):
    pass


def carregar_mapa_hub(ctx: Contexto) -> dict:
    arq = ctx.raiz / "mapas" / "ataehub.yaml"
    if not arq.exists():
        raise HubErro(f"Nao achei o mapa de seletores do hub ({arq}).")
    try:
        mapa = yaml.safe_load(arq.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise HubErro(f"O mapa ataehub.yaml tem erro de escrita: {e}") from e
    for sec in ("login", "upload"):
        if not isinstance(mapa.get(sec), dict):
            raise HubErro(f"O mapa ataehub.yaml esta sem a secao '{sec}'.")
    return mapa


def _pendente(valor) -> bool:
    return not valor or str(valor).strip().upper().startswith(PENDENTE)


def _sel(valor) -> str:
    return ", ".join(valor) if isinstance(valor, (list, tuple)) else str(valor)


def pendencias_do_mapa(mapa: dict, real: bool) -> list[str]:
    """Campos que ainda nao foram confirmados e que esta execucao precisa."""
    precisa = [("login", "url"), ("login", "usuario"), ("login", "senha"), ("login", "botao"),
               ("upload", "url"), ("upload", "input_arquivo")]
    if real:
        precisa += [("upload", "botao_enviar"), ("upload", "confirmacao")]
    else:
        precisa += [("upload", "botao_enviar")]  # em ensaio so confere que o botao existe
    return [f"{s}.{c}" for s, c in precisa if _pendente(mapa.get(s, {}).get(c))]


def _checar_dominio(mapa: dict) -> None:
    base = urlparse(str(mapa.get("url_base", ""))).hostname
    for url in (mapa["login"].get("url"), mapa["upload"].get("url")):
        if urlparse(str(url)).hostname != base:
            raise HubErro(f"Endereco fora do dominio do hub no mapa ({url}); por seguranca nao vou abrir.")


def subir_arquivos(ctx: Contexto, arquivos: list[Path], mapa: Optional[dict] = None,
                   nome_log: str = "hub") -> Resultado:
    """Sobe `arquivos` no hub. Nunca levanta: devolve Resultado."""
    arquivos = [Path(a) for a in arquivos]
    try:
        mapa = mapa or carregar_mapa_hub(ctx)
        faltam = pendencias_do_mapa(mapa, real=not ctx.ensaio)
        if faltam:
            return Resultado.aviso(
                "Ainda nao sei como subir arquivos no hub: faltam confirmar no mapas/ataehub.yaml: "
                + ", ".join(faltam) + ". Nao abri o site.", detalhes={"pendencias": faltam, "enviado": False})
        _checar_dominio(mapa)
        cfg = ctx.config.get("hub", {})
        usuario = cfg.get("usuario") or ctx.segredos("ataehub_usuario")
        senha = ctx.segredos(cfg.get("chave_senha", "ataehub"))
        if not usuario or not senha:
            return Resultado.aviso("Faltam o usuario e/ou a senha do hub (rode configurar-segredos.bat). Nao abri o site.",
                                   detalhes={"enviado": False})
        for a in arquivos:
            if not a.is_file():
                return Resultado.aviso(f"O arquivo {a.name} sumiu antes de subir. Nao enviei nada.", detalhes={"enviado": False})
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            return Resultado.erro("Erro de programacao: o envio ao hub precisa rodar numa thread (asyncio.to_thread).")
        return _fluxo(ctx, mapa, arquivos, usuario, senha, nome_log)
    except HubErro as e:
        return Resultado.erro(str(e), detalhes={"enviado": False})
    except Exception as e:
        return Resultado.erro(f"Nao consegui falar com o hub: {type(e).__name__}: {str(e)[:160]}",
                              detalhes={"enviado": False})


def _pasta_prints(ctx: Contexto) -> Path:
    if ctx.ensaio:
        return pasta_ensaio(ctx)
    p = ctx.pasta_saida / "hub"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _fluxo(ctx: Contexto, mapa: dict, arquivos: list[Path], usuario: str, senha: str, nome_log: str) -> Resultado:
    from playwright.sync_api import Error as PWError
    from playwright.sync_api import TimeoutError as PWTimeout
    from playwright.sync_api import sync_playwright

    timeout_ms = int(float(mapa.get("timeout_s", ctx.config.get("hub", {}).get("timeout_s", 20))) * 1000)
    headless = bool(ctx.config.get("hub", {}).get("headless", True))
    pasta_sessao = ctx.raiz / "dados" / "sessao_ataehub"
    arq_sessao = pasta_sessao / "estado.json"
    stamp = agora(ctx.config).strftime("%H%M%S")
    prints: list[str] = []
    lg, up = mapa["login"], mapa["upload"]

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=headless)
        except PWError as e:
            if "Executable doesn't exist" in str(e) or "playwright install" in str(e):
                raise HubErro("O navegador do robo (Chromium) nao esta instalado. Rode: python -m playwright install chromium") from e
            raise
        try:
            kw = {"storage_state": str(arq_sessao)} if arq_sessao.exists() else {}
            context = browser.new_context(accept_downloads=False, locale="pt-BR", **kw)
            context.set_default_timeout(timeout_ms)
            page = context.new_page()

            def print_tela(nome: str) -> str:
                dest = _pasta_prints(ctx) / f"{nome_log}_{nome}_{stamp}.png"
                try:
                    page.screenshot(path=str(dest), full_page=True)
                except Exception:
                    return ""
                prints.append(str(dest))
                return str(dest)

            def achar(seletor, descricao: str, estado: str = "visible", timeout: int | None = None):
                try:
                    loc = page.locator(_sel(seletor)).first
                    loc.wait_for(state=estado, timeout=timeout or timeout_ms)
                    return loc
                except PWTimeout:
                    p = print_tela("erro")
                    raise SeletorNaoEncontrado(
                        f"O hub mudou de layout (nao achei {descricao}). Entre manualmente no site"
                        + (f"; guardei um print: {Path(p).name}." if p else "."))

            def esta_no_login() -> bool:
                try:
                    page.locator(_sel(lg["usuario"])).first.wait_for(state="visible", timeout=min(timeout_ms, 4000))
                    return True
                except PWTimeout:
                    return False

            page.goto(up["url"], wait_until="domcontentloaded")
            if esta_no_login():
                ctx.log.info("Hub: sessao nao valida, fazendo login")
                achar(lg["usuario"], "o campo de e-mail do login").fill(usuario)
                achar(lg["senha"], "o campo de senha do login").fill(senha)
                achar(lg["botao"], "o botao Entrar").click()
                try:
                    page.wait_for_load_state("networkidle", timeout=timeout_ms)
                except PWTimeout:
                    pass
                page.goto(up["url"], wait_until="domcontentloaded")
                if esta_no_login():
                    print_tela("login_recusado")
                    return Resultado.erro("O hub recusou o login (usuario ou senha). Confira com configurar-segredos.bat. Nada foi enviado.",
                                          prints, detalhes={"enviado": False, "motivo": "login_recusado"})
                pasta_sessao.mkdir(parents=True, exist_ok=True)
                context.storage_state(path=str(arq_sessao))
            campo = achar(up["input_arquivo"], "o campo de enviar arquivo", estado="attached")
            campo.set_input_files([str(a) for a in arquivos])
            botao = achar(up["botao_enviar"], "o botao de enviar")
            nomes = [a.name for a in arquivos]
            if ctx.ensaio:
                print_tela("antes_de_enviar")
                return Resultado.ok(
                    msg_ensaio(f"{len(nomes)} arquivo(s) ({', '.join(nomes)[:120]})", "o hub")
                    + ". Parei antes do clique em Enviar; veja o print.",
                    prints, enviado=False, nomes=nomes)
            botao.click()
            try:
                achar(up["confirmacao"], "a confirmacao de envio (nao sei se deu certo)")
            except SeletorNaoEncontrado as e:
                return Resultado.erro(f"{e} Confira no hub se o arquivo subiu antes de tentar de novo.", prints,
                                      enviado="desconhecido")
            print_tela("depois_de_enviar")
            context.storage_state(path=str(arq_sessao))
            return Resultado.ok(f"{len(nomes)} arquivo(s) enviado(s) ao hub.", prints, enviado=True, nomes=nomes)
        except SeletorNaoEncontrado as e:
            return Resultado.erro(str(e), prints, enviado=False, motivo="seletor_nao_encontrado")
        except PWError as e:
            print_tela("falha")
            return Resultado.erro(f"Nao consegui abrir/usar o hub ({str(e).splitlines()[0][:140]}). Nada foi enviado.",
                                  prints, enviado=False)
        finally:
            browser.close()
