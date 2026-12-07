"""Envio de e-mail (SMTP configuravel) com modo ensaio (.eml em saida/ensaio/DATA/).

Os DESTINATARIOS so vem do rotinas.yaml (nunca do conteudo de PDF/e-mail/zip).
"""
from __future__ import annotations

import mimetypes
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path
from typing import Iterable

from .base import Contexto, Resultado, nome_seguro, pasta_ensaio, msg_ensaio

_RE_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
LIMITE_ANEXOS_MB = 20


def normalizar_destinatarios(valor) -> list[str]:
    if not valor:
        return []
    if isinstance(valor, str):
        valor = [v for v in re.split(r"[;,\s]+", valor) if v]
    return [str(v).strip() for v in valor if str(v).strip()]


def destinatarios_validos(lista: Iterable[str]) -> tuple[list[str], list[str]]:
    ok, ruins = [], []
    for d in lista:
        (ok if _RE_EMAIL.match(d) else ruins).append(d)
    return ok, ruins


def montar_mensagem(remetente: str, destinatarios: list[str], assunto: str, corpo: str,
                    anexos: Iterable[Path] = ()) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = remetente
    msg["To"] = ", ".join(destinatarios)
    msg["Subject"] = " ".join(assunto.split())  # sem quebras de linha (anti injecao de cabecalho)
    msg["Date"] = formatdate(localtime=True)
    msg.set_content(corpo)
    for a in anexos:
        a = Path(a)
        tipo, _ = mimetypes.guess_type(a.name)
        maior, menor = (tipo or "application/octet-stream").split("/", 1)
        msg.add_attachment(a.read_bytes(), maintype=maior, subtype=menor, filename=a.name)
    return msg


def tamanho_anexos_mb(anexos: Iterable[Path]) -> float:
    return sum(Path(a).stat().st_size for a in anexos) / (1024 * 1024)


def enviar_ou_ensaio(ctx: Contexto, destinatarios: list[str], assunto: str, corpo: str,
                     anexos: Iterable[Path], descricao_curta: str, nome_eml: str,
                     arquivos_extra: Iterable[str] = ()) -> Resultado:
    """Em ensaio grava o .eml e devolve 'ok' com a frase de ensaio.
    Em modo real envia por SMTP. Qualquer problema de configuracao vira 'aviso' claro."""
    anexos = [Path(a) for a in anexos]
    cfg = ctx.config.get("email", {})
    dest_ok, dest_ruins = destinatarios_validos(destinatarios)
    if dest_ruins or not dest_ok:
        return Resultado.aviso(
            "Nao enviei: faltam destinatarios validos no rotinas.yaml"
            + (f" (invalidos: {', '.join(dest_ruins)})." if dest_ruins else "."),
            detalhes={"enviado": False})
    if tamanho_anexos_mb(anexos) > LIMITE_ANEXOS_MB:
        return Resultado.aviso(f"Nao enviei: os anexos passam de {LIMITE_ANEXOS_MB} MB (limite comum de e-mail).",
                               detalhes={"enviado": False})
    remetente = cfg.get("remetente") or cfg.get("usuario") or "secretario@ensaio.local"
    msg = montar_mensagem(remetente, dest_ok, assunto, corpo, anexos)
    para = ", ".join(dest_ok)

    if ctx.ensaio:
        eml = pasta_ensaio(ctx) / (nome_seguro(nome_eml) + ".eml")
        eml.write_bytes(bytes(msg))
        return Resultado.ok(msg_ensaio(descricao_curta, para) + f" (salvei {eml.name}).",
                            [str(eml), *arquivos_extra],
                            enviado=False, destinatarios=dest_ok, eml=str(eml),
                            anexos=[a.name for a in anexos])

    # ---- modo real ----
    if not cfg.get("smtp_host") or not cfg.get("usuario"):
        return Resultado.aviso("Nao enviei: o e-mail (SMTP) ainda nao esta configurado no rotinas.yaml.",
                               detalhes={"enviado": False})
    senha = ctx.segredos(cfg.get("chave_senha", "email_smtp"))
    if not senha:
        return Resultado.aviso("Nao enviei: falta a senha do e-mail (rode configurar-segredos.bat).",
                               detalhes={"enviado": False})
    try:
        porta = int(cfg.get("smtp_porta", 587))
        seg = cfg.get("seguranca", "starttls")
        timeout = int(cfg.get("timeout_s", 30))
        if seg == "ssl":
            srv = smtplib.SMTP_SSL(cfg["smtp_host"], porta, timeout=timeout, context=ssl.create_default_context())
        else:
            srv = smtplib.SMTP(cfg["smtp_host"], porta, timeout=timeout)
        with srv:
            if seg == "starttls":
                srv.starttls(context=ssl.create_default_context())
            srv.login(cfg["usuario"], senha)
            srv.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        return Resultado.erro("O servidor de e-mail recusou o login (usuario/senha de app). Nada foi enviado.",
                              detalhes={"enviado": False})
    except Exception as e:
        return Resultado.erro(f"Nao consegui enviar o e-mail ({type(e).__name__}). Nada foi enviado.",
                              detalhes={"enviado": False})
    return Resultado.ok(f"E-mail enviado para {para}.", list(arquivos_extra),
                        enviado=True, destinatarios=dest_ok, anexos=[a.name for a in anexos])
