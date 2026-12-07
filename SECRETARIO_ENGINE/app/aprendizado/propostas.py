"""Propostas do aprendizado: a pessoa vê e decide (05/12/2026). Sempre presas ao dono.

- Preset aprovado → linha em `presets` (a frase passa a ser resolvida sem IA). Recusado → nunca volta a ser
  proposto (a proposta continua lá, como 'recusada').
- Iniciativa aprovada → fica como combinado com a pessoa e entra no contexto do Secretário e do Maestro
  (`combinados`). Com horário, o Secretário faz sozinho (`iniciativas.RodadaIniciativas`). `parar` desliga uma
  iniciativa aprovada (vira 'recusada' e não volta a ser sugerida).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from app.aprendizado.presets import _tipo

SITUACOES = ("pendente", "aprovada", "recusada")


class PropostaErro(Exception):
    def __init__(self, codigo: str, frase: str):
        super().__init__(frase)
        self.codigo = codigo


def listar(cliente, dono: str, situacao: str = "pendente", limite: int = 50) -> list[dict[str, Any]]:
    if situacao not in SITUACOES:
        raise PropostaErro("situacao_invalida", "Situação desconhecida.")
    linhas = cliente.selecionar("aprendizado_propostas", {"dono": dono, "situacao": situacao},
                                ordem="id.desc", limite=max(1, min(int(limite), 200)))
    return [{"id": x["id"], "tipo": x["tipo"], "resumo": x["resumo"], "situacao": x["situacao"],
             "criado_em": x.get("criado_em")} for x in linhas]


def decidir(cliente, dono: str, proposta_id: int, aprovar: bool, agora: datetime) -> dict[str, Any]:
    linhas = cliente.selecionar("aprendizado_propostas", {"dono": dono, "id": int(proposta_id)}, limite=1)
    if not linhas:
        raise PropostaErro("nao_encontrada", "Não achei essa sugestão.")
    p = linhas[0]
    if p.get("situacao") != "pendente":
        raise PropostaErro("ja_decidida", "Essa sugestão já foi decidida.")
    if aprovar and p.get("tipo") == "preset":
        d = p.get("dados") or {}
        if _tipo(str(d.get("task_type") or "")) is None or not isinstance(d.get("payload"), dict) \
                or not d.get("gatilho"):
            raise PropostaErro("invalida", "Essa sugestão não pode mais ser usada.")
        cliente.inserir("presets", {"dono": dono, "espaco": p["espaco"], "gatilho": str(d["gatilho"])[:200],
                                    "task_type": d["task_type"], "payload": d["payload"], "proposta_id": p["id"]},
                        mesclar=True, on_conflict="dono,gatilho")
    situacao = "aprovada" if aprovar else "recusada"
    mudou = cliente.atualizar("aprendizado_propostas", {"dono": dono, "id": p["id"], "situacao": "pendente"},
                              {"situacao": situacao, "decidido_em": agora.isoformat(timespec="seconds")})
    if not mudou:
        raise PropostaErro("ja_decidida", "Essa sugestão já foi decidida.")
    return {"id": p["id"], "tipo": p["tipo"], "situacao": situacao}


def parar(cliente, dono: str, proposta_id: int, agora: datetime) -> dict[str, Any]:
    """A pessoa desiste de uma iniciativa que tinha aprovado: para de rodar e sai do contexto."""
    mudou = cliente.atualizar("aprendizado_propostas", {"dono": dono, "id": int(proposta_id), "tipo": "iniciativa",
                                                        "situacao": "aprovada"},
                              {"situacao": "recusada", "decidido_em": agora.isoformat(timespec="seconds")})
    if not mudou:
        raise PropostaErro("nao_encontrada", "Não achei essa iniciativa ligada.")
    return {"id": int(proposta_id), "tipo": "iniciativa", "situacao": "recusada"}


def combinados(cliente, dono: str, limite: int = 10) -> list[str]:
    """As iniciativas que a pessoa aprovou (texto curto). Erro do banco = lista vazia."""
    try:
        linhas = cliente.selecionar("aprendizado_propostas", {"dono": dono, "tipo": "iniciativa",
                                                              "situacao": "aprovada"}, ordem="id.desc", limite=limite)
    except Exception:  # noqa: BLE001
        return []
    return [str(x.get("resumo") or "") for x in linhas if x.get("resumo")]


def perfil_de(cliente, dono: str) -> Optional[str]:
    try:
        linhas = cliente.selecionar("perfil_aprendido", {"dono": dono}, limite=1)
    except Exception:  # noqa: BLE001
        return None
    return str(linhas[0].get("texto") or "") or None if linhas else None


__all__ = ["listar", "decidir", "parar", "combinados", "perfil_de", "PropostaErro"]
