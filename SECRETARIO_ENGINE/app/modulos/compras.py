"""Módulo: lista de compras (pedido da Renata, 30/11/2026). Separada da lista de tarefas, mostrada por seção do
mercado. O trabalho fica em `app/lista/compras.py` (seções e texto) e `app/workers/tarefas_compras.py`.

- `/compras` mostra; `/compras leite; pão` põe; `/comprei leite` (ou "comprei tudo") vai pro carrinho; `/tirar leite`.
- Frases entendidas sem IA (ordem 25: antes da lista de tarefas, depois da repetição):
  - com "lista de compras" escrito: sempre compras ("põe sabão na lista de compras");
  - "comprar X", "acabou o X", "falta X": compras se algum item é produto conhecido ("comprar leite");
    "comprar passagem" não é produto conhecido e segue para a conversa, que decide pelo /ajuda;
  - "anota pão e leite": compras só se TODOS os itens são produtos ("anota pagar boleto" fica na lista de tarefas);
  - "comprei X": só se X está na lista de compras (ou "comprei tudo").
  - Frase com hora ("comprar pão às 18h") não é pega aqui: é lembrete.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Callable, Optional

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder, _limpar
from app.lista.compras import e_produto, texto_compras
from app.lista.lista_dia import ListaDia, normalizar
from app.modulos.base import Comando, Frase, Modulo, Servicos, Tipo
from app.workers.tarefas_compras import tarefas_compras

MAX_BOTOES_COMPRAS = 12
_RE_ID = re.compile(r"^id:(\d+)$")
_TUDO = {"tudo", "td", "todos", "todas", "tudo ja", "a lista toda", "a lista", "tudo da lista"}
_ARTIGOS = re.compile(r"^(?:o|a|os|as|um|uma|uns|umas|mais)\s+", re.I)
_FIM_INUTIL = re.compile(r"\s+(?:amanha|hoje|depois|mais tarde|no mercado|na feira|na padaria|na farmacia|"
                         r"no sacolao|no hortifruti|pra casa|para casa|pra semana|por favor|pf|pfv)$")
_TEM_HORA = re.compile(r"\b(?:[01]?\d|2[0-3])\s*(?:h|:[0-5]\d|horas?)\b|\bas\s+\d")

_VERBO_POR = r"(?:anota|anotar|coloca|colocar|poe|por|bota|botar|adiciona|adicionar|add|inclui|incluir|acrescenta)"
_RE_POR_NA_LISTA = re.compile(rf"^{_VERBO_POR}\s+(?:ai\s+|la\s+)?(.+?)\s+(?:na|pra|para a|a)\s+(?:minha\s+)?lista\s+"
                              r"(?:de|das|do)\s+(?:compras?|mercado|feira)$")
_RE_LISTA_DOIS_PONTOS = re.compile(r"^(?:lista de compras?|compras)\s+(.+)$")
_RE_COMPRAR = re.compile(r"^(?:(?:me\s+)?lembr[ae]r?\s+de\s+|(?:eu\s+)?(?:preciso|precisamos|tenho que|temos que|"
                         r"tem que|vou|quero|vamos)\s+(?:de\s+)?)?(?:comprar|compra)\s+(.+)$")
_RE_ACABOU_ANTES = re.compile(r"^(?:ja\s+)?(?:acabou|acabaram|ta acabando|esta acabando|tao acabando|estao acabando|"
                              r"faltou|faltaram|falta|faltam|ta faltando|esta faltando)\s+(.+)$")
_RE_ACABOU_DEPOIS = re.compile(r"^(.+?)\s+(?:acabou|acabaram|ta acabando|esta acabando|tao acabando|estao acabando)$")
_RE_ANOTA = re.compile(rf"^{_VERBO_POR}\s*(.+)$")
_RE_COMPREI = re.compile(r"^(?:ja\s+)?(?:comprei|compramos|peguei)\s+(.+)$")
_RE_TIRAR = re.compile(r"^(?:tira|tirar|apaga|apagar|remove|remover|exclui|excluir|risca|riscar)\s+(.+?)\s+da\s+"
                       r"(?:minha\s+)?lista\s+(?:de|das|do)\s+(?:compras?|mercado|feira)$")


def _partes(texto: str) -> list[str]:
    """'leite, pão e 2 kg de arroz' -> ['leite', 'pão', '2 kg de arroz'] (sem artigo no começo)."""
    saida = []
    for p in re.split(r"\s*(?:[;,\n]|\se\s)\s*", f" {texto} "):
        p = _ARTIGOS.sub("", p.strip(" .!?:-")).strip(" .!?:-")
        if p:
            saida.append(p)
    return saida


def _original(texto: str, t: str, m: re.Match, grupo: int = 1) -> str:
    """O trecho do grupo, com os acentos do original (corta as mesmas palavras do começo e do fim)."""
    palavras = [w for w in texto.split() if _limpar(w)]
    ini = len(t[:m.start(grupo)].split())
    fim = len(t[:m.end(grupo)].split())
    return " ".join(palavras[ini:fim])


def _limpar_fim(t: str) -> str:
    anterior = None
    while anterior != t:
        anterior, t = t, _FIM_INUTIL.sub("", t)
    return t


def fazer_frase(compras: ListaDia) -> Callable[[str], Optional[Decisao]]:
    def entender(texto: str) -> Optional[Decisao]:
        if len(texto) > 300 or "?" in texto:
            return None
        t = _limpar(texto)
        if _TEM_HORA.search(t):  # "comprar pão às 18h" é lembrete
            return None

        def itens(m: re.Match) -> list[str]:
            trecho = _original(texto, t, m)
            corte = len(trecho.split()) - len(_limpar_fim(_limpar(trecho)).split())
            if corte:
                trecho = " ".join(trecho.split()[:-corte])
            return _partes(trecho)[:30]

        m = _RE_TIRAR.match(t)
        if m:
            return NovoPedido(TaskType.COMPRAS_TIRAR, {"buscas": itens(m)})
        m = _RE_POR_NA_LISTA.match(t)  # "lista de compras" escrito: sempre compras
        if m and itens(m):
            return NovoPedido(TaskType.COMPRAS_ADICIONAR, {"itens": itens(m)})
        m = _RE_LISTA_DOIS_PONTOS.match(t)  # "compras: leite, pão" (mas não "compras do mês ficaram caras")
        if m and any(e_produto(i) for i in itens(m)):
            return NovoPedido(TaskType.COMPRAS_ADICIONAR, {"itens": itens(m)})
        m = _RE_COMPREI.match(t)
        if m:
            if _limpar(m.group(1)) in _TUDO:
                return NovoPedido(TaskType.COMPRAS_COMPREI, {"tudo": True})
            buscas = itens(m)
            if buscas and all(compras.buscar(b) for b in buscas):
                return NovoPedido(TaskType.COMPRAS_COMPREI, {"buscas": buscas})
            return None
        for regra in (_RE_COMPRAR, _RE_ACABOU_ANTES, _RE_ACABOU_DEPOIS):
            m = regra.match(t)
            if m:
                lista = itens(m)
                if lista and any(e_produto(i) for i in lista):
                    return NovoPedido(TaskType.COMPRAS_ADICIONAR, {"itens": lista})
                return None
        m = _RE_ANOTA.match(t)
        if m:
            lista = itens(m)
            if lista and all(e_produto(i) for i in lista):
                return NovoPedido(TaskType.COMPRAS_ADICIONAR, {"itens": lista})
        return None
    return entender


_ATALHOS_VER = ("compras", "lista de compras", "minha lista de compras", "a lista de compras", "lista do mercado",
                "o que falta comprar", "o que comprar", "o que tenho que comprar", "o que preciso comprar",
                "lista de mercado", "mercado", "supermercado")


class ModuloCompras(Modulo):
    nome = "compras"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.COMPRAS_ADICIONAR, "pôr na lista de compras", simples=True),
             Tipo(TaskType.COMPRAS_COMPREI, "comprado", simples=True),
             Tipo(TaskType.COMPRAS_TIRAR, "tirar da lista de compras", simples=True))

    def __init__(self, compras: ListaDia, relogio: Callable[[], datetime], tarefas: dict):
        self.compras, self.relogio, self._tarefas = compras, relogio, tarefas
        self.frases = (Frase(25, fazer_frase(compras)),)
        self.comandos = (
            Comando("compras", self._comando_compras, atalhos=_ATALHOS_VER,
                    ajuda="/compras leite; pão — lista de COMPRAS (mercado, farmácia, coisas da casa), separada da "
                          "lista de tarefas; /compras sozinho mostra a lista por seção do mercado"),
            Comando("comprei", self._comando_comprei,
                    ajuda="/comprei leite; pão — já comprou, vai pro carrinho (ou /comprei tudo); "
                          "/tirar leite — tira da lista de compras sem comprar"),
            Comando("tirar", self._comando_tirar),
        )

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloCompras":
        compras = ListaDia(servicos.cfg.pasta_estado, nome="compras.json")
        hoje: Callable[[], date] = lambda: servicos.relogio().date()  # noqa: E731
        return cls(compras, servicos.relogio, tarefas_compras(compras, hoje))

    def tarefas(self):
        return dict(self._tarefas)

    def tela(self) -> Responder:
        """A lista por seção + um botão 🧺 por item (toque = comprado; P-55 etapa 5)."""
        abertos = sorted(self.compras.abertos(), key=lambda i: normalizar(i.texto))
        botoes = [(f"🧺 {i.texto[:28]}", f"l:c:{i.id}") for i in abertos[:MAX_BOTOES_COMPRAS]]
        texto = texto_compras(self.compras, self.relogio().date())
        if botoes:
            texto += "\n\nToque no que já pegou 🧺"
            botoes.append(("🔄 Atualizar", "l:v:c"))
        return Responder(texto, botoes=tuple(botoes + [("⬅️ Voltar", "l:v:h")]))  # submenu do 📋 HOJE

    def _comando_compras(self, resto: str) -> Decisao:
        itens = _partes(resto)
        if not itens:
            return self.tela()
        return NovoPedido(TaskType.COMPRAS_ADICIONAR, {"itens": itens[:30]})

    def _comando_comprei(self, resto: str) -> Decisao:
        m = _RE_ID.match(resto.strip())
        if m:  # botão 🧺: "/comprei id:7"
            return NovoPedido(TaskType.COMPRAS_COMPREI, {"ids": [int(m.group(1))]})
        if _limpar(resto) in _TUDO:
            return NovoPedido(TaskType.COMPRAS_COMPREI, {"tudo": True})
        buscas = _partes(resto)
        if not buscas:
            return Responder("Comprou o quê? Exemplo: /comprei leite; pão  (ou /comprei tudo)")
        return NovoPedido(TaskType.COMPRAS_COMPREI, {"buscas": buscas[:30]})

    def _comando_tirar(self, resto: str) -> Decisao:
        buscas = _partes(resto)
        if not buscas or _limpar(resto) in _TUDO:
            return Responder("Tirar o quê da lista de compras? Exemplo: /tirar leite; pão")
        return NovoPedido(TaskType.COMPRAS_TIRAR, {"buscas": buscas[:30]})


__all__ = ["ModuloCompras", "fazer_frase"]
