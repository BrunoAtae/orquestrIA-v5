"""F5, Nível 1: entender a frase por REGRAS (sem IA). Rápido, de graça e previsível.

`entender(texto, agora, fuso)` devolve:
- `Intencao(tipo, payload)`: um pedido do Secretário pronto (o payload passa em `payloads.validar`);
- `Intencao(None, {}, pergunta="…")`: entendeu o assunto, mas falta algo (nada inventado: pergunta);
- `None`: as regras não entenderam → Nível 2 (Haiku, pelo Gateway).

Reaproveita do PC (importa, sem mudar): `repeticao()` e `_data()` de app/modulos/lista.py, e `secao()` de
app/lista/compras.py (usada na tarefa de compras). Números (valor, vencimento) só por script.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from app.core.contracts import TaskType
from app.modulos.lista import _data, repeticao
from app.secretario.boleto import BoletoErro, ler_linha

PERGUNTA_QUANDO = "Para quando? (ex.: amanhã às 9h)"
PERGUNTA_HORA = "Que horas? (ex.: todo dia às 20h)"
PERGUNTA_VENCE = "Quando vence? (ex.: conta de água R$ 89,90 vence 15/12)"
PERGUNTA_VALOR = "Qual o valor? (ex.: conta de água R$ 89,90 vence 15/12)"

DIAS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}


@dataclass(frozen=True)
class Intencao:
    tipo: Optional[TaskType]
    payload: dict[str, Any] = field(default_factory=dict)
    pergunta: str = ""


def _base(c: str) -> str:
    """Uma letra sem acento, minúscula, SEMPRE com 1 caractere (para os índices baterem com o original)."""
    b = "".join(x for x in unicodedata.normalize("NFD", c.lower()) if not unicodedata.combining(x))
    return b if len(b) == 1 else c.lower()


def _norm(texto: str) -> str:
    return "".join(_base(c) for c in texto)


def _limpo(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip(" ,.;:-!?")


def _tirar(texto: str, spans: list[tuple[int, int]]) -> str:
    for ini, fim in sorted(spans, reverse=True):
        texto = texto[:ini] + " " + texto[fim:]
    return _limpo(texto)


def _itens(texto: str) -> list[str]:
    return [p for p in (_limpo(x) for x in re.split(r"\s*,\s*|\s+e\s+", texto)) if p]


# ---------------------------------------------------------------- data e hora
_RE_HORA = re.compile(r"(?:\b(?:as|a|ao)\s+)?\b([01]?\d|2[0-3])(?:h([0-5]\d)?\b|:([0-5]\d)\b|\s*horas?\b)")
_RE_DATA = re.compile(r"(?:\b(?:no\s+)?dia\s+|\bem\s+)?\b(\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b")
_RE_RELATIVO = re.compile(r"\b(depois de amanha|amanha|hoje)\b")
_RE_SEMANA = re.compile(r"\b(?:na|no|nesta|neste|proxima|proximo)?\s*\b(segunda|terca|quarta|quinta|sexta|sabado|"
                        r"domingo)(?:-feira| feira)?\b")


def _hora(n: str) -> tuple[Optional[time], Optional[tuple[int, int]]]:
    m = _RE_HORA.search(n)
    if not m:
        return None, None
    minuto = m.group(2) or m.group(3) or "0"
    return time(int(m.group(1)), int(minuto)), m.span()


def _dia(n: str, hoje: date) -> tuple[Optional[date], Optional[tuple[int, int]]]:
    m = _RE_RELATIVO.search(n)
    if m:
        return hoje + timedelta(days={"hoje": 0, "amanha": 1, "depois de amanha": 2}[m.group(1)]), m.span()
    m = _RE_DATA.search(n)
    if m:
        return _data(m.group(1), hoje), m.span()
    m = _RE_SEMANA.search(n)
    if m:
        faltam = (DIAS[m.group(1)] - hoje.weekday()) % 7 or 7   # "segunda" numa segunda = a que vem
        return hoje + timedelta(days=faltam), m.span()
    return None, None


def proxima_vez(rep: dict, agora: datetime, fuso: ZoneInfo) -> datetime:
    """A próxima hora de um lembrete que repete ({"hora": "HH:MM", "dias": [0..6]}), a partir de `agora`."""
    h, m = (int(x) for x in rep["hora"].split(":"))
    local = agora.astimezone(fuso)
    for i in range(8):
        dia = local.date() + timedelta(days=i)
        quando = datetime.combine(dia, time(h, m), tzinfo=fuso)
        if dia.weekday() in rep["dias"] and quando > agora:
            return quando
    raise ValueError("repetição sem dia válido")


# ---------------------------------------------------------------- cada assunto
_VER = [
    ("hoje", r"(o que (eu )?(tenho|tem)( pra| para)? hoje|(minha )?agenda( de hoje)?|minha agenda|meu dia)"),
    ("contas", r"(minhas contas|(quais )?(sao )?(as )?(minhas )?contas( a pagar)?|ver contas)"),
    ("compras", r"(lista de compras|minha lista|ver (a )?lista|o que (eu )?(tenho que|preciso) comprar)"),
    ("lembretes", r"(meus lembretes|(quais )?(sao )?(os )?(meus )?lembretes)"),
    ("aniversarios", r"((os )?(proximos )?aniversarios)"),
    ("notas", r"(minhas notas|ver (as )?notas)"),
]


# "consultar agenda de hoje", "me mostra a lista de compras": o verbo de pedido na frente não muda o assunto
_PEDIDO = re.compile(r"^(?:(?:me |pode )?(?:consulta|consultar|ver|veja|ve|mostra|mostrar|mostre|abre|abrir|checa|checar|"
                     r"confere|conferir)|quero ver|qual (?:e|eh) )\s+(?:(?:a|o|as|os|minha|meu|minhas|meus)\s+)?")


def _sem_pedido(q: str) -> str:
    return _PEDIDO.sub("", q, count=1)


def _ver(n: str) -> Optional[Intencao]:
    q = n.strip(" ?!.")
    for o_que, padrao in _VER:
        if re.fullmatch(padrao, q) or re.fullmatch(padrao, _sem_pedido(q)):
            return Intencao(TaskType.SEC_VER, {"o_que": o_que})
    return None


# F7: a conta Google e Spotify do próprio usuário (só entram se a frase for clara; o resto segue para os outros)
_AGENDA = re.compile(r"(o que (eu )?(tenho|tem)( pra| para| na agenda)? amanha|(minha )?agenda (de |do |pra |para )?"
                     r"amanha|(meus )?compromissos( de| pra| para)? (hoje|amanha)|agenda do google)")
_EMAIL = re.compile(r"((ler|ver|le|ve|mostra)( os| meus| os meus)? e-?mails?|(meus|novos) e-?mails?|"
                    r"(tem|chegou) (algum )?e-?mail( novo)?|caixa de (entrada|e-?mail))")
# frase solta sobre ler e-mail ("quantos e-mails não lidos eu tenho?"). Mandar/responder nunca vira leitura.
_EMAIL_PALAVRA = re.compile(r"\b(e-?mails?|gmail|caixa de entrada)\b")
_EMAIL_LER = re.compile(r"\b(quantos?|tenho|tem|chegou|chegaram|nao lidos?|novos?|ler|ver|le|ve|mostra|o que)\b")
_EMAIL_MANDAR = re.compile(r"\b(mand\w*|envi\w*|escrev\w*|respond\w*|encaminh\w*|apag\w*|exclu\w*)\b")
# "toca X": X é procurado como música, banda, playlist e podcast, nessa ordem; dizer o tipo restringe a busca.
# Fala solta de verdade: "secretário, toca aí Evidências por favor", "quero ouvir Legião", "coloca o Nerdcast".
_TOCA_VERBO = re.compile(
    r"^(?:secretari[oa]\s*,?\s+)?(?:(?P<toca>(?:me |pra mim )?(?:toca|toque|tocar)|play|"
    r"(?:quero|queria|vamos|vou) (?:ouvir|escutar))|(?P<outro>escuta|escute|ouvir|ouve|bota|bote|coloca|coloque|"
    r"poe|ponha))(?: ai)?(?: (?:pra|para) (?:tocar|eu ouvir))?(?: pra mim)?\s*,?\s+")
_TOCA_ART = re.compile(r"(?:a|as|o|os|um|uma|uns|umas|meu|minha|o meu|a minha|aquela|aquele)\s+")
_TOCA_TIPO_RE = re.compile(
    r"(?P<tipo>playlist|musicas?|cancao|cancoes|som|banda|grupo|artista|cantora?|podcast|"
    r"(?:ultimo |novo )?episodio(?: novo| mais novo)?)\s+")
_TOCA_DE = re.compile(r"(?:da|de|do|dos|das)\s+")
_TOCA_RABO = re.compile(r"(?:\s*,?\s*(?:ai|pra mim|para mim|por favor|agora|no spotify|pra tocar|pra eu ouvir|"
                        r"ai pra mim))+$")
# "bota arroz na lista", "coloca um lembrete": não é música
_TOCA_NAO = re.compile(r"\b(lista|compras?|lembrete|lembra\w*|alarme|agenda|nota|anota\w*|contas?|boleto|remedio|"
                       r"tarefa)\b")
_TOCA_TIPO = {"playlist": "playlist", "musica": "musica", "cancao": "musica", "musicas": "banda",
              "cancoes": "banda", "som": None, "banda": "banda", "grupo": "banda", "artista": "banda",
              "cantor": "banda", "cantora": "banda", "podcast": "podcast"}

_PAUSA = re.compile(r"^(pausa|pause|pausar|para|parar) (a musica|o spotify|a playlist|o som)$")
_PLAYLISTS = re.compile(r"^(minhas|quais (sao )?(as )?minhas|ver (as )?minhas) playlists$")


def _tocar(t: str, q: str) -> Optional[Intencao]:
    m = _TOCA_VERBO.match(q)
    if not m or (m.group("outro") and _TOCA_NAO.search(q)):
        return None
    ini, fim = m.end(), len(q)
    r = _TOCA_RABO.search(q, ini)
    if r and r.start() > ini:
        fim = r.start()
    a = _TOCA_ART.match(q, ini, fim)
    ini = a.end() if a else ini
    dito, de = None, False
    tp = _TOCA_TIPO_RE.match(q, ini, fim)
    if tp:
        dito, ini = tp.group("tipo"), tp.end()
    d = _TOCA_DE.match(q, ini, fim)
    if d:   # "toca música DO Queen", "toca uma DO Queen": pediram a banda
        de, ini = True, d.end()
    nome = _limpo(t[ini:fim])
    if len(nome) < 2:
        return None
    tipo = "podcast" if dito and "episodio" in dito else _TOCA_TIPO.get(dito or "")
    if de and tipo in (None, "musica"):
        tipo = "banda"
    if tipo == "playlist":   # "toca a playlist X": a dela pelo nome (sem achar, vira estilo)
        return Intencao(TaskType.INT_SPOTIFY_TOCAR, {"playlist": nome})
    return Intencao(TaskType.INT_SPOTIFY_TOCAR, {"busca": nome, **({"tipo": tipo} if tipo else {})})


def _integracoes(t: str, n: str) -> Optional[Intencao]:
    q = n.strip(" ?!.")
    if not _AGENDA.fullmatch(q) and _AGENDA.fullmatch(_sem_pedido(q)):
        q = _sem_pedido(q)
    if _AGENDA.fullmatch(q):
        return Intencao(TaskType.INT_AGENDA_LER, {"dia": "hoje" if "hoje" in q else "amanha"})
    if _EMAIL.fullmatch(q) or (_EMAIL_PALAVRA.search(q) and _EMAIL_LER.search(q) and not _EMAIL_MANDAR.search(q)):
        return Intencao(TaskType.INT_EMAIL_LER, {"horas": 24, "limite": 20})
    if _PLAYLISTS.fullmatch(q):
        return Intencao(TaskType.INT_SPOTIFY_PLAYLISTS, {})
    if _PAUSA.fullmatch(q):
        return Intencao(TaskType.INT_SPOTIFY_PAUSAR, {})
    if (tocar := _tocar(t.strip(" ?!."), q)) is not None:
        return tocar
    return None


def _nota(t: str, n: str) -> Optional[Intencao]:
    m = re.match(r"^(?:anota|anote|anotar|nota)\s*[:\-]?\s+", n)
    if not m:
        return None
    texto = _limpo(t[m.end():])[:4000]
    if not texto:
        return None
    assunto = texto[:80].rsplit(" ", 1)[0] if len(texto) > 80 else texto
    return Intencao(TaskType.SEC_NOTA_ANOTAR, {"assunto": assunto, "texto": texto})


def _valor_em_centavos(texto: str) -> Optional[int]:
    """'89,90' -> 8990; '1.234,5' -> 123450; '150' -> 15000. Por script."""
    m = re.fullmatch(r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?", texto)
    if not m:
        return None
    reais = int(m.group(1).replace(".", ""))
    cent = int((m.group(2) or "0").ljust(2, "0"))
    return reais * 100 + cent


def _vence(n: str, hoje: date) -> tuple[Optional[date], Optional[tuple[int, int]]]:
    m = re.search(r"\bvenc(?:e|endo|imento)\s*(?:dia\s+|em\s+|no dia\s+)?(\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b", n)
    if not m:
        return None, None
    return _data(m.group(1), hoje), m.span()


def _descricao_conta(trecho: str) -> str:
    d = re.sub(r"^(?:a\s+)?(?:conta|boleto)\s*(?:de|da|do)?\s*", "", trecho, flags=re.I)
    return _limpo(d)[:120] or "boleto"


def _conta(t: str, n: str, hoje: date) -> Optional[Intencao]:
    m = re.search(r"\d[\d.\s]{40,}\d", t)
    if m and len(re.sub(r"\D", "", m.group(0))) in (47, 48):
        try:
            b = ler_linha(m.group(0), hoje)
        except BoletoErro as e:
            return Intencao(None, {}, pergunta=str(e))
        venc, span = (b.vencimento, None) if b.vencimento else _vence(n, hoje)
        resto = _tirar(t, [m.span()] + ([span] if span else []))
        if b.centavos is None:
            return Intencao(None, {}, pergunta=PERGUNTA_VALOR)
        if venc is None:
            return Intencao(None, {}, pergunta=PERGUNTA_VENCE)
        return Intencao(TaskType.SEC_CONTA_CRIAR, {"descricao": _descricao_conta(resto), "centavos": b.centavos,
                                                   "vencimento": venc.isoformat(),
                                                   "linha_digitavel": re.sub(r"\D", "", m.group(0))})
    m = re.match(r"^(?:a\s+)?(?:conta|boleto)\s+(?:d[aoe]\s+)?(.+?)\s+(?:de\s+)?r\$\s*(\d[\d.]*(?:,\d{1,2})?)", n)
    if not m:
        return None
    centavos = _valor_em_centavos(m.group(2))
    if not centavos:
        return Intencao(None, {}, pergunta=PERGUNTA_VALOR)
    venc, _span = _vence(n, hoje)
    if venc is None:
        return Intencao(None, {}, pergunta=PERGUNTA_VENCE)
    descricao = _limpo(t[m.start(1):m.end(1)])[:120]
    return Intencao(TaskType.SEC_CONTA_CRIAR, {"descricao": descricao, "centavos": centavos,
                                               "vencimento": venc.isoformat(), "linha_digitavel": None})


def _conta_paga(t: str, n: str) -> Optional[Intencao]:
    m = re.match(r"^(?:ja\s+)?paguei\s+(?:a\s+|o\s+)?(?:conta\s+|boleto\s+)?(?:d[aoe]\s+)?", n)
    if not m or not _limpo(t[m.end():]):
        return None
    return Intencao(TaskType.SEC_CONTA_PAGA, {"descricao": _limpo(t[m.end():])[:120]})


def _compras(t: str, n: str) -> Optional[Intencao]:
    m = re.match(r"^(?:ja\s+)?comprei\s+", n)
    if m:
        itens = _itens(t[m.end():])
        return Intencao(TaskType.SEC_COMPRAS_COMPREI, {"itens": itens}) if itens else None
    m = re.match(r"^(?:comprar|preciso comprar|tenho que comprar|adiciona(?:r)?(?: na lista| a lista)?|"
                 r"poe na lista|acabou(?: o| a)?)\s+", n)
    if m:
        itens = _itens(t[m.end():])
        return Intencao(TaskType.SEC_COMPRAS_ADICIONAR, {"itens": itens[:30]}) if itens else None
    return None


_DATA = r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?"
_ANIV_MEU = (re.compile(rf"^(?:dia\s+)?{_DATA}\s+(?:e|eh|sera)\s+(?:o\s+)?(?:meu|o meu)\s+aniversario$"),
             re.compile(rf"^(?:o\s+)?meu\s+aniversario\s+(?:e|eh|sera|cai)\s+(?:no\s+)?(?:dia\s+|em\s+)?{_DATA}$"))
_ANIV_DIA_DE = re.compile(rf"^(?:dia\s+)?{_DATA}\s+(?:e|eh|sera)\s+(?:o\s+)?aniversario\s+d[aoe]s?\s+(?P<nome>.+)$")


def _data_aniv(nome: str, dia: int, mes: int, ano: Optional[int]) -> Intencao:
    try:
        date(ano or 2000, mes, dia)
    except ValueError:
        return Intencao(None, {}, pergunta="Essa data não existe. Confira o dia e o mês.")
    return Intencao(TaskType.SEC_ANIVERSARIO_CRIAR, {"nome": nome, "dia": dia, "mes": mes, "ano": ano})


def _aniversario(t: str, n: str) -> Optional[Intencao]:
    for r in _ANIV_MEU:
        m = r.match(n)
        if m:
            return _data_aniv("você", int(m.group(1)), int(m.group(2)), int(m.group(3)) if m.group(3) else None)
    m = _ANIV_DIA_DE.match(n)
    if m:
        return _data_aniv(_limpo(t[m.start("nome"):m.end("nome")])[:80], int(m.group(1)), int(m.group(2)),
                          int(m.group(3)) if m.group(3) else None)
    m = re.search(r"\baniversario\s+(?:d[aoe]s?\s+)?(.+?)\s+(?:e\s+)?(?:dia\s+|em\s+|no dia\s+)?"
                  r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", n)
    if not m:
        m2 = re.search(r"^(.+?)\s+faz\s+aniversario\s+(?:dia\s+|em\s+|no dia\s+)?(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b",
                       n)
        if not m2:
            return None
        m = m2
    nome = _limpo(t[m.start(1):m.end(1)])[:80]
    dia, mes = int(m.group(2)), int(m.group(3))
    ano = int(m.group(4)) if m.group(4) else None
    try:
        date(ano or 2000, mes, dia)
    except ValueError:
        return Intencao(None, {}, pergunta="Essa data não existe. Confira o dia e o mês.")
    return Intencao(TaskType.SEC_ANIVERSARIO_CRIAR, {"nome": nome, "dia": dia, "mes": mes, "ano": ano})


def _parar(t: str, n: str) -> Optional[Intencao]:
    m = re.match(r"^(?:para|pare|parar)\s+de\s+(?:me\s+)?lembrar\s+(?:de\s+|do\s+|da\s+)?|"
                 r"^nao\s+precisa\s+mais\s+(?:me\s+)?lembrar\s+(?:de\s+|do\s+|da\s+)?", n)
    if not m or not _limpo(t[m.end():]):
        return None
    return Intencao(TaskType.SEC_LEMBRETE_PARAR, {"texto": _limpo(t[m.end():])[:300]})


_RE_REMEDIO = re.compile(r"\b(remedio|comprimido|capsula|gotas?|dose|medicacao|medicamento)\b")
_RE_LEMBRA = re.compile(r"^(?:me\s+)?(?:lembra|lembre|lembrar|lembrete)\b(?:\s*:)?(?:\s+(?:me|de|que|pra|para))*\s+")


def _lembrete(t: str, n: str, agora: datetime, fuso: ZoneInfo) -> Optional[Intencao]:
    tipo = "remedio" if _RE_REMEDIO.search(n) else "lembrete"
    rep = repeticao(t)
    if rep is not None:
        if not rep.get("hora"):
            return Intencao(None, {}, pergunta=PERGUNTA_HORA)
        texto = _limpo(_RE_LEMBRA.sub("", rep["texto"])) or rep["texto"]
        regra = {"hora": rep["hora"], "dias": sorted(rep["dias"])}
        return Intencao(TaskType.SEC_LEMBRETE_CRIAR, {"texto": texto[:300],
                                                      "quando": proxima_vez(regra, agora, fuso).isoformat(),
                                                      "tipo": tipo, "repeticao": regra})
    m = _RE_LEMBRA.match(n)
    if not m:
        return None
    t, n = t[m.end():], n[m.end():]
    local = agora.astimezone(fuso)
    hora, span_h = _hora(n)
    dia, span_d = _dia(n, local.date())
    texto = _tirar(t, [s for s in (span_h, span_d) if s])
    texto = re.sub(r"^(?:de|que|para|pra)\s+", "", texto, flags=re.I)
    if not texto:
        return None
    if hora is None:
        return Intencao(None, {}, pergunta=PERGUNTA_QUANDO)
    if dia is None:   # só a hora: hoje, ou amanhã se a hora já passou
        dia = local.date() if datetime.combine(local.date(), hora, tzinfo=fuso) > agora else \
            local.date() + timedelta(days=1)
    quando = datetime.combine(dia, hora, tzinfo=fuso)
    return Intencao(TaskType.SEC_LEMBRETE_CRIAR, {"texto": texto[:300], "quando": quando.isoformat(), "tipo": tipo,
                                                  "repeticao": None})


def entender(texto: str, agora: datetime, fuso: ZoneInfo) -> Optional[Intencao]:
    t = _limpo(" ".join((texto or "").split()))
    if not t or len(t) > 1000:
        return None
    n = _norm(t)
    hoje = agora.astimezone(fuso).date()
    if _RE_LEMBRA.match(n) or repeticao(t) is not None:
        return _lembrete(t, n, agora, fuso)
    for tentativa in (lambda: _ver(n), lambda: _integracoes(t, n), lambda: _nota(t, n), lambda: _conta(t, n, hoje),
                      lambda: _conta_paga(t, n), lambda: _compras(t, n), lambda: _aniversario(t, n),
                      lambda: _parar(t, n)):
        achou = tentativa()
        if achou is not None:
            return achou
    return None


__all__ = ["Intencao", "entender", "proxima_vez", "PERGUNTA_QUANDO", "PERGUNTA_HORA", "PERGUNTA_VENCE"]
