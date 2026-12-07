"""Roteador: transforma uma mensagem numa decisão da lista fechada (Vault: 00_SISTEMA/FLUXO.md, Fluxo A).

- Comando exato ("/status") dispensa modelo: a tradução é direta e feita aqui.
- Texto livre: vai para `interpretar_livre` (um modelo pequeno, a partir da Fase 4/5). O modelo só
  TRADUZ; quem valida a ação contra o contrato e dá a permissão continua sendo o Python.
- Sem tradutor ligado, o texto livre recebe uma resposta honesta, e nada é executado.
Origem: escolha de ação (lista fechada) do nucleo.py da v2.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Union

from app.core.contracts import RE_REQUEST_ID, TaskType


@dataclass(frozen=True)
class Responder:
    """Resposta direta, sem criar pedido (ajuda, comando desconhecido). `botoes`: ((rótulo, callback), ...) que o
    Telegram mostra embaixo da mensagem (📋 HOJE com ☑️ para marcar feito; 30/11/2026)."""
    texto: str
    botoes: tuple = ()


@dataclass(frozen=True)
class Consultar:
    """Leitura (P0) respondida na hora: `qual` = 'status', 'pedidos' ou 'pedido'."""
    qual: str
    request_id: Optional[str] = None


@dataclass(frozen=True)
class NovoPedido:
    task_type: TaskType
    payload: dict[str, Any] = field(default_factory=dict)
    priority: str = "normal"


@dataclass(frozen=True)
class Conversar:
    """Maestro único (27/11/2026): texto livre vai para a conversa com memória (app/agents/conversa.py).
    Quem recebe (Telegram ou painel) põe na fila da conversa e responde quando ela terminar."""
    texto: str


Decisao = Union[Responder, Consultar, NovoPedido, Conversar]
Tradutor = Callable[[str], Decisao]

AJUDA_BASE = AJUDA = (
    "Secretário v3. Comandos:\n"
    "/status — contagem dos pedidos\n"
    "/status REQ-AAAAMMDD-NNNN — situação de um pedido\n"
    "/pedidos — os 10 pedidos mais recentes\n"
    "/teste <texto> — pedido de teste (P1: faz e avisa)\n"
    "/teste_aprovacao <texto> — pedido de teste que precisa do seu OK (P2)\n"
    "/autonomia — o que já posso fazer sem perguntar; /autonomia baixar <chave> — volta a perguntar\n"
)
# As linhas dos módulos (app/modulos/) entram aqui, entre a base e o fim (Roteador.texto_ajuda).
AJUDA_FIM = (
    "/novaconversa — esqueço a conversa e começo do zero (o Vault continua igual)\n"
    "Texto livre ou áudio: o Haiku traduz numa ação da lista (nada roda sem a regra do Python)\n"
    "/ajuda — esta lista"
)
# Com a conversa ligada (Maestro único), quem responde o texto livre é a conversa, não o Haiku.
AJUDA_FIM_CONVERSA = (
    "/novaconversa — esqueço a conversa e começo do zero (o Vault continua igual)\n"
    "Texto livre ou áudio: vai para a conversa, que responde e só sugere comandos desta lista "
    "(nada roda sem a regra do Python)\n"
    "/ajuda — esta lista"
)
AJUDA = AJUDA + AJUDA_FIM  # sem módulos; quem tem o roteador usa roteador.texto_ajuda()

SEM_FUNCAO = "Essa função não está ligada neste PC. Nada foi feito. Mande /ajuda para ver o que está ligado."
SEM_TRADUTOR = ("Recebi, mas ainda não entendo texto livre: isso chega com o Maestro (Fases 4 e 5). "
                "Nada foi executado. Mande /ajuda para ver os comandos.")

_RE_RID = re.compile(RE_REQUEST_ID.strip("^$"))


def _texto_de(resto: str, comando: str) -> Union[str, Responder]:
    texto = resto.strip()
    if not texto:
        return Responder(f"Faltou o texto. Exemplo: {comando} comprar café")
    if len(texto) > 500:
        return Responder("Texto longo demais para o teste (máximo 500 caracteres).")
    return texto


class Roteador:
    def __init__(self, interpretar_livre: Optional[Tradutor] = None):
        self.interpretar_livre = interpretar_livre
        self.conversa_ligada = False  # Maestro único: texto livre vira Conversar (em vez do Haiku)
        self._ajuda_modulos: list[str] = []         # linhas do /ajuda vindas dos módulos
        self._frases: list[tuple[int, int, Callable[[str], Any]]] = []  # (ordem, chegada, entender)
        self._ajustes: list[Callable[[Decisao], Decisao]] = []
        self.tipos_ligados: Optional[set] = None    # tipos com tarefa no motor (None = não confere)
        self.atalhos: dict[str, str] = dict(ATALHOS)  # palavras soltas; os módulos acrescentam as deles
        self._comandos: dict[str, Callable[[str], Decisao]] = {
            "ajuda": lambda _r: Responder(self.texto_ajuda()),
            "help": lambda _r: Responder(self.texto_ajuda()),
            "start": lambda _r: Responder(self.texto_ajuda()),
            "status": self._status,
            "pedidos": lambda _r: Consultar("pedidos"),
            "teste": lambda r: self._teste(r, TaskType.TEST_ECHO, "/teste"),
            "teste_aprovacao": lambda r: self._teste(r, TaskType.TEST_APPROVAL, "/teste_aprovacao"),
        }

    def registrar(self, comando: str, fazer: Callable[[str], Decisao], ajuda: str = "",
                  atalhos: tuple[str, ...] = ()) -> None:
        """Acrescenta um comando (cada um aponta para um tipo da lista fechada). `ajuda`: linha do /ajuda;
        `atalhos`: palavras soltas que viram este comando (comparadas sem acento e sem pontuação)."""
        self._comandos[comando.lower()] = fazer
        if ajuda:
            self._ajuda_modulos.append(ajuda.strip())
        for a in atalhos:
            chave = _limpar(a)
            if chave in self.atalhos and self.atalhos[chave] != f"/{comando.lower()}":
                raise ValueError(f"a palavra '{a}' já leva para {self.atalhos[chave]}")
            self.atalhos[chave] = f"/{comando.lower()}"

    def registrar_frase(self, ordem: int, entender: Callable[[str], Any]) -> None:
        """Texto livre entendido por regra fixa (de um módulo). Menor ordem roda antes; empate: quem chegou antes."""
        self._frases.append((ordem, len(self._frases), entender))
        self._frases.sort(key=lambda f: (f[0], f[1]))

    def registrar_ajuste(self, ajustar: Callable[[Decisao], Decisao]) -> None:
        """Ajuste que vale para toda decisão, de qualquer origem (comando, frase, Haiku)."""
        self._ajustes.append(ajustar)

    def texto_ajuda(self) -> str:
        """Comandos em ORDEM ALFABÉTICA (01/12/2026, pedido da Renata: "o /ajuda está desorganizado").
        As linhas sem barra (frases que eu entendo, #etiqueta) vão num bloco próprio no fim.
        Este texto também vai para a IA como manual: organizar não muda o tamanho (nem o gasto)."""
        fim = AJUDA_FIM_CONVERSA if self.conversa_ligada else AJUDA_FIM
        linhas = [x for x in AJUDA_BASE.splitlines()[1:] if x.strip()] + self._ajuda_modulos
        linhas += [x for x in fim.splitlines() if x.startswith("/")]
        livre = [x for x in fim.splitlines() if not x.startswith("/")]
        comandos = sorted((x for x in linhas if x.startswith("/")), key=_ordem_ajuda)
        frases = sorted((x for x in linhas if not x.startswith("/")), key=_ordem_ajuda)
        partes = ["📖 Ajuda do Secretário · Comandos de A a Z",
                  "Escreva o comando (com a barra) e o que vem depois dele. O texto após o — explica o que faz.",
                  "", *comandos]
        if frases:
            partes += ["", "Também entendo frases:", *frases]
        return "\n".join(partes + [""] + livre)

    def menu(self) -> list[list[str]]:
        """Os botões do MENU que levam a um comando ligado (sem o módulo, o botão some). Linha vazia sai."""
        def vale(botao: str) -> bool:
            destino = self.atalhos.get(_limpar(botao))
            return destino is not None and destino[1:] in self._comandos
        linhas = [[b for b in linha if vale(b)] for linha in MENU]
        return [linha for linha in linhas if linha]

    @property
    def comandos(self) -> list[str]:
        return sorted(self._comandos)

    def _status(self, resto: str) -> Decisao:
        resto = resto.strip().upper()
        if not resto:
            return Consultar("status")
        if _RE_RID.fullmatch(resto):
            return Consultar("pedido", resto)
        return Responder("Formato do pedido: REQ-AAAAMMDD-NNNN (ex.: REQ-20261124-0001).")

    @staticmethod
    def _teste(resto: str, tipo: TaskType, comando: str) -> Decisao:
        texto = _texto_de(resto, comando)
        if isinstance(texto, Responder):
            return texto
        return NovoPedido(tipo, {"texto": texto})

    def decidir(self, texto: str) -> Decisao:
        d = self._decidir(texto)
        if isinstance(d, Responder) and d.texto in (AJUDA, AJUDA_BASE + AJUDA_FIM_CONVERSA):  # ajuda sem módulos
            d = Responder(self.texto_ajuda())
        for ajustar in self._ajustes:
            d = ajustar(d)
        if isinstance(d, NovoPedido) and self.tipos_ligados is not None and d.task_type not in self.tipos_ligados:
            return Responder(SEM_FUNCAO)
        return d

    def _decidir(self, texto: str) -> Decisao:
        texto = (texto or "").strip()
        if not texto:
            return Responder("Mensagem vazia. Mande /ajuda para ver os comandos.")
        if texto.startswith("/"):
            cabeca, _, resto = texto[1:].partition(" ")
            comando = cabeca.split("@", 1)[0].lower()  # "/status@MeuBot" em grupo
            fazer = self._comandos.get(comando)
            if fazer is None:
                return Responder(f"Não conheço o comando /{comando}. Mande /ajuda.")
            return fazer(resto)
        atalho = self.atalhos.get(_limpar(texto))
        if atalho is not None:  # botão do menu ou palavra solta: sem barra e sem gastar o Haiku
            return self._decidir(atalho)
        for _ordem, _i, entender in self._frases:  # frases dos módulos, sem IA
            r = entender(texto)
            if isinstance(r, str):
                return self._decidir(r)
            if r is not None:
                return r
        if self.conversa_ligada:
            return Conversar(texto[:4000])
        if self.interpretar_livre is None:
            return Responder(SEM_TRADUTOR)
        return self.interpretar_livre(texto)


# Botões do menu fixo do Telegram (o texto do botão chega como mensagem) e palavras soltas
MENU = [["📋 Hoje", "📊 Status"], ["🔁 Rotinas", "❓ Ajuda"]]
ATALHOS = {
    "status": "/status", "pedidos": "/pedidos",
    "ajuda": "/ajuda", "menu": "/ajuda", "comandos": "/ajuda",
}  # as palavras dos módulos ficam no módulo (app/modulos/) e entram em Roteador.atalhos


def _ordem_ajuda(linha: str) -> str:
    """Chave da ordem alfabética do /ajuda: sem barra, #, acento nem maiúscula ('/Ética' fica no 'e')."""
    return _limpar(linha.lstrip("/#"))


def _limpar(texto: str, manter: str = "") -> str:
    """'📋 Hoje' / 'O que falta?' -> 'hoje' / 'o que falta' (sem emoji, acento, pontuação)."""
    import unicodedata
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(rf"[^a-z0-9 {re.escape(manter)}]+", " ", t)
    return " ".join(t.split())
