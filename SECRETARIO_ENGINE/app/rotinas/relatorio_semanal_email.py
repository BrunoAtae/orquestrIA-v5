"""Rotina semanal (NOTEBOOK): arquivos da pasta de origem -> .zip -> e-mail.

Pega os arquivos modificados nos ultimos `janela_dias` (padrao 7). Destinatarios so do
rotinas.yaml. Em ensaio grava o .eml (com o zip anexado) em saida/ensaio/AAAA-MM-DD/.
"""
from __future__ import annotations

import time
import zipfile
from pathlib import Path

from . import email_util
from .base import (Contexto, Resultado, agora, detectar_injecao, estado_carregar, estado_salvar,
                   pasta_ensaio)

ID = "relatorio_semanal_email"
MAX_LEITURA_INJECAO = 200_000
EXT_TEXTO = {".txt", ".csv", ".md", ".json"}


def listar_arquivos(pasta: Path, padrao: str, janela_dias: int) -> list[Path]:
    corte = time.time() - janela_dias * 86400
    saida = []
    for f in sorted(pasta.glob(padrao)):
        if not f.is_file() or f.name.startswith(("~$", ".")) or f.suffix.lower() in (".tmp", ".part"):
            continue
        if f.stat().st_mtime >= corte:
            saida.append(f)
    return saida


def executar(ctx: Contexto) -> Resultado:
    p = ctx.parametros
    pasta = ctx.caminho(p.get("pasta_origem", "entrada_rotinas/semanal"))
    if not pasta.is_dir():
        return Resultado.aviso(f"A pasta dos relatorios semanais nao existe: {pasta}. Nao enviei nada.")
    try:
        janela = int(p.get("janela_dias", 7))
    except (TypeError, ValueError):
        return Resultado.aviso("janela_dias precisa ser um numero (ex.: 7).")
    arquivos = listar_arquivos(pasta, str(p.get("padrao", "*")), max(1, min(janela, 60)))
    if not arquivos:
        return Resultado.aviso(f"Nao tem arquivo novo (ultimos {janela} dias) em {pasta}. Nao enviei nada.",
                               detalhes={"arquivos": 0})

    hoje = agora(ctx.config)
    semana = f"{hoje.isocalendar().year}-S{hoje.isocalendar().week:02d}"
    estado = estado_carregar(ctx, ID)
    if not ctx.ensaio and estado.get("enviados", {}).get(semana) and not p.get("reenviar"):
        return Resultado.aviso(f"O relatorio da semana {semana} ja foi enviado. Para reenviar, peca 'reenviar'.")

    suspeitas = []
    for f in arquivos:
        if f.suffix.lower() in EXT_TEXTO:
            try:
                txt = f.read_bytes()[:MAX_LEITURA_INJECAO].decode("utf-8", errors="ignore")
            except OSError:
                continue
            suspeitas += [f"{f.name}: \"{s}\"" for s in detectar_injecao(txt)]

    pasta_dest = pasta_ensaio(ctx) if ctx.ensaio else (ctx.pasta_saida / "semanal")
    pasta_dest.mkdir(parents=True, exist_ok=True)
    zip_path = pasta_dest / f"relatorio_semanal_{hoje.strftime('%Y-%m-%d')}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in arquivos:
            z.write(f, arcname=f.name)

    dests = email_util.normalizar_destinatarios(p.get("destinatarios"))
    corpo = ("Segue o pacote semanal com os arquivos abaixo:\n\n" + "\n".join(f"- {f.name}" for f in arquivos)
             + "\n\nEnviado automaticamente pelo secretario.")
    res = email_util.enviar_ou_ensaio(
        ctx, dests, str(p.get("assunto", "Relatorios da semana {semana}")).replace("{semana}", semana), corpo, [zip_path],
        f"o zip semanal ({len(arquivos)} arquivo(s))", f"relatorio_semanal_{hoje.strftime('%Y-%m-%d')}",
        arquivos_extra=[str(zip_path)])
    res.detalhes.update({"arquivos_no_zip": [f.name for f in arquivos], "zip": str(zip_path), "semana": semana})
    if suspeitas:
        res.detalhes["suspeitas_injecao"] = suspeitas
        ctx.log.warning("Texto suspeito (so dado) em %s", suspeitas)
        if res.status == "ok":
            res.status = "aviso"
            res.mensagem += " Atencao: achei texto estranho (parece dar ordens) em " + "; ".join(suspeitas)[:150] + "; tratei so como dado."
    if res.status in ("ok", "aviso") and res.detalhes.get("enviado") is True and not ctx.ensaio:
        estado.setdefault("enviados", {})[semana] = hoje.isoformat()
        estado_salvar(ctx, ID, estado)
    return res
