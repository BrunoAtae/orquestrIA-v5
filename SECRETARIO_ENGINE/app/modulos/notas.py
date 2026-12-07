"""Módulo: bloco de notas (pedido do usuário, 01/12/2026). Anotações longas por assunto, ditadas por áudio ou
escritas, guardadas no Vault de cada instalação (`01_MEMORIA/BLOCO_DE_NOTAS.md`).

- `/nota <assunto>: <texto>` guarda (P1) e devolve o texto inteiro que ficou anotado.
- `/notas` mostra os assuntos; `/notas <palavra>` mostra as notas do assunto (ou as notas com a palavra).
- Frases entendidas sem IA (ordem 5, antes de todas: "bloco de notas" escrito é sempre bloco de notas):
  "bloco de notas, mudanças que a Renata quer no Telegram, quero o menu maior", "anota no bloco de notas: ...",
  "nota: ...". Funciona igual por áudio, porque o áudio vira texto antes de chegar aqui.
O trabalho fica em `app/memory/bloco_notas.py` e `app/workers/tarefas_notas.py`.
"""
from __future__ import annotations

import re
from typing import Optional

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.memory.bloco_notas import GERAL, BlocoDeNotas, normal, separar
from app.modulos.base import Comando, Frase, Modulo, Servicos, Tipo
from app.workers.tarefas_jarvis import LIMITE_TELEGRAM
from app.workers.tarefas_notas import MAX_NOTA, TarefaNotaAnotar

_VERBO = r"(?:anot[ae]r?|coloc[ae]r?|p[oõ]e|p[oô]r|bot[ae]r?|salv[ae]r?|guard[ae]r?|escrev[ae]r?)"
_RE_BLOCO = re.compile(rf"^\s*(?:(?:me\s+)?{_VERBO}\s+(?:(?:isso|isto|aqui)\s+)?(?:no|em|n[oa]\s+meu)\s+(?:meu\s+)?)?"
                       r"bloco\s+de\s+notas?\b[\s,.:;!\-–—]*(.*)$", re.I | re.S)
_RE_NOTA = re.compile(r"^\s*(?:nova\s+)?nota\s*:\s*(.+)$", re.I | re.S)
_ATALHOS_VER = ("notas", "minhas notas", "bloco de notas", "meu bloco de notas", "o bloco de notas",
                "ver notas", "ver bloco de notas", "mostra o bloco de notas", "mostra minhas notas")


def comando_nota(resto: str) -> Decisao:
    texto = resto.strip()
    if len(texto) < 2:
        return Responder("Anotar o quê? Exemplo: /nota Mudanças no Telegram: quero o menu com letra maior\n"
                         "Ou mande um áudio começando com \"bloco de notas\", depois o assunto, depois tudo o que "
                         "quiser guardar.")
    assunto, nota = separar(texto)
    return NovoPedido(TaskType.NOTA_ANOTAR, {"assunto": assunto, "nota": nota[:MAX_NOTA]})


def frase_nota(texto: str) -> Optional[str]:
    """'bloco de notas, X, texto' / 'anota no bloco de notas: ...' / 'nota: ...' -> '/nota ...'.
    Sem nada depois de "bloco de notas", não é comigo aqui (o atalho mostra o bloco)."""
    m = _RE_BLOCO.match(texto) or _RE_NOTA.match(texto)
    if not m:
        return None
    resto = m.group(1).strip()
    return "/nota " + resto if len(resto) >= 2 else "/notas"


def _cortar(texto: str) -> str:
    if len(texto) <= LIMITE_TELEGRAM:
        return texto
    return texto[:LIMITE_TELEGRAM - 60].rstrip() + "\n… (cortei aqui; o resto está em 01_MEMORIA/BLOCO_DE_NOTAS.md)"


class ModuloNotas(Modulo):
    nome = "notas"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.NOTA_ANOTAR, "anotar no bloco de notas", simples=True),)

    def __init__(self, bloco: BlocoDeNotas):
        self.bloco = bloco
        self.anotar = TarefaNotaAnotar(bloco)
        self.frases = (Frase(5, frase_nota),)
        self.comandos = (
            Comando("nota", comando_nota,
                    ajuda="/nota Assunto: texto (ou áudio começando com \"bloco de notas\") — guarda no BLOCO DE "
                          "NOTAS, separado por assunto, e eu devolvo o texto que anotei; /notas mostra os assuntos; "
                          "/notas palavra abre um assunto"),
            Comando("notas", self._comando_notas, atalhos=_ATALHOS_VER),
        )

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloNotas":
        return cls(BlocoDeNotas(servicos.cfg.vault))

    def tarefas(self):
        return {TaskType.NOTA_ANOTAR: self.anotar}

    def _comando_notas(self, resto: str) -> Decisao:
        busca = resto.strip()
        if not busca:
            return Responder(self._lista())
        assuntos, notas = self.bloco.buscar(busca)
        if assuntos:
            partes = []
            for a in assuntos:
                linhas = [f"📝 {a}"] + [f"\n• {n['quando']}\n{n['texto']}" for n in self.bloco.do_assunto(a)]
                partes.append("\n".join(linhas))
            return Responder(_cortar("\n\n".join(partes)))
        if notas:
            linhas = [f"🔎 Notas com \"{busca[:60]}\":"]
            linhas += [f"\n• {n['assunto']} · {n['quando']}\n{n['texto']}" for n in notas[-10:]]
            return Responder(_cortar("\n".join(linhas)))
        return Responder(f"Não achei nada sobre \"{busca[:60]}\" no bloco de notas.\n\n" + self._lista())

    def _lista(self) -> str:
        assuntos = self.bloco.assuntos()
        if not assuntos:
            return ("📒 O bloco de notas está vazio.\n"
                    "Para anotar: mande um áudio (ou texto) começando com \"bloco de notas\", depois o assunto, "
                    "depois tudo o que quiser guardar. Ex.: \"bloco de notas, mudanças no Telegram, quero o menu "
                    "com letra maior\".")
        n = len(assuntos)
        linhas = [f"📒 Bloco de notas · {n} {'assunto' if n == 1 else 'assuntos'}", ""]
        for a in assuntos:
            q = a["quantidade"]
            linhas.append(f"📝 {a['assunto']} ({q} {'nota' if q == 1 else 'notas'}, última {a['ultima'][:5]})")
        exemplo = next((a["assunto"] for a in assuntos if a["assunto"] != GERAL), assuntos[0]["assunto"])
        linhas += ["", f"Para abrir um assunto: /notas {normal(exemplo).split()[0] if normal(exemplo) else ''}".rstrip()]
        return _cortar("\n".join(linhas))


__all__ = ["ModuloNotas", "comando_nota", "frase_nota"]
