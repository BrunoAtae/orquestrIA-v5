"""F7: a Agenda e o Gmail de UM usuário, na nuvem. Mesmas classes do PC (AgendaGoogle, Gmail), outro cofre."""
from __future__ import annotations

from app.integrations.base import Http
from app.integrations.calendar import AgendaGoogle
from app.integrations.gmail import Gmail
from app.integrations.google_auth import GoogleAuth
from app.integrations.nuvem_comum import desligada


def google_do_usuario(conector, dono: str, espaco: str, fuso_nome: str = "America/Sao_Paulo"):
    """(AgendaGoogle, Gmail) com o refresh token do cofre DESTE dono e o cliente OAuth das variáveis do servidor."""
    if conector is None or not conector.ligado("google"):
        raise desligada("google")
    fabrica = getattr(conector, "google_do_usuario", None)
    if callable(fabrica):   # modo demo (app/demo/google.py): conta de exemplo, sem OAuth e sem rede
        return fabrica(dono, espaco, fuso_nome)
    auth = GoogleAuth(conector.cofre(dono, espaco, "google"), cliente=conector.cliente_oauth("google"))
    auth.http = Http(conector.http.transporte, segredos=auth._segredos)   # mesma rede do servidor, segredos mascarados
    return AgendaGoogle(auth, fuso_nome=fuso_nome), Gmail(auth)


__all__ = ["google_do_usuario"]
