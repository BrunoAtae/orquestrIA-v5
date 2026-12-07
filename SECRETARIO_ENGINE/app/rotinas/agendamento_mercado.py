"""Rotina (NOTEBOOK) ESQUELETO: agendamento em portais de mercados.

Regras do contrato:
  * SEMPRE proposta nivel 0 (o robo nunca agenda sozinho; `agendar_mercado` nunca sobe de nivel);
  * sem portal definido ainda -> `aviso` "falta configurar o portal do mercado".
Nao ha automacao escrita: cada mercado tem seu site; quando o usuario escolher o primeiro,
cria-se um mapa mapas/mercado_<nome>.yaml e um modulo igual ao hub.py.
"""
from __future__ import annotations

from .base import Contexto, Resultado

ID = "agendamento_mercado"


def executar(ctx: Contexto) -> Resultado:
    portal = ctx.parametros.get("portal")
    det = {"nivel_autonomia_fixo": 0, "tipo_acao": "agendar_mercado", "enviado": False}
    if not portal or str(portal).strip().upper().startswith("A CONFIRMAR"):
        return Resultado.aviso("Falta configurar o portal do mercado (ainda nao sei qual site usar). Nada foi agendado.",
                               detalhes=det)
    return Resultado.aviso(
        f"O portal '{str(portal)[:40]}' esta anotado, mas a automacao desse site ainda nao foi escrita. "
        f"Nada foi agendado; qualquer agendamento futuro sera sempre uma proposta para voce aprovar.",
        detalhes={**det, "portal": str(portal)[:80]})
