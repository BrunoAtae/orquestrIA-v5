"""Cadastro de playlists favoritas do Spotify (pedido do usuário, 02/12/2026).

O sistema não vê a tela, então não dá para clicar no resultado de uma busca. Por isso o usuário cadastra a playlist
uma vez (nome + link) e depois o Python abre a URI `spotify:playlist:ID` direto no Spotify do PC.

- Arquivo legível no Vault: `01_MEMORIA/PLAYLISTS.md`, uma linha por playlist: `- Nome | spotify:playlist:ID`.
- Só o Python escreve. Aceita link `open.spotify.com/playlist/ID?si=...` ou URI; guarda sempre a URI (sem `?si=`).
- Nada de login, senha, token nem API web: o cadastro guarda só o nome e o identificador público da playlist.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.utils.arquivos import gravar_atomico

CABECALHO = """---
id: memoria-playlists
tipo: memoria
status: ativo
origem: "v3"
tags: [memoria, spotify]
---

# Playlists do Spotify

Playlists favoritas para tocar pelo Telegram ("toca esquenta sertanejo"). Uma linha por playlist: `- Nome | URI`.
Para cadastrar: "salva playlist <nome> <link>" (no Spotify: três pontinhos > Compartilhar > Copiar link).
Escrito só pelo Python (`app/memory/playlists.py`).
"""
MAX_NOME = 60
_ID = r"[A-Za-z0-9]{10,40}"
_RE_LINK = re.compile(rf"https?://open\.spotify\.com/(?:intl-[a-z\-]+/)?(?:embed/)?playlist/({_ID})[^\s]*", re.I)
_RE_URI = re.compile(rf"\bspotify:(?:user:[^:\s]+:)?playlist:({_ID})", re.I)
_RE_LINHA = re.compile(rf"^- (.+?) \| (spotify:playlist:{_ID})\s*$")
_MIN_PARECIDO = 0.6


def normal(t: str) -> str:
    """Sem acento, sem maiúscula, sem pontuação: 'Esquenta Sertanejo!' -> 'esquenta sertanejo'."""
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def link_para_uri(texto: str) -> Optional[str]:
    """Link `open.spotify.com/playlist/ID?si=...` ou URI `spotify:playlist:ID` -> 'spotify:playlist:ID'.
    Qualquer parâmetro depois do ID (?si=, ?pt=, #...) é ignorado. Não é link de playlist = None."""
    m = _RE_LINK.search(texto or "") or _RE_URI.search(texto or "")
    return f"spotify:playlist:{m.group(1)}" if m else None


def separar_nome_e_link(texto: str) -> tuple[str, Optional[str]]:
    """'esquenta sertanejo https://open.spotify.com/playlist/ID?si=x' -> ('esquenta sertanejo', 'spotify:playlist:ID').
    O nome pode vir antes ou depois do link. Sem link, a URI volta None."""
    uri = link_para_uri(texto)
    resto = _RE_LINK.sub(" ", texto or "")
    resto = _RE_URI.sub(" ", resto)
    resto = re.sub(r"^\s*(?:chamad[ao]|com o nome( de)?|como|de nome)\s+", "", resto.strip(), flags=re.I)
    return limpar_nome(resto), uri


def limpar_nome(nome: str) -> str:
    return " ".join((nome or "").replace("`", "'").replace("|", "/").replace("#", "").split()).strip(" .,;:!?-–—\"'")[:MAX_NOME]


@dataclass(frozen=True)
class Playlist:
    nome: str
    uri: str


class Playlists:
    def __init__(self, vault: Path):
        self.arquivo = Path(vault) / "01_MEMORIA" / "PLAYLISTS.md"

    def texto(self) -> str:
        try:
            return self.arquivo.read_text(encoding="utf-8")
        except OSError:
            return ""

    def todas(self) -> list[Playlist]:
        achadas = []
        for linha in self.texto().splitlines():
            m = _RE_LINHA.match(linha.strip())
            if m:
                achadas.append(Playlist(m.group(1).strip(), m.group(2)))
        return achadas

    def _gravar(self, lista: list[Playlist]) -> None:
        corpo = "\n".join(f"- {p.nome} | {p.uri}" for p in lista)
        gravar_atomico(self.arquivo, CABECALHO + "\n" + corpo + ("\n" if corpo else ""))

    def exata(self, nome: str) -> Optional[Playlist]:
        chave = normal(nome)
        return next((p for p in self.todas() if normal(p.nome) == chave), None)

    def salvar(self, nome: str, uri: str) -> tuple[Playlist, bool]:
        """Cadastra (ou troca o link do mesmo nome). Devolve (playlist, era_nova). Repetir não duplica."""
        nome = limpar_nome(nome)
        if not nome or link_para_uri(uri) != uri:
            raise ValueError("nome vazio ou URI de playlist inválida")
        nova = Playlist(nome, uri)
        lista, chave, era_nova = self.todas(), normal(nome), True
        for i, p in enumerate(lista):
            if normal(p.nome) == chave:
                lista[i], era_nova = Playlist(p.nome, uri), False  # o nome da primeira vez fica
                nova = lista[i]
                break
        else:
            lista.append(nova)
        self._gravar(lista)
        return nova, era_nova

    def apagar(self, nome: str) -> Optional[Playlist]:
        """Tira só a linha do cadastro (a playlist no Spotify não é tocada). None = não estava lá."""
        achada = self.buscar(nome)
        if achada is None:
            return None
        self._gravar([p for p in self.todas() if p.uri != achada.uri or p.nome != achada.nome])
        return achada

    def buscar(self, consulta: str) -> Optional[Playlist]:
        """Acha pelo nome sem diferenciar maiúscula nem acento, com correspondência aproximada:
        1) nome igual; 2) o nome cadastrado dentro do que foi dito (ou o contrário), o mais parecido; 3) parecido
        pelo conjunto de letras (difflib, 0.6) para erro de digitação ou de áudio. Nada parecido = None."""
        todas = {p.nome: p for p in self.todas()}
        achado = escolher_nome(consulta, list(todas))
        return todas[achado] if achado is not None else None


def escolher_nome(consulta: str, nomes: list[str]) -> Optional[str]:
    """O nome da lista mais parecido com o que foi dito, sem diferenciar maiúscula nem acento (ou None):
    1) igual; 2) um dentro do outro, o mais parecido; 3) parecido pelas letras (difflib, 0.6) para erro de
    digitação ou de áudio. Serve para o cadastro e para os nomes lidos da tela do Spotify."""
    q = normal(consulta)
    por_normal: dict[str, str] = {}
    for n in nomes:
        por_normal.setdefault(normal(n), n)
    por_normal.pop("", None)
    if not q or not por_normal:
        return None
    if q in por_normal:
        return por_normal[q]
    dentro = [n for n in por_normal if len(q) >= 3 and (n in q or q in n)]
    if dentro:
        return por_normal[max(dentro, key=lambda n: difflib.SequenceMatcher(None, q, n).ratio())]
    perto = difflib.get_close_matches(q, list(por_normal), n=1, cutoff=_MIN_PARECIDO)
    return por_normal[perto[0]] if perto else None


__all__ = ["Playlists", "Playlist", "escolher_nome", "link_para_uri", "separar_nome_e_link", "limpar_nome", "normal"]
