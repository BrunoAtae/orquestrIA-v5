"""O dia de uma pessoa, lido da tabela `pedidos` (só o Python lê; nada aqui chama IA).

Cada mensagem do app é um pedido `conversa_nuvem` (payload `texto`, resultado `resposta`, `tipo`, `nivel` e,
quando virou ação, `pedido` = o pedido filho). O filho diz qual ação foi feita (tipo e payload).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from app.memory.rag.fatiador import tem_segredo

log = logging.getLogger("secretario.aprendizado")

TIPO_CONVERSA = "conversa_nuvem"
TIPO_EXECUCAO = "maestro_executar"
FINAIS = ("completed", "failed")
LIMITE_PEDIDOS = 2000


@dataclass(frozen=True)
class Troca:
    quando: str
    texto: str
    resposta: str = ""
    tipo: str = ""              # pedido | ver | pergunta | nao_entendi | falhou | ...
    nivel: str = ""             # regras | preset | haiku | maestro ("" = pedido antigo, sem a marca)
    acao: str = ""              # task_type do pedido filho, quando virou ação
    payload: dict[str, Any] = field(default_factory=dict)


def _utc(d: datetime) -> datetime:
    return d.astimezone(timezone.utc).replace(microsecond=0)


def _dados(linha: dict) -> dict:
    d = linha.get("dados")
    return d if isinstance(d, dict) else {}


def pessoas_ativas(cliente, desde: datetime) -> list[tuple[str, str]]:
    """(dono, espaco) de quem mandou mensagem pelo app, ou teve trabalho do Maestro, desde `desde`."""
    linhas = cliente.selecionar("pedidos", {"task_type": ("in", [TIPO_CONVERSA, TIPO_EXECUCAO]),
                                            "updated_at": ("gte", _utc(desde))},
                                ordem="updated_at.asc", limite=LIMITE_PEDIDOS)
    vistos: dict[str, str] = {}
    for x in linhas:
        if x.get("dono") and x.get("espaco"):
            vistos.setdefault(str(x["dono"]), str(x["espaco"]))
    return sorted(vistos.items())


def trocas(cliente, dono: str, desde: datetime, ate: Optional[datetime] = None) -> list[Troca]:
    """As mensagens da pessoa no período, na ordem. Mensagem com segredo (senha, cartão...) fica de fora inteira."""
    filtros: dict[str, Any] = {"dono": dono, "created_at": ("gte", _utc(desde))}
    linhas = cliente.selecionar("pedidos", filtros, ordem="created_at.asc", limite=LIMITE_PEDIDOS)
    if ate is not None:
        fim = _utc(ate)
        linhas = [x for x in linhas if _quando(x) is None or _quando(x) < fim]
    por_id = {str(x.get("request_id")): _dados(x) for x in linhas}
    saida = []
    for x in linhas:
        if x.get("task_type") != TIPO_CONVERSA:
            continue
        d = _dados(x)
        texto = str((d.get("payload") or {}).get("texto") or "").strip()
        if not texto or tem_segredo(texto):
            continue
        r = d.get("result") if isinstance(d.get("result"), dict) else {}
        filho = por_id.get(str(r.get("pedido") or "")) or {}
        saida.append(Troca(
            quando=str(d.get("created_at") or x.get("created_at") or ""), texto=texto[:1000],
            resposta=str(r.get("resposta") or "")[:600], tipo=str(r.get("tipo") or ""),
            nivel=str(r.get("nivel") or ""), acao=str(r.get("acao") or filho.get("task_type") or ""),
            payload=dict(r.get("acao_payload") or filho.get("payload") or {})))
    return saida


def execucoes_maestro(cliente, dono: str, desde: datetime) -> list[dict[str, Any]]:
    """Os trabalhos do Maestro desta pessoa que terminaram desde `desde`: o plano (resumo e partes) e como cada parte
    saiu (ok, motivo, se o revisor devolveu). Matéria-prima das lições (sem os arquivos entregues)."""
    linhas = cliente.selecionar("pedidos", {"dono": dono, "task_type": TIPO_EXECUCAO, "status": ("in", list(FINAIS)),
                                            "updated_at": ("gte", _utc(desde))},
                                ordem="updated_at.asc", limite=50)
    saida = []
    for x in linhas:
        d = _dados(x)
        plano = (d.get("payload") or {}).get("plano") or {}
        r = d.get("result") if isinstance(d.get("result"), dict) else {}
        como = {int(p.get("indice", -1)): p for p in (r.get("partes") or []) if isinstance(p, dict)}
        partes = []
        for p in plano.get("partes") or []:
            if not isinstance(p, dict):
                continue
            res = como.get(int(p.get("indice", -2)), {})
            partes.append({"tipo": str(p.get("tipo") or ""), "pedido": str(p.get("briefing") or "")[:400],
                           "criterio": str(p.get("criterio") or "")[:300], "ok": bool(res.get("ok")),
                           "motivo": str(res.get("motivo") or "")[:300], "devolvida": bool(res.get("devolvida"))})
        if partes:
            saida.append({"pedido": str(x.get("request_id")), "resumo": str(plano.get("resumo") or "")[:600],
                          "partes": partes, "parcial": bool(r.get("parcial")) or x.get("status") == "failed"})
    return saida


def _quando(linha: dict) -> Optional[datetime]:
    v = linha.get("created_at")
    try:
        d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return _utc(d) if d.tzinfo else None


__all__ = ["Troca", "pessoas_ativas", "trocas", "execucoes_maestro"]
