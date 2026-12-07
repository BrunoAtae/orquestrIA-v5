"""Iniciativas aprovadas que o Secretário faz sozinho, no horário (05/12/2026).

O aprendizado da noite sugere ("toda segunda às 08:00, mostrar a lista de compras"); a pessoa aprova; daí em diante
esta rodada, a cada minuto, confere quem tem iniciativa para agora e manda o aviso no celular. Nada de IA aqui:
- o horário (`dados.agenda`: hora, dias, mostrar) foi conferido pelo Python antes de virar proposta, e é conferido
  de novo aqui (linha torta é pulada);
- o que mostrar sai da mesma função `ver` do Secretário ("hoje", "compras"...), só leitura: nada é gravado,
  apagado ou enviado em nome da pessoa — é um aviso para ela mesma;
- vale o horário de silêncio da pessoa (`preferencias_avisos`): dentro do silêncio, não avisa;
- uma vez por dia por iniciativa: grava em `avisos_enviados` (item_tipo 'iniciativa', 020) ANTES do push, com a
  mesma chave única dos avisos — dois servidores nunca mandam o mesmo;
- janela de 60 minutos depois da hora: servidor que voltou do ar tarde ainda avisa; mais tarde que isso, não.
Na Central aparece "Fiz sozinho: ...". Erro de uma pessoa não para as outras.
"""
from __future__ import annotations

import logging
import time as _tempo
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable, Optional

from app.aprendizado.aprendiz import agenda_valida
from app.secretario.avisos import em_silencio
from app.secretario.repositorio import Repositorio
from app.secretario.rodada_avisos import _prefs
from app.secretario.tarefas_nuvem import ver

log = logging.getLogger("secretario.aprendizado")

INTERVALO_S = 60.0
JANELA = timedelta(minutes=60)
LIMITE = 1000
MAX_TEXTO = 1500


def _devida(agenda: dict[str, Any], local: datetime) -> bool:
    if local.weekday() not in agenda["dias"]:
        return False
    alvo = datetime.combine(local.date(), time.fromisoformat(agenda["hora"]), tzinfo=local.tzinfo)
    return alvo <= local < alvo + JANELA


class RodadaIniciativas:
    """Para o `laco.rodadas` do servidor: roda no máximo a cada 60 s. O avisador é lido na hora."""

    def __init__(self, cliente, pegar_avisador: Callable[[], Any], registros, relogio: Callable[[], datetime],
                 monotonic: Callable[[], float] = _tempo.monotonic, intervalo_s: float = INTERVALO_S):
        self.cliente, self.pegar_avisador, self.registros = cliente, pegar_avisador, registros
        self.relogio, self.monotonic, self.intervalo_s = relogio, monotonic, intervalo_s
        self._proxima: Optional[float] = None

    def __call__(self) -> int:
        agora_s = self.monotonic()
        if self._proxima is not None and agora_s < self._proxima:
            return 0
        self._proxima = agora_s + self.intervalo_s
        agora = self.relogio()
        return self.rodar(agora if agora.tzinfo else agora.replace(tzinfo=timezone.utc))

    def rodar(self, agora: datetime) -> int:
        """Uma volta. Devolve quantos avisos chegaram a algum celular. Nunca levanta."""
        try:
            linhas = self.cliente.selecionar("aprendizado_propostas", {"tipo": "iniciativa", "situacao": "aprovada"},
                                             ordem="id.asc", limite=LIMITE)
        except Exception as e:  # noqa: BLE001 - banco fora do ar: tenta na próxima volta
            log.warning("iniciativas sem banco (%s)", type(e).__name__)
            return 0
        prefs: dict[str, Any] = {}
        total = 0
        for p in linhas:
            agenda = agenda_valida((p.get("dados") or {}).get("agenda"))
            if agenda is None or not p.get("dono"):
                continue        # iniciativa sem horário: fica só como combinado no contexto
            try:
                dono = str(p["dono"])
                if dono not in prefs:
                    ls = self.cliente.selecionar("preferencias_avisos", {"dono": dono}, limite=1)
                    prefs[dono] = _prefs(ls[0] if ls else None)
                total += self._uma(p, agenda, prefs[dono], agora)
            except Exception:  # noqa: BLE001 - uma pessoa com problema não deixa as outras sem aviso
                log.exception("erro numa iniciativa")
        return total

    def _uma(self, p: dict, agenda: dict[str, Any], pref, agora: datetime) -> int:
        local = agora.astimezone(pref.fuso)
        if not _devida(agenda, local) or em_silencio(agora, pref):
            return 0
        dono, espaco, dia = str(p["dono"]), str(p["espaco"]), local.date()
        entrou = self.cliente.inserir("avisos_enviados", {
            "dono": dono, "espaco": espaco, "item_tipo": "iniciativa", "item_id": int(p["id"]), "marco": "hora",
            "alvo": dia.isoformat(), "situacao": "enviado"},
            conflito_ignorar=True, on_conflict="item_tipo,item_id,marco,alvo")
        if not entrou:          # já foi hoje (por este ou por outro servidor)
            return 0
        titulo = str((p.get("dados") or {}).get("texto") or p.get("resumo") or "Combinado")[:200]
        texto = titulo
        if agenda["mostrar"]:
            texto = ver(Repositorio(self.cliente), dono, agenda["mostrar"], pref.fuso, agora)[:MAX_TEXTO]
        situacao, resumo = self._mandar(dono, p["id"], titulo, texto)
        self._anotar(f"INICIATIVA-{p['id']}-{dia.isoformat()}", dono, espaco, situacao, resumo)
        return int(situacao == "ok")

    def _mandar(self, dono: str, pid: Any, titulo: str, texto: str) -> tuple[str, str]:
        avisador = self.pegar_avisador()
        if avisador is None:
            return "falhou", f"Aviso no celular está desligado no servidor: {titulo}"
        try:
            qtd = avisador.avisar(dono, titulo=titulo, texto=texto,
                                  dados={"item_tipo": "iniciativa", "item_id": str(pid)})
        except Exception as e:  # noqa: BLE001 - push fora do ar não derruba a rodada
            log.warning("push da iniciativa falhou (%s)", type(e).__name__)
            return "falhou", f"Não consegui mandar ao celular: {titulo}"
        if not qtd:
            return "falhou", f"Nenhum celular cadastrado para receber: {titulo}"
        return "ok", f"Fiz sozinho: {titulo}"

    def _anotar(self, op_id, dono, espaco, situacao, resumo) -> None:
        if self.registros is None:
            return
        try:
            self.registros.operacao(op_id, dono, espaco, "iniciativa", situacao, resumo[:300])
        except Exception:  # noqa: BLE001 - a Central fora não desfaz o aviso
            log.exception("não consegui anotar a iniciativa na Central")


__all__ = ["RodadaIniciativas", "INTERVALO_S", "JANELA"]
