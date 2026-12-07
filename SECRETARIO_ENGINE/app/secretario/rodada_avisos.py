"""F5: rodada de avisos do servidor. Lê o que cada usuário tem, pergunta ao motor PURO (avisos.py) o que avisar agora,
GRAVA em avisos_enviados (chave única: dois servidores nunca mandam o mesmo aviso) e SÓ DEPOIS manda o push.

- Gravou mas o push falhou: aparece na Central como "falhou" e NÃO é mandado de novo (preferimos um aviso a menos a
  dois avisos repetidos; a linha em avisos_enviados quer dizer "já tentei").
- Aviso "perdido" (hora velha demais) é só gravado e anotado na Central.
- Lembrete que repete é reagendado para a próxima vez; lembrete de uma vez só é desligado depois do aviso da hora.
- Erro de um usuário não para os outros; banco fora do ar devolve 0 e só loga.
"""
from __future__ import annotations

import logging
import time as _tempo
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable, Optional
from zoneinfo import ZoneInfo

from app.secretario.avisos import Aviso, ItemAvisavel, Preferencias, avisos_devidos
from app.secretario.regras import proxima_vez

log = logging.getLogger(__name__)

FUSO_PADRAO = ZoneInfo("America/Sao_Paulo")
PADRAO = Preferencias(FUSO_PADRAO, time(22, 0), time(6, 0))
DIAS_DE_MEMORIA = 40
INTERVALO_S = 30.0
ULTIMO_MARCO = {"lembrete": "hora", "remedio": "agora"}


def _prefs(linha: Optional[dict]) -> Preferencias:
    if not linha:
        return PADRAO
    try:
        return Preferencias(ZoneInfo(str(linha.get("fuso") or "America/Sao_Paulo")),
                            time.fromisoformat(str(linha.get("silencio_inicio") or "22:00")),
                            time.fromisoformat(str(linha.get("silencio_fim") or "06:00")),
                            frozenset(linha.get("desligados") or ()))
    except (ValueError, KeyError) as e:   # fuso ou hora torta: usa o padrão em vez de deixar o usuário sem aviso
        log.warning("preferências de aviso inválidas (%s); usando o padrão", type(e).__name__)
        return PADRAO


def _proximo_aniversario(dia: int, mes: int, hoje: date) -> date:
    def em(ano: int) -> date:
        try:
            return date(ano, mes, dia)
        except ValueError:     # 29/02 em ano que não é bissexto: 28/02
            return date(ano, mes, dia - 1)
    d = em(hoje.year)
    return d if d >= hoje else em(hoje.year + 1)


def _data(v: Any) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


class _Usuario:
    def __init__(self) -> None:
        self.itens: list[ItemAvisavel] = []
        self.linhas: dict[tuple[str, int], dict] = {}

    def por(self, tipo: str, linha: dict, momento) -> None:
        item = ItemAvisavel(tipo, int(linha["id"]), str(linha.get("texto") or linha.get("descricao")
                                                          or linha.get("nome") or ""), momento)
        self.itens.append(item)
        self.linhas[(tipo, item.id)] = linha


def _ler_itens(cliente, hoje_br: date) -> dict[str, _Usuario]:
    usuarios: dict[str, _Usuario] = {}
    for l in cliente.selecionar("lembretes", {"ativo": True}, ordem="id.asc"):
        tipo = "remedio" if l.get("tipo") == "remedio" else "lembrete"
        usuarios.setdefault(l["dono"], _Usuario()).por(tipo, l, datetime.fromisoformat(str(l["quando"])))
    for c in cliente.selecionar("contas", {"paga": False}, ordem="id.asc"):
        usuarios.setdefault(c["dono"], _Usuario()).por("conta", c, _data(c["vencimento"]))
    for a in cliente.selecionar("aniversarios", {}, ordem="id.asc"):
        usuarios.setdefault(a["dono"], _Usuario()).por("aniversario", a, (int(a["dia"]), int(a["mes"])))
    return usuarios


class RodadaUsuario:
    def __init__(self, cliente, avisador, registros, agora: datetime):
        self.cliente, self.avisador, self.registros, self.agora = cliente, avisador, registros, agora

    def rodar(self, dono: str, u: _Usuario) -> int:
        prefs_linha = self.cliente.selecionar("preferencias_avisos", {"dono": dono}, limite=1)
        prefs = _prefs(prefs_linha[0] if prefs_linha else None)
        hoje = self.agora.astimezone(prefs.fuso).date()
        itens = [ItemAvisavel(i.tipo, i.id, i.titulo, _proximo_aniversario(*i.momento, hoje))
                 if i.tipo == "aniversario" else i for i in u.itens]
        desde = (hoje - timedelta(days=DIAS_DE_MEMORIA)).isoformat()
        ja = {(x["item_tipo"], int(x["item_id"]), x["marco"], _data(x["alvo"]))
              for x in self.cliente.selecionar("avisos_enviados", {"dono": dono, "alvo": ("gte", desde)})}
        enviados = 0
        for aviso in avisos_devidos(itens, self.agora, prefs, ja):
            linha = u.linhas[(aviso.item_tipo, aviso.item_id)]
            enviados += self._um(dono, linha, aviso, prefs)
        return enviados

    def _um(self, dono: str, linha: dict, aviso: Aviso, prefs: Preferencias) -> int:
        espaco = linha["espaco"]
        entrou = self.cliente.inserir("avisos_enviados", {
            "dono": dono, "espaco": espaco, "item_tipo": aviso.item_tipo, "item_id": aviso.item_id,
            "marco": aviso.marco, "alvo": aviso.alvo.isoformat(), "situacao": "perdido" if aviso.perdido else "enviado",
        }, conflito_ignorar=True, on_conflict="item_tipo,item_id,marco,alvo")
        if not entrou:          # outro servidor já cuidou deste aviso
            return 0
        op_id = f"AVISO-{aviso.item_tipo}-{aviso.item_id}-{aviso.marco}-{aviso.alvo.isoformat()}"
        mandou = 0
        if aviso.perdido:
            situacao, resumo = "falhou", f"Aviso não saiu a tempo: {aviso.texto}"
        else:
            situacao, resumo = self._mandar(dono, aviso)
            mandou = int(situacao == "ok")
        self._anotar(op_id, dono, espaco, situacao, resumo)
        if aviso.marco == ULTIMO_MARCO.get(aviso.item_tipo):
            self._depois_da_hora(dono, linha, prefs)
        return mandou

    def _mandar(self, dono: str, aviso: Aviso) -> tuple[str, str]:
        if self.avisador is None:
            return "falhou", f"Aviso no celular está desligado no servidor: {aviso.texto}"
        try:
            qtd = self.avisador.avisar(dono, titulo=aviso.texto, texto=aviso.texto,
                                       dados={"item_tipo": aviso.item_tipo, "item_id": str(aviso.item_id)})
        except Exception as e:  # noqa: BLE001 - push fora do ar não derruba a rodada
            log.warning("push do aviso falhou (%s)", type(e).__name__)
            return "falhou", f"Não consegui mandar o aviso ao celular: {aviso.texto}"
        if not qtd:
            return "falhou", f"Nenhum celular cadastrado para receber: {aviso.texto}"
        return "ok", aviso.texto

    def _anotar(self, op_id, dono, espaco, situacao, resumo) -> None:
        if self.registros is None:
            return
        try:
            self.registros.operacao(op_id, dono, espaco, "aviso", situacao, resumo)
        except Exception:  # noqa: BLE001 - a Central fora não desfaz o aviso
            log.exception("não consegui anotar o aviso na Central")

    def _depois_da_hora(self, dono: str, linha: dict, prefs: Preferencias) -> None:
        rep = linha.get("repeticao")
        campos: dict[str, Any] = {"ativo": False}
        if rep:
            base = max(datetime.fromisoformat(str(linha["quando"])), self.agora)
            try:
                campos = {"quando": proxima_vez(rep, base, prefs.fuso).isoformat()}
            except (ValueError, KeyError, TypeError):
                log.warning("lembrete %s com repetição inválida; desligado", linha.get("id"))
        self.cliente.atualizar("lembretes", {"id": linha["id"], "dono": dono}, campos)


def rodar_avisos(cliente, avisador, registros, agora: datetime) -> int:
    """Uma volta: devolve quantos avisos chegaram a algum celular. Nunca levanta."""
    try:
        usuarios = _ler_itens(cliente, agora.astimezone(FUSO_PADRAO).date())
    except Exception as e:  # noqa: BLE001 - banco fora do ar: tenta na próxima volta
        log.warning("rodada de avisos sem banco (%s)", type(e).__name__)
        return 0
    total = 0
    rodada = RodadaUsuario(cliente, avisador, registros, agora)
    for dono, u in usuarios.items():
        try:
            total += rodada.rodar(dono, u)
        except Exception:  # noqa: BLE001 - um usuário com problema não deixa os outros sem aviso
            log.exception("erro na rodada de avisos de um usuário")
    return total


class RodadaAvisos:
    """Para o `laco.rodadas` do servidor: roda no máximo a cada 30 s. O avisador é lido na hora (pode ser trocado)."""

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
        if agora.tzinfo is None:
            agora = agora.replace(tzinfo=timezone.utc)
        return rodar_avisos(self.cliente, self.pegar_avisador(), self.registros, agora)


__all__ = ["rodar_avisos", "RodadaAvisos", "INTERVALO_S"]
