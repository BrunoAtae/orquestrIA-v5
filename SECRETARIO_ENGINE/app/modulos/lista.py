"""Módulo: lista do dia (porte da v2). Para você, lembrete, tarefa e item da lista são a mesma coisa (25/11/2026):
- `/hoje` (P0, responde na hora), `/lista a; b`, `/fiz pix` ("fiz tudo" só pergunta quais), `/naofiz`, `/adiar`;
- `/lembrete 25/11 9h texto`: com hora, item na lista + alarme no Google Agenda; sem hora, só item da lista;
- repetição: "tomar remédio todo dia às 20h" (lista + alarme), `/recorrentes`, "parar de lembrar remédio";
- frases entendidas sem IA: "fiz o pix", "anota pagar boleto", "não fiz o boleto";
- toda manhã (a cada volta do motor, 1 vez por dia) põe na lista o que se repete hoje.
Busca por palavras; ambíguo ou não achado não mexe em nada; item aberto não some na virada do dia.
O trabalho fica em `app/lista/lista_dia.py`, `app/workers/tarefas_lista.py`, `tarefas_repetir.py` e o lembrete em
`tarefas_integracoes.py`. A lista é um serviço comum (`servicos.lista`): o resumo da manhã também a lê."""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Callable, Optional

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder, _limpar
from app.lista.etiquetas import da_lista as etiquetas_da_lista
from app.lista.etiquetas import limpar_nome as limpar_etiqueta
from app.lista.hoje import FILTROS_ESPECIAIS, LINHA, tela_hoje, tela_projeto, tela_projetos
from app.lista.lista_dia import ListaDia, normalizar, texto_recorrentes
from app.lista.prioridade import entender as entender_prioridade
from app.modulos.base import Comando, Frase, Ligacoes, Modulo, Servicos, Tipo
from app.workers.tarefas_integracoes import TarefaLembrete
from app.workers.tarefas_lista import tarefas_lista
from app.workers.tarefas_repetir import tarefas_repetir

log = logging.getLogger("secretario.lista")

_RE_HORA = re.compile(r"^([01]?\d|2[0-3])[:h]([0-5]\d)?$")
_RE_ID = re.compile(r"^id:(\d+)$")  # o que o botão ☑️ manda: "/fiz id:7"


def _data(token: str, hoje: date) -> date | None:
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", token):
            return date.fromisoformat(token)
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", token)
        if m:
            ano = int(m.group(3)) if m.group(3) else hoje.year
            ano = ano + 2000 if ano < 100 else ano
            d = date(ano, int(m.group(2)), int(m.group(1)))
            if not m.group(3) and d < hoje:  # "05/01" em dezembro = ano que vem
                d = date(ano + 1, d.month, d.day)
            return d
    except ValueError:
        return None
    return None


# ---------------------------------------------------------------- comandos
def fazer_lembrete(hoje: Callable[[], date]) -> Callable[[str], Decisao]:
    def lembrete(resto: str) -> Decisao:
        partes = resto.split()
        exemplo = "Exemplo: /lembrete 25/11 09:00 ligar pro contador"
        if not partes:
            return Responder("Faltou tudo. " + exemplo)
        d = _data(partes[0], hoje())
        if d is None:  # "/lembrete 20h dar comida" = hoje (ou amanhã); "/lembrete comprar café" = item da lista
            if _RE_HORA.match(partes[0]) and len(partes) > 1:
                m = _RE_HORA.match(partes[0])
                return NovoPedido(TaskType.CREATE_REMINDER, {"description": " ".join(partes[1:])[:500], "date": "",
                                                             "time": f"{int(m.group(1)):02d}:{m.group(2) or '00'}"})
            return NovoPedido(TaskType.CREATE_REMINDER, {"description": resto.strip()[:500], "date": "", "time": ""})
        hora, i = "", 1
        if len(partes) > 1 and _RE_HORA.match(partes[1]):
            m = _RE_HORA.match(partes[1])
            hora, i = f"{int(m.group(1)):02d}:{m.group(2) or '00'}", 2
        texto = " ".join(partes[i:]).strip()
        if not texto:
            return Responder("Faltou o texto do lembrete. " + exemplo)
        return NovoPedido(TaskType.CREATE_REMINDER, {"description": texto[:500], "date": d.isoformat(), "time": hora})
    return lembrete


_TUDO = {"tudo", "td", "todos", "todas", "tudo ja", "tudo já"}


def _partes(texto: str) -> list[str]:
    """'a; b, c' -> ['a', 'b', 'c']."""
    return [p.strip() for p in re.split(r"[;,\n]", texto) if p.strip()]


def comando_hoje(_resto: str) -> Decisao:
    return NovoPedido(TaskType.LISTA_VER, {})


def comando_lista(resto: str) -> Decisao:
    itens = _partes(resto)
    if not itens:
        return NovoPedido(TaskType.LISTA_VER, {})
    return NovoPedido(TaskType.LISTA_ADICIONAR, {"itens": itens[:20]})


def comando_fiz(resto: str) -> Decisao:
    m = _RE_ID.match(resto.strip())
    if m:
        return NovoPedido(TaskType.LISTA_CONCLUIR, {"ids": [int(m.group(1))]})
    buscas = _partes(resto)
    if not buscas:
        return Responder("Fez o quê? Exemplo: /fiz pix  (ou /fiz pix; boleto)")
    if len(buscas) == 1 and buscas[0].lower() in _TUDO:  # "fiz tudo" nunca fecha item
        return NovoPedido(TaskType.LISTA_VER, {"pergunta_quais": True})
    return NovoPedido(TaskType.LISTA_CONCLUIR, {"buscas": buscas[:20]})


def comando_apagar(resto: str) -> Decisao:
    m = _RE_ID.match(resto.strip())
    if m:
        return NovoPedido(TaskType.LISTA_APAGAR, {"ids": [int(m.group(1))]})
    buscas = _partes(resto)
    if not buscas:
        return Responder("Apagar o quê? Exemplo: /apagar pão  (ou /apagar pão; farmácia). Mande /hoje para ver a lista")
    if len(buscas) == 1 and buscas[0].lower() in _TUDO:  # "apagar tudo" nunca limpa a lista de uma vez
        return Responder("Para não apagar nada sem querer, diga quais itens. Exemplo: /apagar pão; farmácia")
    return NovoPedido(TaskType.LISTA_APAGAR, {"buscas": buscas[:20]})


def comando_naofiz(resto: str) -> Decisao:
    if not resto.strip():
        return Responder("Qual item? Exemplo: /naofiz boleto")
    return NovoPedido(TaskType.LISTA_REABRIR, {"busca": resto.strip()[:200]})


def fazer_adiar(hoje: Callable[[], date]) -> Callable[[str], Decisao]:
    def adiar(resto: str) -> Decisao:
        busca, _, quando = resto.partition("|")
        if not busca.strip():
            return Responder("Qual item? Exemplo: /adiar boleto  (vai para amanhã) ou /adiar boleto | 28/11")
        para = ""
        if quando.strip():
            d = _data(quando.strip(), hoje())
            if d is None:
                return Responder("Data em formato estranho. Use dd/mm, dd/mm/aaaa ou AAAA-MM-DD.")
            para = d.isoformat()
        return NovoPedido(TaskType.LISTA_ADIAR, {"busca": busca.strip()[:200], "para": para})
    return adiar


def comando_repetir(resto: str) -> Decisao:
    if not resto.strip():
        return Responder("O quê? Exemplo: /repetir tomar remédio todo dia às 20h")
    rep = repeticao(resto) or repeticao(resto + " todo dia")
    if rep is None:
        return Responder("Não entendi. Exemplo: /repetir tomar remédio todo dia às 20h")
    return NovoPedido(TaskType.LISTA_REPETIR, rep)


def comando_espera(resto: str) -> Decisao:
    busca, _, motivo = resto.partition("|")
    if not busca.strip():
        return Responder("Qual tarefa? Exemplo: /espera consertar a máquina | esperando o técnico")
    return NovoPedido(TaskType.LISTA_ESPERA, {"busca": busca.strip()[:200], "motivo": motivo.strip()[:200]})


def comando_retomar(resto: str) -> Decisao:
    if not resto.strip():
        return Responder("Qual tarefa volta? Exemplo: /retomar consertar a máquina")
    return NovoPedido(TaskType.LISTA_ESPERA, {"busca": resto.strip()[:200], "retomar": True})


def comando_prioridade(resto: str) -> Decisao:
    busca, _, qual = resto.partition("|")
    prio = entender_prioridade(qual) if qual.strip() else None
    if not busca.strip() or prio is None:
        return Responder("Exemplo: /prioridade pagar boleto | alta  (alta 🔴, média 🟡, baixa 🟢 ou nenhuma)")
    return NovoPedido(TaskType.LISTA_PRIORIDADE, {"busca": busca.strip()[:200], "prioridade": prio})


def comando_urgente(resto: str) -> Decisao:
    if not resto.strip():
        return Responder("Qual tarefa é urgente? Exemplo: /urgente pagar boleto")
    return NovoPedido(TaskType.LISTA_PRIORIDADE, {"busca": resto.strip()[:200], "prioridade": "alta"})


def fazer_comando_etiqueta(tirar: bool) -> Callable[[str], Decisao]:
    def etiqueta(resto: str) -> Decisao:
        busca, _, tags = resto.partition("|")
        nomes = etiquetas_da_lista(tags)
        if not busca.strip() or not nomes:
            return Responder("Exemplo: /etiqueta lavar o quintal | casa  (tirar: /tiraretiqueta lavar o quintal | "
                             "casa). Também dá para escrever junto: \"anota lavar o quintal #casa\"")
        return NovoPedido(TaskType.LISTA_ETIQUETA, {"busca": busca.strip()[:200], "etiquetas": nomes[:10],
                                                    "tirar": tirar})
    return etiqueta


def comando_parar(resto: str) -> Decisao:
    if not resto.strip():
        return Responder("Parar o quê? Mande \"recorrentes\" para ver o que se repete.")
    return NovoPedido(TaskType.LISTA_PARAR, {"busca": resto.strip()[:200]})


# ---------------------------------------------------------------- lembrete e lista: a mesma coisa
def unificar(d: Decisao, agora: Optional[datetime]) -> Decisao:
    """Lembrete, tarefa e item da lista são a mesma coisa para o usuário (decisão de 25/11/2026):
    - com hora: lembrete (item na lista + alarme no Google Agenda); sem dia = hoje, ou amanhã se a hora passou;
    - sem hora: só item da lista, no dia dito (ou hoje)."""
    if agora is None or not isinstance(d, NovoPedido) or d.task_type is not TaskType.CREATE_REMINDER:
        return d
    p = d.payload
    if not p.get("time"):
        return NovoPedido(TaskType.LISTA_ADICIONAR, {"itens": [str(p.get("description", ""))[:300]],
                                                      "dia": str(p.get("date") or "")}, priority=d.priority)
    if p.get("date"):
        return d
    try:
        h, m = (int(x) for x in str(p["time"]).split(":")[:2])
    except ValueError:
        return d
    dia = agora.date() if (h, m) > (agora.hour, agora.minute) else agora.date() + timedelta(days=1)
    return NovoPedido(d.task_type, {**p, "date": dia.isoformat()}, priority=d.priority)


# ---------------------------------------------------------------- frases sem IA
_RE_FIZ = re.compile(r"^(?:ja\s+)?(?:fiz|terminei|conclui|paguei|mandei|enviei|liguei)\b\s*(.*)$")
_RE_ANOTA = re.compile(r"^(?:anota(?:r)?|adiciona(?:r)?|add|(?:coloca|poe|bota)\s+na\s+lista)\b\s*:?\s*(.+)$")
_RE_NAOFIZ = re.compile(r"^(?:nao\s+fiz|desmarca)\b\s*(.+)$")
# só com "da lista" no fim: "apaga o arquivo" nunca vira apagar da lista (nem o contrário)
_RE_APAGAR = re.compile(r"^(?:apag[ae]r?|tira(?:r)?|remove(?:r)?|exclui(?:r)?|delet[ae]r?)\s+(.+?)\s+da\s+(?:minha\s+)?lista$")
_ARTIGOS = re.compile(r"^(?:o|a|os|as|do|da|de|no|na)\s+")
# ⏸️ em espera e prioridade (P-55 etapa 2, 30/11/2026)
_MOTIVO = r"(?:\s+((?:porque|pq|por que|esperando|aguardando|ate|depende de|dependendo de|por causa d[oae])\s+.+))?"
_RE_ESPERA_POR = re.compile(r"^(?:pausa|pausar|deixa|deixar|coloca|colocar|poe|por|bota|botar)\s+(.+?)\s+em\s+"
                            rf"(?:espera|pausa|stand by|standby){_MOTIVO}$")
_RE_ESPERA_ESTA = re.compile(r"^(.+?)\s+(?:ta|esta|fica|ficou|vai ficar)\s+em\s+(?:espera|pausa|stand by|standby)"
                             rf"{_MOTIVO}$")
_RE_RETOMA = re.compile(r"^(?:retoma|retomar|despausa|despausar|continua|continuar)\s+(.+?)(?:\s+da\s+espera)?$|"
                        r"^(?:tira|tirar|volta|voltar)\s+(.+?)\s+da\s+(?:espera|pausa)$")
_RE_URGENTE = re.compile(r"^(.+?)\s+(?:e|eh|ficou|virou)\s+(?:muito\s+)?(?:urgente|prioridade|importante|prioritari[oa])$")
_RE_SEM_PRESSA = re.compile(r"^(.+?)\s+(?:nao e urgente|e sem pressa|sem pressa|pode esperar|pode ficar pra depois|"
                            r"e prioridade baixa)$")


def _trecho(original: str, t: str, m: re.Match, grupo: int, sem_artigo: bool = True) -> str:
    """O grupo `grupo` da frase limpa, com os acentos do original (as mesmas palavras, na mesma posição)."""
    if m.group(grupo) is None:
        return ""
    palavras = [w for w in original.split() if _limpar(w)]
    ini, fim = len(t[:m.start(grupo)].split()), len(t[:m.end(grupo)].split())
    trecho = " ".join(palavras[ini:fim]).strip(" .!,;:")
    return (_ARTIGOS.sub("", trecho) if sem_artigo else trecho).strip()


def _itens(texto: str) -> list[str]:
    partes = re.split(r"\s*(?:[;,\n]|\be\b)\s*", texto)
    return [_ARTIGOS.sub("", p).strip(" .!") for p in partes if p.strip(" .!")]


# ---- repetição: "tomar remédio todo dia às 20h", "toda segunda e quarta 9h academia"
_DIAS_NOMES = {"segunda": 0, "seg": 0, "terca": 1, "ter": 1, "quarta": 2, "qua": 2, "quinta": 3, "qui": 3,
               "sexta": 4, "sex": 4, "sabado": 5, "sab": 5, "domingo": 6, "dom": 6}
_RE_REP_GRUPO = re.compile(r"\b(?:todo\s+dia|todos\s+os\s+dias|diariamente|toda\s+noite|toda\s+manha|"
                           r"(?:em\s+)?dias?\s+ute?is|(?:todo\s+)?dia\s+util|(?:de\s+)?segunda\s+a\s+sexta|(?:todo\s+)?fim\s+de\s+semana|"
                           r"tod[oa]s?\s+(?:as?\s+|os?\s+)?(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)s?"
                           r"(?:\s*(?:,|e)\s*(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)s?)*(?:\s+feira)?)\b")
_RE_HORA_LIVRE = re.compile(r"\b(?:as\s+|a\s+partir\s+das\s+)?([01]?\d|2[0-3])\s*(?:h|:|horas?\b)\s*([0-5]\d)?\b")
_RE_PREFIXO = re.compile(r"^(?:eu\s+)?(?:preciso\s+(?:de\s+)?|tenho\s+que\s+|me\s+lembr[ae]\s+(?:de\s+)?|"
                         r"lembrar\s+(?:de\s+)?|lembra\s+(?:de\s+)?|quero\s+)")
_RE_PARAR = re.compile(r"^(?:para(?:r)?\s+(?:de\s+)?(?:lembrar|repetir)|nao\s+(?:precisa\s+)?(?:mais\s+)?"
                       r"(?:lembrar|repetir)|tira\s+da\s+rotina|cancela(?:r)?\s+(?:a\s+)?(?:rotina|repeticao))"
                       r"\s+(?:de\s+|do\s+|da\s+|o\s+|a\s+)?(.+)$")


def _dias_de(trecho: str) -> list[int]:
    if re.search(r"dias?\s+ute?is|dia\s+util|segunda\s+a\s+sexta", trecho):
        return [0, 1, 2, 3, 4]
    if "fim de semana" in trecho:
        return [5, 6]
    achados = sorted({n for nome, n in _DIAS_NOMES.items() if len(nome) > 3 and re.search(rf"\b{nome}", trecho)})
    return achados or list(range(7))


def repeticao(texto: str) -> Optional[dict]:
    """'tomar remédio todo dia às 20h' -> {'texto': 'tomar remédio', 'hora': '20:00', 'dias': [0..6]}."""
    t = _limpar(texto, manter=":")  # mantém "20:30"
    m = _RE_REP_GRUPO.search(t)
    if not m:
        return None
    dias = _dias_de(m.group(0))
    resto = (t[:m.start()] + " " + t[m.end():])
    hora = ""
    mh = _RE_HORA_LIVRE.search(resto)
    if mh:
        hora = f"{int(mh.group(1)):02d}:{mh.group(2) or '00'}"
        resto = resto[:mh.start()] + " " + resto[mh.end():]
    # o texto volta com acento: pega as palavras do original que sobraram (mesma ordem)
    sobra = set(resto.split())
    palavras = [w for w in texto.split() if _limpar(w, manter=":") and _limpar(w, manter=":") in sobra]
    limpo = _RE_PREFIXO.sub("", _limpar(" ".join(palavras)))
    corte = len(_limpar(" ".join(palavras)).split()) - len(limpo.split())
    final = " ".join(palavras[corte:]).strip(" ,.;:-")
    if not final:
        return None
    return {"texto": final[:300], "hora": hora, "dias": dias}


def frase_repeticao(texto: str) -> Optional[NovoPedido]:
    """'X todo dia às 20h' -> pedido de repetir (pergunta e 'para de lembrar' ficam de fora). Ordem 10: antes de tudo."""
    if "?" in texto or _RE_PARAR.match(_limpar(texto)):
        return None
    rep = repeticao(texto)
    return NovoPedido(TaskType.LISTA_REPETIR, rep) if rep is not None else None


def frase_rapida(texto: str) -> Optional[str]:
    """'Já fiz o pix e o boleto' -> '/fiz pix; boleto'. None = não é frase simples (segue para a conversa)."""
    if len(texto) > 200 or "?" in texto:
        return None
    t = _limpar(texto)
    m = _RE_PARAR.match(t)
    if m:
        return "/parar " + m.group(1)
    original = " ".join(texto.split())
    m = _RE_FIZ.match(t)
    if m:
        resto = m.group(1)
        if resto in ("tudo", "td", "ja tudo"):
            return "/fiz tudo"
        if not resto:
            return None
        # usa o texto original (com acento) cortando as mesmas palavras do começo
        corte = len(original.split()) - len(resto.split())
        return "/fiz " + "; ".join(_itens(" ".join(original.split()[corte:])))
    m = _RE_APAGAR.match(t)
    if m:
        meio = original.split()[1:1 + len(m.group(1).split())]  # o texto original (com acento) logo após o verbo
        return "/apagar " + "; ".join(_itens(" ".join(meio)))
    m = _RE_ESPERA_POR.match(t) or _RE_ESPERA_ESTA.match(t)
    if m:
        motivo = _trecho(original, t, m, 2, sem_artigo=False)  # "esperando o técnico" fica inteiro
        return f"/espera {_trecho(original, t, m, 1)}" + (f" | {motivo}" if motivo else "")
    m = _RE_RETOMA.match(t)
    if m:
        return "/retomar " + _trecho(original, t, m, 1 if m.group(1) is not None else 2)
    if not _RE_ANOTA.match(t):  # "anota X sem pressa" é tarefa NOVA com prioridade baixa, não mudança
        m = _RE_SEM_PRESSA.match(t)
        if m:
            return f"/prioridade {_trecho(original, t, m, 1)} | baixa"
        m = _RE_URGENTE.match(t)
        if m:
            return f"/prioridade {_trecho(original, t, m, 1)} | alta"
    m = _RE_NAOFIZ.match(t)
    if m:
        corte = len(original.split()) - len(m.group(1).split())
        return "/naofiz " + _ARTIGOS.sub("", " ".join(original.split()[corte:]))
    m = _RE_ANOTA.match(t)
    if m:
        corte = len(original.split()) - len(m.group(1).split())
        return "/lista " + "; ".join(_itens(" ".join(original.split()[corte:]).lstrip(":")))
    return None


# ---- etiquetas, filtros e projetos (P-55 etapas 3 e 4)
_RE_SO_TAG = re.compile(r"^#([^\s#]+)$")
_RE_PROJETO_ITENS = re.compile(r"^(?:novo\s+)?projeto\s+([^:]{1,80}?)\s*:\s*(.+)$", re.I | re.S)
_RE_NO_PROJETO = re.compile(r"^(?:anota|anotar|adiciona|adicionar|add|coloca|colocar|p[oõ]e|por|p[oô]r|bota|botar|"
                            r"inclui|incluir)\s+(.+?)\s+(?:no|ao|pro|para\s+o|pra\s+o)\s+projeto\s+(.+)$", re.I)
_RE_POR_TAG = re.compile(r"^(?:p[oõ]e|coloca|bota|etiqueta|marca)\s+((?:#[^\s#]+\s*)+?)\s*(?:em|no|na|nos|nas)\s+"
                         r"(.+)$", re.I)
_RE_VER_PROJETO = re.compile(r"^(?:o\s+|meu\s+)?projeto\s+(?:d[aoe]\s+)?(.+)$")
_RE_TAREFAS_DA = re.compile(r"^(?:tarefas|coisas|afazeres|so|o que tem|o que falta)\s+(?:d[aoe]s?|com|pra|para|na|no)"
                            r"\s+(\S+)$")
_FRASES_URGENTES = {"urgentes", "tarefas urgentes", "so urgentes", "so as urgentes", "o que e urgente",
                    "o que esta urgente", "as urgentes"}
_FRASES_ESPERA = {"em espera", "tarefas em espera", "o que esta em espera", "o que ta em espera",
                  "o que esta parado", "o que ta parado"}
_ATALHOS_PROJETOS = ("projetos", "meus projetos", "ver projetos")
_ATALHOS_ETIQUETAS = ("etiquetas", "minhas etiquetas", "categorias", "minhas categorias")


# ---------------------------------------------------------------- ficha
_ATALHOS_HOJE = ("hoje", "lista", "lista do dia", "minha lista", "o que falta", "oq falta", "que falta", "tarefas")
_ATALHOS_RECORRENTES = ("recorrentes", "repeticoes", "minha rotina", "o que se repete")


class ModuloLista(Modulo):
    nome = "lista"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.CREATE_REMINDER, "lembrete", simples=True),
             Tipo(TaskType.LISTA_VER, "lista do dia", simples=True),
             Tipo(TaskType.LISTA_ADICIONAR, "anotar na lista", simples=True),
             Tipo(TaskType.LISTA_CONCLUIR, "marcar como feito", simples=True),
             Tipo(TaskType.LISTA_REABRIR, "reabrir item da lista", simples=True),
             Tipo(TaskType.LISTA_ADIAR, "adiar item da lista", simples=True),
             Tipo(TaskType.LISTA_APAGAR, "apagar item da lista", simples=True),
             Tipo(TaskType.LISTA_REPETIR, "coisa que se repete", simples=True),
             Tipo(TaskType.LISTA_PARAR, "parar de repetir", simples=True),
             Tipo(TaskType.LISTA_ESPERA, "em espera", simples=True),
             Tipo(TaskType.LISTA_PRIORIDADE, "prioridade", simples=True),
             Tipo(TaskType.LISTA_ETIQUETA, "etiqueta", simples=True))

    def __init__(self, lista, relogio: Callable[[], datetime], tarefas: dict, avisa_na_hora: bool = False,
                 compras: Optional[ListaDia] = None):
        self.lista, self.relogio, self._tarefas = lista, relogio, tarefas
        self.compras = compras  # só leitura, para o 📋 HOJE mostrar as compras junto
        self._materializado: Optional[date] = None
        # P-53 (30/11/2026): sem o módulo agenda, o lembrete com hora toca aqui, pelo Telegram
        self.avisa_na_hora = avisa_na_hora
        self.avisar: Optional[Callable[[str], object]] = None
        hoje = lambda: relogio().date()  # noqa: E731
        onde = "aviso aqui no Telegram na hora" if avisa_na_hora else "lembrete no Google Agenda"
        alarme = "aviso na hora" if avisa_na_hora else "alarme"
        # ordem 20: antes das compras (25), para "adiciona bolo no projeto festa" não ir para o mercado
        self.frases = (Frase(10, frase_repeticao), Frase(20, self.frase_organizar), Frase(30, frase_rapida))
        self.comandos = (
            Comando("lembrete", fazer_lembrete(hoje),
                    ajuda=f"/lembrete 25/11 09:00 ligar pro contador — {onde}"),
            Comando("hoje", comando_hoje, ajuda="/hoje — a lista do dia", atalhos=_ATALHOS_HOJE),
            Comando("lista", comando_lista, ajuda="/lista pagar pix; ligar pro contador — anota na lista"),
            Comando("fiz", comando_fiz, ajuda="/fiz pix — marca como feito; /naofiz pix — reabre; /adiar pix "
                    "[| 28/11] — empurra (padrão: amanhã)"),
            Comando("naofiz", comando_naofiz),
            Comando("apagar", comando_apagar, ajuda="/apagar pão — tira da lista sem marcar feito (também /delete "
                    "ou \"apaga o pão da lista\")"),
            Comando("delete", comando_apagar),
            Comando("adiar", fazer_adiar(hoje)),
            Comando("repetir", comando_repetir, ajuda=f"tomar remédio todo dia às 20h — repete (lista + {alarme}); "
                    "/recorrentes — o que se repete; parar de lembrar remédio — para"),
            Comando("parar", comando_parar),
            Comando("espera", comando_espera,
                    ajuda="/espera consertar máquina | esperando o técnico — ⏸️ em espera (depende de alguém ou de "
                          "algo); /retomar consertar máquina — volta para as pendentes"),
            Comando("retomar", comando_retomar),
            Comando("prioridade", comando_prioridade,
                    ajuda="/prioridade pagar boleto | alta — 🔴 alta, 🟡 média, 🟢 baixa ou nenhuma; /urgente "
                          "pagar boleto; ao anotar: \"anota urgente pagar boleto\""),
            Comando("urgente", comando_urgente),
            Comando("projeto", self.comando_projeto,
                    ajuda="/projeto Festa da Sofia: convites; bolo; decoração — 📁 projeto com etapas e progresso "
                          "▰▰▱; /projeto festa — mostra; /projetos — todos (também \"projeto X: a, b\" e "
                          "\"adiciona X no projeto Y\")"),
            Comando("projetos", lambda _r: self._tela(tela_projetos(self.lista)), atalhos=_ATALHOS_PROJETOS),
            # submenu ☐ Tarefas do 📋 HOJE (01/12/2026): só as tarefas, com ☑️ para marcar e ⬅️ Voltar
            Comando("tarefas", lambda _r: self._tela(tela_hoje(self.lista, self.relogio(), so_tarefas=True))),
            Comando("ver", self.comando_ver,
                    ajuda="/ver casa — só as tarefas com #casa; /ver urgentes; /ver espera (ou mande só \"#casa\")"),
            Comando("etiqueta", fazer_comando_etiqueta(False),
                    ajuda="#etiqueta: escreva junto ao anotar (\"anota lavar o quintal #casa\") ou /etiqueta lavar o "
                          "quintal | casa; /tiraretiqueta X | casa; /etiquetas — as que você usa"),
            Comando("tiraretiqueta", fazer_comando_etiqueta(True)),
            Comando("etiquetas", self.comando_etiquetas, atalhos=_ATALHOS_ETIQUETAS),
            Comando("recorrentes", lambda _r: Responder(texto_recorrentes(self.lista)), atalhos=_ATALHOS_RECORRENTES),
        )

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloLista":
        cfg, lista = servicos.cfg, servicos.lista
        # agenda desligada (instalação da Renata): nada vai ao Google; o aviso da hora sai pelo Telegram
        # sem Google montado (nuvem: cada um conecta o seu) é o mesmo caso: lembrete na lista, aviso na hora
        sem_agenda = "agenda" in cfg.modulos_desligados or (servicos.integracoes or {}).get("agenda") is None
        agenda = None if sem_agenda else servicos.integracoes["agenda"]
        hoje = lambda: servicos.relogio().date()  # noqa: E731
        tarefas = {TaskType.CREATE_REMINDER: TarefaLembrete(agenda, cfg.vault, cfg.fuso, lista=lista),
                   **tarefas_repetir(lista, agenda, cfg.fuso, aviso_telegram=sem_agenda),
                   **tarefas_lista(lista, hoje=hoje)}
        compras = None if "compras" in cfg.modulos_desligados else ListaDia(cfg.pasta_estado, nome="compras.json")
        return cls(lista, servicos.relogio, tarefas, avisa_na_hora=sem_agenda, compras=compras)

    def ligar(self, ligacoes: Ligacoes) -> None:
        self.avisar = ligacoes.avisar_dono

    def tarefas(self):
        return dict(self._tarefas)

    # ------------------------------------------------------------ telas (só leem; respondem na hora)
    @staticmethod
    def _tela(tela: tuple) -> Responder:
        texto, botoes = tela
        return Responder(texto, botoes=tuple(botoes))

    def comando_projeto(self, resto: str) -> Decisao:
        m = _RE_ID.match(resto.strip())
        nome, sep, itens = resto.partition(":")
        nome = " ".join(nome.split())
        if m:  # botão 📁 de /projetos: "/projeto id:7" abre o projeto da subtarefa 7
            item = self.lista.item(int(m.group(1)))
            if item is None or not item.projeto:
                return Responder("Não achei esse projeto. Mande /projetos para ver todos.")
            return self._tela(tela_projeto(self.lista, item.projeto))
        if not nome:
            return Responder("Exemplo: /projeto Festa da Sofia: convites; bolo; decoração  (ou /projetos)")
        if sep:
            etapas = _partes(itens)
            if not etapas:
                return Responder(f"Quais etapas? Exemplo: /projeto {nome}: etapa 1; etapa 2")
            return NovoPedido(TaskType.LISTA_ADICIONAR, {"itens": etapas[:20], "projeto": nome[:80]})
        achado = self.lista.achar_projeto(nome)
        if achado is None:
            existentes = list(self.lista.projetos())
            outros = ("\nSeus projetos: " + ", ".join(existentes)) if existentes else ""
            return Responder(f"Não achei o projeto \"{nome}\". Para criar: /projeto {nome}: etapa 1; etapa 2{outros}")
        return self._tela(tela_projeto(self.lista, achado))

    def comando_ver(self, resto: str) -> Decisao:
        uso = self.lista.etiquetas_em_uso()
        lista_tags = (" Etiquetas em uso: " + " ".join(f"#{e}" for e in uso)) if uso else ""
        f = resto.strip()
        if not f:
            return Responder("Exemplo: /ver casa (só #casa), /ver urgentes, /ver espera." + lista_tags)
        if normalizar(f).lstrip("#") not in FILTROS_ESPECIAIS:
            f = limpar_etiqueta(f)
            if f not in uso:
                return Responder(f"Nenhuma tarefa aberta com #{f}." + lista_tags)
        texto, botoes = tela_hoje(self.lista, self.relogio(), filtro=f)
        return Responder(texto, botoes=tuple(botoes + [("📋 Hoje", "l:v:h")]))

    def comando_etiquetas(self, _resto: str) -> Decisao:
        uso = self.lista.etiquetas_em_uso()
        if not uso:
            return Responder("🏷️ Nenhuma etiqueta ainda.\nPara usar, escreva # na tarefa: "
                             "\"anota lavar o quintal #casa\". Eu não crio etiqueta sozinho.")
        linhas = ["🏷️ Suas etiquetas", LINHA] + [f"#{e} · {k} {'tarefa' if k == 1 else 'tarefas'}"
                                                 for e, k in uso.items()]
        linhas += ["", "Toque para ver só as tarefas dela."]
        botoes = [(f"#{e}", f"l:e:{e}") for e in list(uso)[:8]] + [("📋 Hoje", "l:v:h")]
        return Responder("\n".join(linhas), botoes=tuple(botoes))

    def frase_organizar(self, texto: str) -> Optional[str]:
        """Frases das etapas 3 e 4, sem IA: '#casa', 'urgentes', 'tarefas da casa', 'projeto Festa: a, b',
        'adiciona X no projeto Y', 'projeto festa', 'põe #casa em lavar o quintal'."""
        if len(texto) > 300:
            return None
        original = " ".join(texto.split())
        t = _limpar(texto)
        if t in _FRASES_URGENTES:
            return "/ver urgentes"
        if t in _FRASES_ESPERA:
            return "/ver espera"
        m = _RE_SO_TAG.match(original)
        if m:
            return f"/ver {m.group(1)}"
        if "?" in texto:
            return None
        m = _RE_PROJETO_ITENS.match(original)
        if m:
            return f"/projeto {m.group(1).strip()}: " + "; ".join(_itens(m.group(2)))
        m = _RE_NO_PROJETO.match(original)
        if m:
            return f"/projeto {m.group(2).strip(' .!')}: " + "; ".join(_itens(m.group(1)))
        m = _RE_POR_TAG.match(original)
        if m:
            return f"/etiqueta {m.group(2).strip(' .!')} | {m.group(1).strip()}"
        m = _RE_VER_PROJETO.match(t)
        if m and self.lista.achar_projeto(m.group(1)):
            return f"/projeto {self.lista.achar_projeto(m.group(1))}"
        m = _RE_TAREFAS_DA.match(t)
        if m and limpar_etiqueta(m.group(1)) in self.lista.etiquetas_em_uso():
            return f"/ver {m.group(1)}"
        return None

    def ajustar(self, d: Decisao) -> Decisao:
        """Vale para comando, frase e Haiku: lembrete sem hora vira item; ver a lista responde na hora (sem REQ)."""
        agora = self.relogio()
        d = unificar(d, agora)
        if isinstance(d, NovoPedido) and d.task_type is TaskType.LISTA_VER:
            topo = ("Tudo o quê? Me diga o que você fez (ex.: \"fiz o pix e o boleto\"). Nada foi fechado.\n\n"
                    if d.payload.get("pergunta_quais") else "")
            # 📋 HOJE (30/11/2026): tarefas e compras juntas, por estado (pedido da Renata)
            texto, botoes = tela_hoje(self.lista, agora, self.compras)
            return Responder(topo + texto, botoes=tuple(botoes))
        return d

    def materializar(self) -> int:
        """Uma vez por dia (e ao ligar): põe na lista de hoje o que se repete hoje."""
        hoje = self.relogio().date()
        if self._materializado == hoje:
            return 0
        novos = self.lista.materializar(hoje, self.relogio())
        self._materializado = hoje
        return len(novos)

    def avisar_na_hora(self) -> int:
        """Manda no Telegram os itens de hoje cuja hora chegou, um aviso por item (P-53). Marca antes de mandar:
        se o envio falhar, perde-se um aviso, mas nunca chegam dez iguais. O item continua na lista."""
        if not self.avisa_na_hora or self.avisar is None:
            return 0
        agora = self.relogio()
        itens = self.lista.para_avisar(agora)
        for i in itens:
            self.lista.marcar_avisado(i.id, agora)
            atraso = (agora.hour * 60 + agora.minute) - (int(i.hora[:2]) * 60 + int(i.hora[3:5]))
            quando = f" (era às {i.hora})" if atraso > 10 else ""  # motor estava desligado na hora certa
            self.avisar(f"⏰ Lembrete{quando}: {i.texto}\nQuando fizer, me diga \"fiz\".")
        return len(itens)

    def rodada(self) -> None:
        self.materializar()
        self.avisar_na_hora()


__all__ = ["ModuloLista", "unificar", "repeticao", "frase_repeticao", "frase_rapida"]
