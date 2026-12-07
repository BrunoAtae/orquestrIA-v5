"""Rotina diaria (PC): baixar o .zip do Hotmail e subir no hub.

Etapa 1 `buscar_anexo`  -> interface CaixaPostal (PastaLocalCaixa nos testes; OutlookGraphCaixa depois).
Etapa 2 `subir_no_hub`  -> Playwright (app.rotinas.hub). Em ensaio para antes do clique final.
Nao sobe o mesmo zip duas vezes (guarda o hash dos que subiram DE VERDADE).
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from . import hub
from .base import Contexto, Resultado, agora, estado_carregar, estado_salvar, sha256_arquivo
from .caixa import CaixaErro, CaixaPostal, OutlookGraphCaixa, PastaLocalCaixa

ID = "zip_hotmail_hub"
LIMITE_ZIP_MB = 200


def criar_caixa(ctx: Contexto, cfg: dict) -> CaixaPostal:
    tipo = cfg.get("tipo", "pasta_local")
    if tipo == "pasta_local":
        return PastaLocalCaixa(ctx.caminho(cfg.get("pasta", "entrada_rotinas/hotmail_zip")), cfg.get("padrao", "*.zip"))
    if tipo == "outlook_graph":
        if not cfg.get("client_id"):
            raise CaixaErro("Falta o client_id do aplicativo Microsoft no rotinas.yaml (veja docs/rotinas.md).")
        return OutlookGraphCaixa(cfg["client_id"], ctx.raiz / "dados" / "outlook_token_cache.json",
                                 cfg.get("remetente", ""), int(cfg.get("dias", 3)), cfg.get("tenant", "consumers"))
    raise CaixaErro(f"Tipo de caixa desconhecido: {tipo!r} (use pasta_local ou outlook_graph).")


def zip_valido(caminho: Path) -> tuple[bool, str]:
    try:
        if caminho.stat().st_size == 0:
            return False, "arquivo vazio"
        if caminho.stat().st_size > LIMITE_ZIP_MB * 1024 * 1024:
            return False, f"maior que {LIMITE_ZIP_MB} MB"
        if not zipfile.is_zipfile(caminho):
            return False, "nao e um .zip de verdade"
        with zipfile.ZipFile(caminho) as z:
            if z.testzip() is not None:
                return False, "zip corrompido"
            if not z.namelist():
                return False, "zip sem arquivos dentro"
    except Exception as e:
        return False, f"nao consegui abrir ({type(e).__name__})"
    return True, "ok"


def executar(ctx: Contexto) -> Resultado:
    cfg = ctx.parametros.get("caixa", {}) or {}
    # etapa 1: buscar_anexo
    try:
        caixa = criar_caixa(ctx, cfg)
        destino = ctx.pasta_saida / "hotmail_download" / agora(ctx.config).strftime("%Y-%m-%d")
        baixados = caixa.buscar_anexo(destino)
    except CaixaErro as e:
        return Resultado.aviso(str(e), detalhes={"etapa": "buscar_anexo"})
    if not baixados:
        return Resultado.aviso("Nao achei nenhum .zip novo na caixa de entrada hoje. Nada foi enviado ao hub.",
                               detalhes={"etapa": "buscar_anexo", "zips": 0})

    # validar + tirar repetidos
    estado = estado_carregar(ctx, ID)
    ja = set(estado.get("subidos", {}))
    bons, recusados, repetidos = [], [], []
    for z in baixados:
        ok, motivo = zip_valido(z)
        if not ok:
            recusados.append(f"{z.name}: {motivo}")
            continue
        h = sha256_arquivo(z)
        if h in ja:
            repetidos.append(z.name)
            continue
        bons.append((z, h))
    det = {"zips_encontrados": len(baixados), "recusados": recusados, "repetidos": repetidos}
    if not bons:
        motivo = "; ".join(recusados) if recusados else "todos ja tinham sido enviados antes"
        return Resultado.aviso(f"Nenhum .zip para subir ({motivo}).", detalhes=det)

    # etapa 2: subir_no_hub
    res = hub.subir_arquivos(ctx, [z for z, _ in bons], nome_log="zip_hotmail")
    res.detalhes.update(det)
    if res.status == "ok" and not ctx.ensaio and res.detalhes.get("enviado") is True:
        estado.setdefault("subidos", {})
        for z, h in bons:
            estado["subidos"][h] = {"nome": z.name, "quando": agora(ctx.config).isoformat()}
        estado_salvar(ctx, ID, estado)
    if res.status == "ok" and recusados:
        res.status = "aviso"
        res.mensagem += f" Atencao: ignorei {len(recusados)} arquivo(s) invalido(s) ({'; '.join(recusados)[:120]})."
    return res
