"""F5: motor de avisos PURO. Só cálculo: sem banco, sem relógio próprio, sem rede. Quem chama passa o `agora`.

Regras (planning/frentes/F5_SECRETARIO.md; mudar aqui, num lugar só):
- Silêncio do usuário (padrão 22:00 às 06:00, no fuso DELE).
- FURAM o silêncio: lembrete com hora marcada e remédio (15 min antes e na hora).
- Avisos de antecedência (conta: semana/amanhã/hoje; aniversário: mês/semana/hoje) ESPERAM o fim do silêncio e
  valem o dia inteiro em que caem (interpretação registrada; o dono pode corrigir).
- Hora marcada atrasada (servidor fora do ar) sai ao voltar se venceu há até 6 h; mais velha = "perdido" (é gravado
  para não tentar de novo, mas não é mandado), como o agendador atual.
- O mesmo item + marco + data-alvo nunca é avisado duas vezes (`ja_enviados`; no banco, chave única).
- O texto do aviso leva só o título que o próprio usuário escreveu (vai para a tela de bloqueio).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterable, Literal, Union
from zoneinfo import ZoneInfo

TipoItem = Literal["lembrete", "remedio", "conta", "aniversario"]
Chave = tuple[str, int, str, date]

FURAM_SILENCIO = frozenset({"lembrete", "remedio"})
JANELA_ATRASO = timedelta(hours=6)
ANTES_DO_REMEDIO = timedelta(minutes=15)


@dataclass(frozen=True)
class ItemAvisavel:
    tipo: TipoItem
    id: int
    titulo: str
    momento: Union[datetime, date]   # lembrete/remédio: datetime com fuso; conta: vencimento; aniversário: próximo


@dataclass(frozen=True)
class Preferencias:
    fuso: ZoneInfo
    silencio_inicio: time
    silencio_fim: time
    desligados: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Aviso:
    item_tipo: str
    item_id: int
    marco: str
    alvo: date
    texto: str
    perdido: bool = False

    @property
    def chave(self) -> Chave:
        return (self.item_tipo, self.item_id, self.marco, self.alvo)


def em_silencio(agora: datetime, prefs: Preferencias) -> bool:
    """Trata o silêncio que vira a meia-noite (22→06). Início igual ao fim = sem silêncio."""
    t = agora.astimezone(prefs.fuso).time().replace(tzinfo=None)
    ini, fim = prefs.silencio_inicio, prefs.silencio_fim
    if ini == fim:
        return False
    if ini < fim:
        return ini <= t < fim
    return t >= ini or t < fim


def _ddmm(dia: date) -> str:
    return dia.strftime("%d/%m")


# ---------------------------------------------------------------- hora marcada (furam o silêncio)
def _hora_marcada(item: ItemAvisavel, agora: datetime, prefs: Preferencias) -> list[Aviso]:
    quando = item.momento
    if not isinstance(quando, datetime) or quando.tzinfo is None:
        raise ValueError(f"{item.tipo} {item.id}: a hora precisa vir com fuso")
    alvo = quando.astimezone(prefs.fuso).date()
    if item.tipo == "remedio":
        marcos = [("15min", quando - ANTES_DO_REMEDIO, f"💊 Em 15 min: {item.titulo}"),
                  ("agora", quando, f"💊 Agora: {item.titulo}")]
    else:
        marcos = [("hora", quando, f"⏰ {item.titulo}")]
    devidos = [(m, hora, txt) for m, hora, txt in marcos if hora <= agora]
    saida = []
    for i, (marco, hora, texto) in enumerate(devidos):
        tem_mais_novo = i < len(devidos) - 1   # o "15 min antes" não sai se já é a hora do remédio
        perdido = tem_mais_novo or agora - hora > JANELA_ATRASO
        saida.append(Aviso(item.tipo, item.id, marco, alvo, texto, perdido))
    return saida


# ---------------------------------------------------------------- antecedência (esperam o silêncio)
def _conta(item: ItemAvisavel, hoje: date) -> list[Aviso]:
    venc = item.momento if not isinstance(item.momento, datetime) else item.momento.date()
    faltam = (venc - hoje).days
    if faltam == 0:
        marco, quando = "hoje", "hoje"
    elif faltam == 1:
        marco, quando = "amanha", "amanhã"
    elif 2 <= faltam <= 7:
        marco, quando = "semana", "esta semana"
    else:
        return []
    return [Aviso("conta", item.id, marco, venc, f"💡 Conta {item.titulo} vence {quando} ({_ddmm(venc)})")]


def _aniversario(item: ItemAvisavel, hoje: date) -> list[Aviso]:
    dia = item.momento if not isinstance(item.momento, datetime) else item.momento.date()
    faltam = (dia - hoje).days
    if faltam == 0:
        return [Aviso("aniversario", item.id, "hoje", dia, f"🎂 Hoje é aniversário de {item.titulo}")]
    if 1 <= faltam <= 7:
        return [Aviso("aniversario", item.id, "semana", dia,
                      f"🎂 Aniversário de {item.titulo} esta semana ({_ddmm(dia)})")]
    if faltam > 7 and (hoje.year, hoje.month) == (dia.year, dia.month):
        return [Aviso("aniversario", item.id, "mes", dia, f"🎂 Aniversário de {item.titulo} este mês ({_ddmm(dia)})")]
    return []


def avisos_devidos(itens: Iterable[ItemAvisavel], agora: datetime, prefs: Preferencias,
                   ja_enviados: set[Chave]) -> list[Aviso]:
    """O que avisar AGORA (inclui os `perdido=True`, que só são gravados). Nunca repete o que está em `ja_enviados`."""
    if agora.tzinfo is None:
        raise ValueError("agora precisa vir com fuso")
    hoje = agora.astimezone(prefs.fuso).date()
    calado = em_silencio(agora, prefs)
    saida: list[Aviso] = []
    for item in itens:
        if item.tipo in prefs.desligados:
            continue
        if item.tipo in FURAM_SILENCIO:
            novos = _hora_marcada(item, agora, prefs)
        elif calado:
            continue
        elif item.tipo == "conta":
            novos = _conta(item, hoje)
        elif item.tipo == "aniversario":
            novos = _aniversario(item, hoje)
        else:
            raise ValueError(f"tipo de item desconhecido: {item.tipo}")
        saida.extend(a for a in novos if a.chave not in ja_enviados)
    return saida


__all__ = ["ItemAvisavel", "Preferencias", "Aviso", "FURAM_SILENCIO", "JANELA_ATRASO", "avisos_devidos",
           "em_silencio"]
