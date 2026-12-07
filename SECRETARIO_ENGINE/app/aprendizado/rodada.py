"""A rodada da noite (05/12/2026). O laço do servidor chama `uma_volta()` uma vez por minuto.

Ela só trabalha depois da hora marcada (padrão 23:30, no fuso de Brasília) e uma vez por dia por pessoa (marca em
`aprendizado_feito`). Poucas pessoas por volta, para não travar o servidor. Para cada pessoa que conversou hoje:
1. o Sonnet aprende com o dia (`Aprendiz`);
2. o Python conta os pedidos repetidos da semana e propõe presets (`presets`);
3. a Central de Atividades mostra só as contagens.
Falhou (IA fora, cota): marca o dia como tentado e registra a falha; a semana seguinte ainda conta os presets.
"""
from __future__ import annotations

import logging
from datetime import datetime, time, timedelta
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from app.aprendizado import presets
from app.aprendizado.aprendiz import Aprendiz
from app.aprendizado.coletor import execucoes_maestro, pessoas_ativas, trocas

log = logging.getLogger("secretario.aprendizado")

HORA_PADRAO = "23:30"
FUSO_PADRAO = "America/Sao_Paulo"
JANELA_PRESETS_DIAS = 7
POR_VOLTA = 3


def frase_resumo(c: dict[str, int]) -> str:
    partes = []
    if c.get("perfil"):
        partes.append("entendi melhor o seu jeito")
    if c.get("fatos"):
        partes.append(f"guardei {c['fatos']} coisa(s) que você me contou")
    if c.get("preferencias"):
        partes.append(f"anotei {c['preferencias']} preferência(s)")
    sugestoes = c.get("iniciativas", 0) + c.get("presets", 0)
    if sugestoes:
        partes.append(f"deixei {sugestoes} sugestão(ões) para você aprovar")
    if not partes:
        return "Li o nosso dia e não precisei mudar nada."
    return "Aprendi com o nosso dia: " + ", ".join(partes) + "."


class RodadaAprendizado:
    def __init__(self, cliente, aprendiz: Aprendiz, relogio: Callable[[], datetime], registros: Any = None,
                 hora: str = HORA_PADRAO, fuso: str = FUSO_PADRAO, por_volta: int = POR_VOLTA):
        self.cliente, self.aprendiz, self.relogio, self.registros = cliente, aprendiz, relogio, registros
        self.hora = datetime.strptime(hora, "%H:%M").time()
        self.fuso = ZoneInfo(fuso)
        self.por_volta = max(1, int(por_volta))

    def _feitos(self, dia: str) -> set[str]:
        return {str(x["dono"]) for x in self.cliente.selecionar("aprendizado_feito", {"dia": dia}, limite=10000)}

    def _marcar(self, dono: str, dia: str, situacao: str) -> None:
        self.cliente.inserir("aprendizado_feito", {"dono": dono, "dia": dia, "situacao": situacao}, mesclar=True,
                             on_conflict="dono")

    def _registrar(self, dono: str, espaco: str, dia: str, situacao: str, resumo: str) -> None:
        if self.registros is None:
            return
        try:
            self.registros.operacao(f"aprendizado-{dia}-{dono[:8]}", dono, espaco, "aprendizado", situacao,
                                    resumo[:300], None)
        except Exception:  # noqa: BLE001 - o registro nunca derruba a rodada
            log.exception("aprendizado: não consegui registrar")

    def uma_volta(self) -> dict[str, int]:
        agora = self.relogio().astimezone(self.fuso)
        if agora.time() < self.hora:
            return {"feitos": 0, "falhas": 0}
        dia = agora.date().isoformat()
        inicio = datetime.combine(agora.date(), time(0), self.fuso)
        try:
            feitos = self._feitos(dia)
            fila = [(d, e) for d, e in pessoas_ativas(self.cliente, inicio) if d not in feitos][:self.por_volta]
        except Exception:  # noqa: BLE001 - banco fora: tenta na próxima volta
            log.exception("aprendizado: não consegui ler quem conversou hoje")
            return {"feitos": 0, "falhas": 1}
        ok = falhas = 0
        for dono, espaco in fila:
            if self.uma_pessoa(dono, espaco, dia, inicio):
                ok += 1
            else:
                falhas += 1
        return {"feitos": ok, "falhas": falhas}

    def uma_pessoa(self, dono: str, espaco: str, dia: str, inicio: datetime) -> bool:
        try:
            contagem = self.aprendiz.aprender(dono, espaco, trocas(self.cliente, dono, inicio), dia)
        except Exception as e:  # noqa: BLE001 - IA fora, cota, resposta torta: o dia fica como tentado
            log.warning("aprendizado: falhou para %s… (%s)", dono[:8], type(e).__name__)
            contagem, erro = {}, e
        else:
            erro = None
        if erro is None and self.aprendiz.licoes is not None:   # RAG compartilhado do Maestro (019)
            try:
                contagem["licoes"] = self.aprendiz.aprender_licoes(
                    dono, espaco, execucoes_maestro(self.cliente, dono, inicio), dia)
            except Exception:  # noqa: BLE001 - lição é extra: falhar aqui não estraga o resto do dia
                log.exception("aprendizado: não consegui escrever as lições do Maestro")
        try:
            semana = trocas(self.cliente, dono, inicio - timedelta(days=JANELA_PRESETS_DIAS - 1))
            contagem["presets"] = presets.propor(self.cliente, dono, espaco, presets.candidatos(semana))
        except Exception:  # noqa: BLE001
            log.exception("aprendizado: não consegui contar os presets")
        try:
            self._marcar(dono, dia, "falhou" if erro else "ok")
        except Exception:  # noqa: BLE001
            log.exception("aprendizado: não consegui marcar o dia")
        if erro is not None:
            frase = str(erro) if getattr(erro, "codigo", None) else "a IA não respondeu"
            self._registrar(dono, espaco, dia, "falhou", f"Não consegui aprender com o dia de hoje: {frase}"[:300])
            return False
        self._registrar(dono, espaco, dia, "ok", frase_resumo(contagem))
        return True


def montar_rodada(cliente, gateway, memoria, registros, relogio, env: Optional[dict] = None) -> Optional[RodadaAprendizado]:
    """None = desligada (sem Gateway não há IA para aprender). Hora, fuso e modelo pelas variáveis do Railway."""
    if gateway is None:
        log.info("aprendizado da noite desligado: sem o Gateway de IA")
        return None
    env = env or {}
    if str(env.get("ORQUESTRIA_APRENDIZADO") or "ligado").strip().lower() in ("desligado", "0", "false", "nao", "não"):
        log.info("aprendizado da noite desligado (ORQUESTRIA_APRENDIZADO)")
        return None
    modelo = str(env.get("ORQUESTRIA_APRENDIZADO_MODELO") or "").strip() or None
    aprendiz = Aprendiz(cliente, gateway, memoria, registros, relogio=relogio,
                        licoes=getattr(memoria, "licoes", None), **({"modelo": modelo} if modelo else {}))
    return RodadaAprendizado(cliente, aprendiz, relogio, registros,
                             hora=str(env.get("ORQUESTRIA_APRENDIZADO_HORA") or HORA_PADRAO).strip(),
                             fuso=str(env.get("ORQUESTRIA_APRENDIZADO_FUSO") or FUSO_PADRAO).strip())


__all__ = ["RodadaAprendizado", "montar_rodada", "frase_resumo"]
