"""Bloco de notas (pedido do usuário, 01/12/2026): anotações longas, por assunto, ditadas por áudio ou escritas.

Diferente do `/guarda` (APRENDIDO.md, um fato curto por linha): aqui cabe um áudio inteiro ("mudanças que a Renata
quer no Telegram: ..."), e as notas ficam juntas debaixo do assunto.

- Arquivo legível no Vault: `01_MEMORIA/BLOCO_DE_NOTAS.md`. Cada instalação (cada bot) tem o seu Vault, então o
  bloco da Renata fica no bot dela e o seu no seu.
- Formato: `## Assunto` e, embaixo, uma linha por nota: `- 01/12/2026 14:30: texto `REQ-...``.
- Só o Python escreve, e só ACRESCENTA (nunca apaga nem reescreve nota antiga).
- A conversa do bot lê este arquivo como DADO (está no texto de sistema da conversa).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path

from app.utils.arquivos import gravar_atomico

CABECALHO = """---
id: memoria-bloco-de-notas
tipo: memoria
status: ativo
atualizado: {data}
origem: "v3"
tags: [memoria, notas]
---

# Bloco de notas

Anotações por assunto, mandadas pelo Telegram (texto ou áudio) com "bloco de notas, <assunto>, <texto>" ou
`/nota <assunto>: <texto>`. Escrito só pelo Python (`app/memory/bloco_notas.py`); nada é apagado daqui sem o seu OK.
Voltar ao [índice](INDEX.md).
"""
GERAL = "Geral"
MAX_ASSUNTO = 80
_RE_NOTA = re.compile(r"^- (\d{2}/\d{2}/\d{4} \d{2}:\d{2}): (.*) `(REQ-[^`]+)`$")
_RE_CORTE = re.compile(r"\s*(?:[:|\n]|[.!?;,](?:\s|$)|\s[-–—]\s)\s*")


def normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def _assunto_bonito(t: str) -> str:
    t = " ".join(t.replace("`", "'").replace("#", "").split()).strip(" .,;:!?-–—")[:MAX_ASSUNTO].strip()
    return (t[:1].upper() + t[1:]) if t else GERAL


def separar(texto: str) -> tuple[str, str]:
    """'mudanças que a Renata quer no Telegram, quero o menu maior' -> ('Mudanças que a Renata quer no Telegram',
    'quero o menu maior'). O assunto é o trecho até a primeira pontuação (dois-pontos, vírgula, ponto, quebra de
    linha), se for curto. Sem pontuação perto do começo, o assunto é 'Geral' e a nota é o texto todo."""
    texto = texto.strip()
    m = _RE_CORTE.search(texto)
    if m and 2 <= len(texto[:m.start()].strip()) <= MAX_ASSUNTO:
        corpo = texto[m.end():].strip()
        if corpo:
            return _assunto_bonito(texto[:m.start()]), corpo
    return GERAL, texto


class BlocoDeNotas:
    def __init__(self, vault: Path):
        self.arquivo = Path(vault) / "01_MEMORIA" / "BLOCO_DE_NOTAS.md"

    def texto(self) -> str:
        try:
            return self.arquivo.read_text(encoding="utf-8")
        except OSError:
            return ""

    def notas(self) -> list[dict]:
        """Todas as notas, na ordem do arquivo, com o assunto de cada uma."""
        saida, assunto = [], GERAL
        for linha in self.texto().splitlines():
            if linha.startswith("## "):
                assunto = linha[3:].strip() or GERAL
                continue
            m = _RE_NOTA.match(linha.strip())
            if m:
                saida.append({"assunto": assunto, "quando": m.group(1), "texto": m.group(2),
                              "request_id": m.group(3)})
        return saida

    def assuntos(self) -> list[dict]:
        """[{'assunto', 'quantidade', 'ultima'}] na ordem em que apareceram."""
        vistos: dict[str, dict] = {}
        for n in self.notas():
            a = vistos.setdefault(normal(n["assunto"]), {"assunto": n["assunto"], "quantidade": 0, "ultima": ""})
            a["quantidade"] += 1
            a["ultima"] = n["quando"]
        return list(vistos.values())

    def tem(self, request_id: str) -> bool:
        return f"`{request_id}`" in self.texto()

    def do_assunto(self, assunto: str) -> list[dict]:
        chave = normal(assunto)
        return [n for n in self.notas() if normal(n["assunto"]) == chave]

    def anotar(self, assunto: str, nota: str, request_id: str, quando: datetime) -> str:
        """Acrescenta a nota no fim do assunto (cria o assunto se for novo). Devolve o nome do assunto como ficou
        no arquivo (um assunto já existente mantém o nome da primeira vez). Repetir o pedido não duplica."""
        assunto = _assunto_bonito(assunto)
        nota = " ".join(nota.replace("`", "'").split())
        if self.tem(request_id):
            achada = next((n for n in self.notas() if n["request_id"] == request_id), None)
            return achada["assunto"] if achada else assunto
        atual = self.texto() or CABECALHO.format(data=f"{quando:%Y-%m-%d}")
        atual = re.sub(r"^atualizado: .*$", f"atualizado: {quando:%Y-%m-%d}", atual, count=1, flags=re.M)
        linha = f"- {quando:%d/%m/%Y %H:%M}: {nota} `{request_id}`"
        linhas = atual.rstrip("\n").split("\n")
        chave = normal(assunto)
        ini = next((i for i, x in enumerate(linhas) if x.startswith("## ") and normal(x[3:]) == chave), None)
        if ini is None:
            linhas += ["", f"## {assunto}", linha]
        else:
            assunto = linhas[ini][3:].strip()
            fim = next((i for i in range(ini + 1, len(linhas)) if linhas[i].startswith("## ")), len(linhas))
            while fim > ini + 1 and not linhas[fim - 1].strip():  # encosta na última nota do assunto
                fim -= 1
            linhas.insert(fim, linha)
        gravar_atomico(self.arquivo, "\n".join(linhas) + "\n")
        return assunto

    def buscar(self, busca: str) -> tuple[list[str], list[dict]]:
        """(assuntos cujo nome tem todas as palavras, notas cujo texto tem todas as palavras)."""
        palavras = normal(busca).split()
        if not palavras:
            return [], []
        assuntos = [a["assunto"] for a in self.assuntos() if all(p in normal(a["assunto"]) for p in palavras)]
        notas = [n for n in self.notas() if all(p in normal(n["texto"]) for p in palavras)]
        return assuntos, notas


__all__ = ["BlocoDeNotas", "separar", "normal", "GERAL"]
