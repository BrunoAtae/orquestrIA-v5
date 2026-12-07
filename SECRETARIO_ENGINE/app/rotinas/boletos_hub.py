"""Rotina (NOTEBOOK): boletos (PDF) da pasta -> hub (Playwright, modulo hub.py).

Valida que cada arquivo e PDF de verdade, nao repete boleto ja enviado (hash) e, em ensaio,
para antes do clique final com print.
"""
from __future__ import annotations

from pathlib import Path

from . import hub
from .base import Contexto, Resultado, agora, estado_carregar, estado_salvar, sha256_arquivo

ID = "boletos_hub"
LIMITE_MB = 25


def pdf_valido(f: Path) -> tuple[bool, str]:
    try:
        tam = f.stat().st_size
        if tam == 0:
            return False, "arquivo vazio"
        if tam > LIMITE_MB * 1024 * 1024:
            return False, f"maior que {LIMITE_MB} MB"
        with open(f, "rb") as fh:
            if not fh.read(5).startswith(b"%PDF"):
                return False, "nao e um PDF de verdade"
    except OSError as e:
        return False, f"nao consegui abrir ({type(e).__name__})"
    return True, "ok"


def executar(ctx: Contexto) -> Resultado:
    p = ctx.parametros
    pasta = ctx.caminho(p.get("pasta_boletos", "entrada_rotinas/boletos"))
    if not pasta.is_dir():
        return Resultado.aviso(f"A pasta de boletos nao existe: {pasta}. Nada foi enviado.")
    candidatos = sorted(f for f in pasta.glob(str(p.get("padrao", "*.pdf"))) if f.is_file() and not f.name.startswith("~$"))
    if not candidatos:
        return Resultado.aviso("Nao tem boleto novo na pasta. Nada foi enviado.", detalhes={"boletos": 0})
    estado = estado_carregar(ctx, ID)
    ja = set(estado.get("enviados", {}))
    bons, recusados, repetidos = [], [], []
    for f in candidatos:
        ok, motivo = pdf_valido(f)
        if not ok:
            recusados.append(f"{f.name}: {motivo}")
            continue
        h = sha256_arquivo(f)
        if h in ja:
            repetidos.append(f.name)
        else:
            bons.append((f, h))
    det = {"encontrados": len(candidatos), "recusados": recusados, "repetidos": repetidos}
    if not bons:
        motivo = "; ".join(recusados) if recusados else "todos ja tinham sido enviados"
        return Resultado.aviso(f"Nenhum boleto para subir ({motivo}).", detalhes=det)
    res = hub.subir_arquivos(ctx, [f for f, _ in bons], nome_log="boletos")
    res.detalhes.update(det)
    if res.status == "ok" and not ctx.ensaio and res.detalhes.get("enviado") is True:
        estado.setdefault("enviados", {})
        for f, h in bons:
            estado["enviados"][h] = {"nome": f.name, "quando": agora(ctx.config).isoformat()}
        estado_salvar(ctx, ID, estado)
    if res.status == "ok" and recusados:
        res.status = "aviso"
        res.mensagem += f" Atencao: ignorei {len(recusados)} arquivo(s) que nao sao PDF/validos ({'; '.join(recusados)[:120]})."
    return res
