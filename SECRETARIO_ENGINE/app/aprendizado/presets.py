"""Presets: pedido repetido que passa a ser resolvido pelo Python, sem IA (05/12/2026).

- O Python CONTA (nunca a IA): a mesma frase, resolvida pelo Haiku na mesma ação com o mesmo conteúdo, pelo menos
  `MINIMO` vezes na janela = candidato. Vira proposta PENDENTE (`aprendizado_propostas`, tipo 'preset').
- Só depois do OK da pessoa a proposta vira linha em `presets`. Dali em diante, a frase igual (sem acento, sem
  pontuação, minúscula) é resolvida antes do Haiku, de graça. O payload passa pela mesma validação de sempre.
- Lista FECHADA de ações que podem virar preset: só as que não dependem de data ou valor dito na hora
  (ver listas, agenda de hoje/amanhã, e-mails, Spotify, pôr na lista de compras). Lembrete e conta nunca.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Optional

from app.aprendizado.coletor import Troca
from app.core.contracts import TaskType

MINIMO = 3
PRESETAVEIS = frozenset({TaskType.SEC_VER, TaskType.SEC_COMPRAS_ADICIONAR, TaskType.INT_AGENDA_LER,
                         TaskType.INT_EMAIL_LER, TaskType.INT_SPOTIFY_TOCAR, TaskType.INT_SPOTIFY_PAUSAR,
                         TaskType.INT_SPOTIFY_PLAYLISTS})
DESCRICAO = {TaskType.SEC_VER: "mostro o que você tem", TaskType.SEC_COMPRAS_ADICIONAR: "ponho na lista de compras",
             TaskType.INT_AGENDA_LER: "leio a sua agenda", TaskType.INT_EMAIL_LER: "vejo os seus e-mails",
             TaskType.INT_SPOTIFY_TOCAR: "toco no Spotify", TaskType.INT_SPOTIFY_PAUSAR: "pauso o Spotify",
             TaskType.INT_SPOTIFY_PLAYLISTS: "mostro as suas playlists"}
MAX_GATILHO = 200


def gatilho(texto: str) -> str:
    """A frase como o preset compara: sem acento, minúscula, só letras, números e espaços."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())[:MAX_GATILHO]


def _tipo(valor: str) -> Optional[TaskType]:
    try:
        t = TaskType(valor)
    except ValueError:
        return None
    return t if t in PRESETAVEIS else None


def _payload_fixo(tipo: TaskType, payload: dict) -> bool:
    if tipo is TaskType.INT_AGENDA_LER:
        return str(payload.get("dia", "hoje")) in ("hoje", "amanha")  # data escrita vence: nunca vira preset
    return True


@dataclass(frozen=True)
class Candidato:
    gatilho: str
    exemplo: str
    tipo: TaskType
    payload: dict
    vezes: int

    def resumo(self) -> str:
        return f"Quando você disser \"{self.exemplo[:120]}\", eu já {DESCRICAO.get(self.tipo, 'faço')}, sem pensar."


def candidatos(lista: list[Troca], minimo: int = MINIMO) -> list[Candidato]:
    """Contagem por script. Só entra frase resolvida pelo Haiku (a que custa) e sempre na MESMA ação."""
    grupos: dict[str, list[Troca]] = defaultdict(list)
    for t in lista:
        g = gatilho(t.texto)
        if g:
            grupos[g].append(t)
    saida = []
    for g, ts in grupos.items():
        if len(ts) < minimo or any(t.nivel != "haiku" or t.tipo not in ("pedido", "ver") for t in ts):
            continue
        tipos = {t.acao for t in ts}
        conteudos = {json.dumps(t.payload, sort_keys=True, ensure_ascii=False) for t in ts}
        tipo = _tipo(next(iter(tipos))) if len(tipos) == 1 else None
        if tipo is None or len(conteudos) != 1 or not _payload_fixo(tipo, ts[0].payload):
            continue
        saida.append(Candidato(g, ts[-1].texto, tipo, dict(ts[0].payload), len(ts)))
    return sorted(saida, key=lambda c: -c.vezes)


def propor(cliente, dono: str, espaco: str, lista: list[Candidato]) -> int:
    """Grava como PENDENTE. Proposta que já existe (pendente, aprovada ou recusada) não volta. Devolve quantas novas."""
    if not lista:
        return 0
    ja = {x["gatilho"] for x in cliente.selecionar("presets", {"dono": dono}, limite=1000)}
    linhas = [{"dono": dono, "espaco": espaco, "tipo": "preset", "chave": c.gatilho, "resumo": c.resumo()[:300],
               "dados": {"gatilho": c.gatilho, "task_type": c.tipo.value, "payload": c.payload, "vezes": c.vezes,
                         "exemplo": c.exemplo[:200]}}
              for c in lista if c.gatilho not in ja]
    if not linhas:
        return 0
    return len(cliente.inserir("aprendizado_propostas", linhas, conflito_ignorar=True, on_conflict="dono,tipo,chave"))


def achar(cliente, dono: str, texto: str) -> Optional[tuple[TaskType, dict[str, Any]]]:
    """O preset APROVADO desta pessoa para esta frase, ou None. Erro do banco = None (o Haiku resolve)."""
    g = gatilho(texto)
    if not g or not dono:
        return None
    try:
        linhas = cliente.selecionar("presets", {"dono": dono, "gatilho": g}, limite=1)
    except Exception:  # noqa: BLE001 - preset é atalho: sem ele, segue o caminho de sempre
        return None
    if not linhas:
        return None
    tipo = _tipo(str(linhas[0].get("task_type") or ""))
    payload = linhas[0].get("payload")
    if tipo is None or not isinstance(payload, dict):
        return None
    return tipo, dict(payload)


__all__ = ["Candidato", "candidatos", "propor", "achar", "gatilho", "PRESETAVEIS", "MINIMO"]
