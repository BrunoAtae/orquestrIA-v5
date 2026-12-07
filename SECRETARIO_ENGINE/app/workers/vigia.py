"""Vigia (Jarvis, parte 2, 26/11/2026): avisa no Telegram sem você perguntar. Roda no laço principal.

- E-mail: a cada `a_cada_min`, procura e-mail NÃO LIDO e marcado como IMPORTANTE pelo Gmail. Avisa cada um
  uma vez só. Na primeira olhada, só marca o que já estava lá (para não despejar a caixa inteira).
  Só no horário comercial (`horario_emails`): de madrugada não toca; o que chegou aparece na olhada seguinte.
- Agenda: avisa `antes_min` minutos antes de cada compromisso com hora (uma vez por compromisso).
- Só LÊ (P0). Não cria pedido nem age: o aviso é uma mensagem ao dono, como os avisos de andamento.
- O que já foi avisado fica em `07_SISTEMA_DADOS/vigia.json` (escrito só aqui).
- Falha (Google fora, API desligada): anota no log uma vez por tipo de erro e tenta na próxima olhada.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional

from app.utils.arquivos import gravar_atomico, ler_json, para_json
from app.workers.tarefas_jarvis import _limpo, nome_remetente

log = logging.getLogger("secretario.vigia")
MAX_LEMBRADOS = 300


class Vigia:
    def __init__(self, pasta_estado: Path, relogio: Callable[[], datetime], gmail=None, agenda=None, fuso=None,
                 a_cada_min: float = 10, antes_min: int = 30, horario_emails: tuple[int, int] = (7, 22)):
        self.arquivo = Path(pasta_estado) / "vigia.json"
        self.relogio, self.gmail, self.agenda, self.fuso = relogio, gmail, agenda, fuso
        self.a_cada = timedelta(minutes=a_cada_min)
        self.antes = timedelta(minutes=antes_min)
        self.horario_emails = horario_emails
        self._proxima: Optional[datetime] = None
        self._ultimo_erro: dict[str, str] = {}

    # ------------------------------------------------------------ estado
    def _ler(self) -> dict:
        try:
            return ler_json(self.arquivo) if self.arquivo.exists() else {}
        except (OSError, ValueError):
            return {}

    def _gravar(self, d: dict) -> None:
        d["descricao"] = "Escrito só pelo Python (app/workers/vigia.py)."
        for chave in ("emails_vistos", "eventos_avisados"):
            d[chave] = list(d.get(chave) or [])[-MAX_LEMBRADOS:]
        gravar_atomico(self.arquivo, para_json(d))

    def _erro(self, qual: str, e: Exception) -> None:
        texto = str(e)[:200]
        if self._ultimo_erro.get(qual) != texto:
            log.warning("vigia (%s) não conseguiu olhar: %s", qual, texto)
            self._ultimo_erro[qual] = texto

    # ------------------------------------------------------------ uma olhada
    def verificar(self, avisar: Callable[[str], object]) -> int:
        """Devolve quantos avisos mandou. `avisar(texto)` manda ao dono (Telegram)."""
        agora_ = self.relogio()
        if self._proxima and agora_ < self._proxima:
            return 0
        self._proxima = agora_ + self.a_cada
        d = self._ler()
        mensagens = self._emails(agora_, d) + self._agenda(agora_, d)
        enviados = 0
        for texto in mensagens:
            try:
                avisar(texto)
                enviados += 1
            except Exception as e:  # noqa: BLE001 - sem rede: o vigia segue; o aviso se perde só desta vez
                self._erro("telegram", e)
        self._gravar(d)
        return enviados

    def _emails(self, agora_: datetime, d: dict) -> list[str]:
        if self.gmail is None:
            return []
        hora = agora_.astimezone(self.fuso).hour if self.fuso else agora_.hour
        if not (self.horario_emails[0] <= hora < self.horario_emails[1]):
            return []
        try:
            emails = self.gmail.caixa("in:inbox is:unread is:important newer_than:2d", 15)
        except Exception as e:  # noqa: BLE001
            self._erro("email", e)
            return []
        self._ultimo_erro.pop("email", None)
        vistos = list(d.get("emails_vistos") or [])
        novos = [e for e in emails if e.get("id") and e["id"] not in vistos]
        vistos += [e["id"] for e in novos]
        d["emails_vistos"] = vistos
        if not d.get("emails_iniciado"):  # primeira olhada: só marca
            d["emails_iniciado"] = True
            return []
        return [f"📬 Chegou e-mail importante: {nome_remetente(e.get('de', ''))} — "
                f"{_limpo(e.get('assunto') or '(sem assunto)', 120)}" for e in novos[:5]]

    def _agenda(self, agora_: datetime, d: dict) -> list[str]:
        if self.agenda is None:
            return []
        try:
            eventos = self.agenda.eventos(agora_, agora_ + self.antes + timedelta(minutes=5), limite=20)
        except Exception as e:  # noqa: BLE001
            self._erro("agenda", e)
            return []
        self._ultimo_erro.pop("agenda", None)
        avisados = list(d.get("eventos_avisados") or [])
        saida = []
        for ev in eventos:
            ini_txt = (ev.get("start") or {}).get("dateTime")
            if not ini_txt or ev.get("status") == "cancelled":
                continue  # dia inteiro não tem "daqui a X minutos"
            ini = datetime.fromisoformat(ini_txt)
            chave = f"{ev.get('id')}@{ini_txt}"
            if chave in avisados or not (agora_ <= ini <= agora_ + self.antes):
                continue
            avisados.append(chave)
            minutos = max(0, int((ini - agora_).total_seconds() // 60))
            hora = ini.astimezone(self.fuso) if self.fuso else ini
            saida.append(f"⏰ Daqui a {minutos} min ({hora:%H:%M}): {_limpo(ev.get('summary') or '(sem título)', 120)}")
        d["eventos_avisados"] = avisados
        return saida


__all__ = ["Vigia"]
