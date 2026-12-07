"""Dois relógios, os dois só CRIAM pedidos (o pedido segue as regras de sempre):

1. `Agendador` (núcleo): lê os `horarios()` das fichas dos módulos (`app/modulos/base.py`, `Horario`): todo dia
   (até `atraso_max_h` de atraso; mais tarde, pula o dia) ou 1 vez por semana (até o fim da semana). Não sabe o que
   cada um faz: só confere a hora e cria o pedido do tipo declarado.
2. `RelogioRotinas` (do módulo de rotinas, `app/modulos/rotinas.py`): as rotinas do rotinas.yaml (cron).
   - só rotinas com `ativa: true` e `maquina: pc` (a v3 roda no PC). Hoje todas estão inativas;
   - `modo: ensaio` cria rotina_ensaio (P1); `modo: real` cria rotina_real (P2: pede o seu OK no Telegram);
   - chave `rotina:<id>:<AAAAMMDDHHMM>`: o mesmo horário nunca vira dois pedidos;
   - PC desligado: dispara só o ÚLTIMO horário perdido e só se for de até `atraso_max_h` atrás. Primeira vez
     ligado: só marca o relógio;
   - rotinas.yaml com erro: não dispara nada, anota no log uma vez por mudança do arquivo.
   O que já foi conferido fica em `07_SISTEMA_DADOS/agendador.json` (escrito só aqui).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Iterable, Optional

from app.core.contracts import TaskType
from app.core.state_manager import Estado, EstadoErro
from app.utils.arquivos import gravar_atomico, ler_json, para_json

log = logging.getLogger("secretario.agendador")


class Agendador:
    def __init__(self, estado: Estado, relogio: Callable[[], datetime], horarios: Iterable = (),
                 atraso_max_h: float = 6, a_cada_s: float = 30):
        self.horarios = tuple(horarios)       # Horario das fichas (app/modulos/base.py)
        self.estado = estado
        self.relogio = relogio
        self.atraso_max = timedelta(hours=atraso_max_h)
        self.a_cada = timedelta(seconds=a_cada_s)
        self._proxima_olhada: Optional[datetime] = None

    def verificar(self) -> list[str]:
        """Um passe. Devolve os request_ids criados."""
        agora_ = self.relogio()
        if self._proxima_olhada and agora_ < self._proxima_olhada:
            return []
        self._proxima_olhada = agora_ + self.a_cada
        return [rid for h in self.horarios if (rid := self._horario(h, agora_))]

    def _horario(self, h, agora_: datetime) -> Optional[str]:
        """Todo dia: chave `<chave>:AAAAMMDD`, cria entre a hora e `atraso_max_h` depois (mais tarde, pula o dia).
        1 vez por semana: chave `<chave>:AAAA-Snn`, cria da hora até o fim da semana (PC desligado = ao ligar)."""
        hh, mm = (int(x) for x in h.hora.split(":"))
        if h.dia_semana is None:
            alvo = agora_.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if agora_ < alvo or agora_ - alvo > self.atraso_max:
                return None
            chave = f"{h.chave}:{alvo:%Y%m%d}"
        else:
            inicio = (agora_ - timedelta(days=agora_.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
            alvo = inicio + timedelta(days=h.dia_semana, hours=hh, minutes=mm)
            if agora_ < alvo:
                return None
            ano, semana, _ = alvo.isocalendar()
            chave = f"{h.chave}:{ano}-S{semana:02d}"
        try:
            req = self.estado.criar(h.tipo, dict(h.payload), origem="agendador", quando=agora_,
                                    chave_idempotencia=chave)
        except (EstadoErro, ValueError) as e:
            log.error("não consegui criar o pedido automático %s: %s", h.chave, e)
            return None
        if req.created_at != agora_:
            return None  # já criado antes, neste dia ou nesta semana
        log.info("pedido automático %s disparado -> %s", h.chave, req.request_id)
        return req.request_id


class RelogioRotinas:
    """As rotinas do rotinas.yaml no horário (cron). Usado pelo módulo de rotinas, a cada volta do motor."""

    def __init__(self, pasta_rotinas: Path, estado: Estado, relogio: Callable[[], datetime],
                 atraso_max_h: float = 6, a_cada_s: float = 30):
        self.yaml = Path(pasta_rotinas) / "rotinas.yaml"
        self.estado = estado
        self.relogio = relogio
        self.atraso_max = timedelta(hours=atraso_max_h)
        self.a_cada = timedelta(seconds=a_cada_s)
        self.arquivo = Path(estado.raiz) / "agendador.json"
        self._ultimo_erro: Optional[str] = None
        self._proxima_olhada: Optional[datetime] = None

    def _ler_marca(self) -> Optional[datetime]:
        try:
            v = ler_json(self.arquivo).get("conferido_ate") if self.arquivo.exists() else None
            return datetime.fromisoformat(v) if v else None
        except (OSError, ValueError, TypeError):
            return None

    def _gravar_marca(self, quando: datetime) -> None:
        gravar_atomico(self.arquivo, para_json({"conferido_ate": quando.isoformat(timespec="seconds"),
                                                "descricao": "Escrito só pelo Python (app/workers/agendador.py)."}))

    def rotinas(self) -> list:
        from app.rotinas.base import carregar_rotinas
        return carregar_rotinas(self.yaml)

    def verificar(self) -> list[str]:
        """Um passe. Devolve os request_ids criados."""
        agora_ = self.relogio()
        if self._proxima_olhada and agora_ < self._proxima_olhada:
            return []
        self._proxima_olhada = agora_ + self.a_cada
        return self._rotinas_vencidas(agora_) if self.yaml.exists() else []

    def _rotinas_vencidas(self, agora_: datetime) -> list[str]:
        from app.rotinas.base import ConfigRotinasErro, proxima_execucao
        try:
            rotinas = self.rotinas()
        except ConfigRotinasErro as e:
            if str(e) != self._ultimo_erro:
                log.error("rotinas.yaml com problema; nenhuma rotina dispara até corrigir: %s", e)
                self._ultimo_erro = str(e)
            return []
        self._ultimo_erro = None
        desde = self._ler_marca()
        if desde is None or desde > agora_:  # primeira vez (ou relógio voltou): só marca
            self._gravar_marca(agora_)
            return []
        criados = []
        for r in rotinas:
            if not r.ativa or r.maquina != "pc":
                continue
            ultimo = None
            prox = proxima_execucao(r.quando, desde)
            while prox is not None and prox <= agora_:
                ultimo = prox
                prox = proxima_execucao(r.quando, prox)
            if ultimo is None:
                continue
            if agora_ - ultimo > self.atraso_max:
                log.warning("rotina %s: o horário %s passou com o PC desligado; não rodo atrasado demais",
                            r.id, f"{ultimo:%d/%m %H:%M}")
                continue
            tipo = TaskType.ROTINA_REAL if r.modo == "real" else TaskType.ROTINA_ENSAIO
            try:
                req = self.estado.criar(tipo, {"rotina_id": r.id}, origem="agendador", quando=agora_,
                                        chave_idempotencia=f"rotina:{r.id}:{ultimo:%Y%m%d%H%M}")
                criados.append(req.request_id)
                log.info("rotina %s disparada (%s) -> %s", r.id, f"{ultimo:%d/%m %H:%M}", req.request_id)
            except (EstadoErro, ValueError) as e:
                log.error("não consegui criar o pedido da rotina %s: %s", r.id, e)
        self._gravar_marca(agora_)
        return criados


def texto_rotinas(rotinas: list, agora_: datetime) -> str:
    if not rotinas:
        return "Nenhuma rotina cadastrada."
    linhas = []
    for r in rotinas:
        estado = "ligada" if r.ativa else "desligada"
        modo = "de verdade" if r.modo == "real" else "ensaio"
        prox = r.proxima(agora_) if r.ativa else None
        quando = f", próxima {prox:%d/%m %H:%M}" if prox else ""
        maq = "" if r.maquina == "pc" else " (notebook: não roda aqui)"
        linhas.append(f"• {r.id} — {r.nome}: {estado}, {modo}{quando}{maq}")
    return "Rotinas:\n" + "\n".join(linhas) + "\n\nTestar: /rodar <id>  (ensaio, nada sai da máquina)"


__all__ = ["Agendador", "RelogioRotinas", "texto_rotinas"]
