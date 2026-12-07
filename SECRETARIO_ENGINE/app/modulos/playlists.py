"""Módulo: tocar playlist do Spotify no PC sem ver a tela (pedido do usuário, 02/12/2026, REQ-20261202-0003).

Desde 02/12/2026 o motor toca pelo NOME clicando no botão "Tocar <nome>" da Sua Biblioteca do Spotify
(acessibilidade do Windows, `app/workers/spotify_tela.py`), sem link, login nem API web. O cadastro (nome + link em
`01_MEMORIA/PLAYLISTS.md`) virou plano B, para playlist que não está na Biblioteca.

- `/salvar_playlist <nome> <link>` (P1) ou "salva playlist esquenta sertanejo https://open.spotify.com/playlist/ID".
- `/playlists` (ou "minhas playlists") lista; `/apagar_playlist <nome>` (P1) tira só do cadastro.
- `/tocar <nome>` ou "toca esquenta sertanejo", "coloca a playlist X", "toca alguma música da playlist X".
  Com a palavra "playlist" sempre vira pedido (a tarefa procura na Biblioteca e explica se não achar). Sem ela
  ("toca X"), só se X estiver no cadastro ou entre as playlists da Biblioteca vistas na última vez.
O trabalho fica em `app/memory/playlists.py` e `app/workers/tarefas_playlist.py`.
"""
from __future__ import annotations

import re
from typing import Optional

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.memory.playlists import Playlists, escolher_nome, limpar_nome, separar_nome_e_link
from app.modulos.base import Comando, Frase, Modulo, Servicos, Tipo
from app.workers.tarefas_playlist import (COMO_SALVAR, limpar_busca, TarefaPlaylistApagar, TarefaPlaylistSalvar,
                                          TarefaPlaylistTocar, TarefaSpotifyMusica, TarefaSpotifyTecla)

_RE_SALVAR = re.compile(r"^\s*(?:salv[ae]r?|guard[ae]r?|cadastr[ae]r?|anot[ae]r?|adicion[ae]r?)\s+"
                        r"(?:(?:a|essa|esta|minha|uma|nova)\s+)*playlist\s+(.+)$", re.I | re.S)
_RE_APAGAR = re.compile(r"^\s*(?:apag[ae]r?|remov[ae]r?|tir[ae]r?|esquec[ae]r?)\s+(?:(?:a|essa|minha)\s+)*"
                        r"playlist\s+(.+?)\s*(?:do\s+cadastro)?\s*$", re.I)
# verbo + até 4 palavras + "playlist" + nome: "toca alguma música da playlist esquenta sertanejo" (02/12/2026)
_RE_TOCAR_PLAYLIST = re.compile(r"^\s*(?:me\s+)?(?:toc[ae]r?|toque|coloc[ae]r?|p[oõ]e|p[oô]r|bot[ae]r?|inici[ae]r?|"
                                r"rod[ae]r?|abr[ae]r?|d[aá]\s+(?:o\s+|um\s+)?play)(?:\s+\S+){0,4}?\s+playlist\s+"
                                r"(?:d[aeo]s?\s+)?(.+?)\s*(?:no\s+(?:meu\s+)?spotify)?\s*[.!]*\s*$", re.I)
_RE_TOCAR = re.compile(r"^\s*(?:toc[ae]r?|toque)\s+(?:(?:a|o|as|os|minha|aquela)\s+)*(.+?)\s*(?:no\s+spotify)?\s*$", re.I)
_RE_ABRIR_SPOTIFY = re.compile(r"^\s*abr[ae]r?\s+(?:(?:a|o|minha)\s+)*(.+?)\s+no\s+spotify\s*$", re.I)
# play/pausa sem IA (02/12/2026): a frase inteira tem de bater, para não roubar pedidos de outros módulos
_FIM = r"(?:\s+no\s+spotify)?(?:\s*,?\s*(?:por\s+favor|pfv|pf|pls))?\s*[.!]*\s*$"
_RE_PLAY = re.compile(
    r"^\s*(?:"
    r"play|(?:d[aá]|aperta|manda|solta|bota|p[oõ]e)\s+(?:o\s+|um\s+)?play"
    r"|(?:abr[ae]|lig[ae])\s+(?:o\s+|meu\s+)?spotify\s+e\s+(?:d[aá]|aperta|manda|clica\s+no)\s+(?:o\s+|um\s+)?play"
    r"|(?:toc[ae]|coloc[ae]|p[oõ]e|bot[ae]|solt[ae])\s+(?:uma\s+|umas\s+|a\s+|as\s+)?m[uú]sicas?"
    r"|(?:volt[ae]\s+a\s+tocar|continu[ae]|despaus[ae])(?:\s+(?:a\s+m[uú]sica|o\s+spotify))?"
    r"|toc[ae]\s+(?:o\s+)?spotify"
    r")" + _FIM, re.I)
_RE_PAUSA = re.compile(
    r"^\s*(?:paus[ae]r?|pause|par[ae]\s+de\s+tocar|par[ae]r?\s+(?:a\s+m[uú]sica|o\s+spotify))"
    r"(?:\s+(?:a\s+m[uú]sica|o\s+spotify))?" + _FIM, re.I)
# "toca modo turbo", "coloca a música Evidências", "põe Anitta no spotify": o que não é playlist vira busca.
# "toca X" vale sempre; "põe/coloca/bota X" só com "música/canção/som" ou "no spotify" ("põe sabão na lista de compras"
# é do módulo de compras).
_ART = r"(?:(?:a|o|as|os|essa|aquela)\s+)?"
_TIPO = r"(?:m[uú]sica|can[cç][aã]o|faixa|som)\s+(?:d[aeo]s?\s+)?"
_FIM_MUSICA = r"\s*[.!]*\s*$"
_RE_MUSICA = re.compile(
    r"^\s*(?:me\s+)?(?:"
    r"(?:toc[ae]r?|toque|solt[ae])\s+" + _ART + r"(?:" + _TIPO + r")?(.+?)\s*(?:no\s+(?:meu\s+)?spotify)?"
    r"|(?:coloc[ae]r?|p[oõ]e|bot[ae]r?)\s+" + _ART + _TIPO + r"(.+?)\s*(?:no\s+(?:meu\s+)?spotify)?"
    r"|(?:coloc[ae]r?|p[oõ]e|bot[ae]r?)\s+" + _ART + r"(.+?)\s+no\s+(?:meu\s+)?spotify"
    r")" + _FIM_MUSICA, re.I)


def _busca_da_frase(m: "re.Match[str]") -> str:
    return next((g for g in m.groups() if g), "").strip()


_AJUDA_MUSICA = "/musica nome — procuro no Spotify do PC e toco o resultado; também \"toca modo turbo\""
_AJUDA_PLAY = "/play — abro o Spotify (se precisar) e dou play; também \"dá play\" ou \"abre o spotify e dá play\""
_AJUDA_PAUSA = "/pausa — pauso o Spotify; também \"pausa a música\""
_ATALHOS_LISTAR = ("playlists", "minhas playlists", "listar playlists", "lista playlists", "ver playlists",
                   "lista de playlists", "quais playlists", "quais playlists eu salvei")

_AJUDA_SALVAR = ("/salvar_playlist nome link — guardo a playlist do Spotify (link open.spotify.com ou spotify:playlist:...); "
                 "também \"salva playlist esquenta sertanejo <link>\"")
_AJUDA_LISTAR = "/playlists — mostro as playlists que você salvou (/apagar_playlist nome tira uma da lista)"
_AJUDA_TOCAR = ("/tocar nome — toco uma playlist da sua Biblioteca do Spotify no PC; também "
                "\"toca a playlist esquenta sertanejo\"")


class ModuloPlaylists(Modulo):
    nome = "playlists"
    tipos = (Tipo(TaskType.PLAYLIST_SALVAR, "salvar playlist", simples=True),
             Tipo(TaskType.PLAYLIST_APAGAR, "apagar playlist do cadastro", simples=True),
             Tipo(TaskType.PLAYLIST_TOCAR, "tocar playlist", simples=True),
             Tipo(TaskType.SPOTIFY_TECLA, "play/pausa no Spotify", simples=True),
             Tipo(TaskType.SPOTIFY_MUSICA, "tocar música pela busca do Spotify", simples=True))

    def __init__(self, playlists: Playlists, tocar: Optional[TarefaPlaylistTocar] = None,
                 tecla: Optional[TarefaSpotifyTecla] = None, musica: Optional[TarefaSpotifyMusica] = None):
        self.playlists = playlists
        self.salvar = TarefaPlaylistSalvar(playlists)
        self.apagar = TarefaPlaylistApagar(playlists)
        self.musica = musica or TarefaSpotifyMusica()
        self.tocar = tocar or TarefaPlaylistTocar(playlists, buscar=self.musica.tocar)
        self.tecla = tecla or TarefaSpotifyTecla()
        self.frases = (Frase(8, self._frase_cadastro), Frase(21, self._frase_tecla), Frase(22, self._frase_tocar))
        self.comandos = (
            Comando("salvar_playlist", self._comando_salvar, ajuda=_AJUDA_SALVAR),
            Comando("playlists", self._comando_listar, ajuda=_AJUDA_LISTAR, atalhos=_ATALHOS_LISTAR),
            Comando("apagar_playlist", self._comando_apagar),
            Comando("tocar", self._comando_tocar, ajuda=_AJUDA_TOCAR),
            Comando("musica", self._comando_musica, ajuda=_AJUDA_MUSICA),
            Comando("play", lambda resto: NovoPedido(TaskType.SPOTIFY_TECLA, {"acao": "play"}), ajuda=_AJUDA_PLAY),
            Comando("pausa", lambda resto: NovoPedido(TaskType.SPOTIFY_TECLA, {"acao": "pausa"}), ajuda=_AJUDA_PAUSA),
        )

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloPlaylists":
        return cls(Playlists(servicos.cfg.vault))

    def tarefas(self):
        return {TaskType.PLAYLIST_SALVAR: self.salvar, TaskType.PLAYLIST_APAGAR: self.apagar,
                TaskType.PLAYLIST_TOCAR: self.tocar, TaskType.SPOTIFY_TECLA: self.tecla,
                TaskType.SPOTIFY_MUSICA: self.musica}

    # ---------------------------------------------------------------- comandos
    def _comando_salvar(self, resto: str) -> Decisao:
        nome, uri = separar_nome_e_link(resto)
        if uri is None:
            return Responder("Não achei um link de playlist do Spotify. " + COMO_SALVAR +
                             "\nExemplo: /salvar_playlist Esquenta Sertanejo https://open.spotify.com/playlist/...")
        if not nome:
            return Responder("Qual nome dar para essa playlist? Exemplo: /salvar_playlist Esquenta Sertanejo <link>")
        return NovoPedido(TaskType.PLAYLIST_SALVAR, {"nome": nome, "uri": uri})

    def _comando_listar(self, resto: str) -> Decisao:
        todas = self.playlists.todas()
        if not todas:
            return Responder("🎵 Ainda não há playlist salva.\n" + COMO_SALVAR)
        linhas = [f"🎵 Playlists salvas ({len(todas)}):", ""] + [f"• {p.nome}" for p in todas]
        return Responder("\n".join(linhas) + f"\n\nPara tocar: toca {todas[0].nome}")

    def _comando_apagar(self, resto: str) -> Decisao:
        nome = limpar_nome(resto)
        if not nome:
            return Responder("Qual playlist tirar do cadastro? Exemplo: /apagar_playlist Esquenta Sertanejo")
        achada = self.playlists.buscar(nome)
        if achada is None:
            return Responder(f"Não achei \"{nome}\" nas playlists salvas. Para ver as salvas: /playlists")
        return NovoPedido(TaskType.PLAYLIST_APAGAR, {"nome": achada.nome})

    def _comando_tocar(self, resto: str) -> Decisao:
        nome = limpar_nome(resto)
        if not nome:
            return Responder("Qual playlist tocar? Exemplo: /tocar Esquenta Sertanejo. Para ver as salvas: /playlists")
        achada = self.playlists.buscar(nome)  # fora do cadastro também vai: a tarefa procura na Biblioteca
        return NovoPedido(TaskType.PLAYLIST_TOCAR, {"nome": achada.nome if achada else nome})

    def _comando_musica(self, resto: str) -> Decisao:
        busca = limpar_busca(resto)
        if not busca:
            return Responder("Qual música tocar? Exemplo: /musica modo turbo")
        return NovoPedido(TaskType.SPOTIFY_MUSICA, {"busca": busca})

    # ---------------------------------------------------------------- frases soltas (sem IA)
    def _frase_cadastro(self, texto: str) -> Optional[str]:
        m = _RE_SALVAR.match(texto)
        if m:
            return "/salvar_playlist " + m.group(1).strip()
        m = _RE_APAGAR.match(texto)
        return "/apagar_playlist " + m.group(1).strip() if m else None

    def _frase_tecla(self, texto: str) -> Optional[str]:
        """"dá play", "abre o spotify e dá play", "toca uma música", "pausa a música"... (frase inteira, sem IA)."""
        if _RE_PLAY.match(texto):
            return "/play"
        if _RE_PAUSA.match(texto):
            return "/pausa"
        return None

    def _frase_tocar(self, texto: str) -> Optional[str]:
        """Com a palavra "playlist" vale sempre. Sem ela ("toca esquenta sertanejo", "abre X no spotify") só vale
        se o nome estiver no cadastro ou entre as playlists da Biblioteca vistas na última vez: o resto vai para os
        outros módulos."""
        m = _RE_TOCAR_PLAYLIST.match(texto)
        if m:
            return "/tocar " + m.group(1).strip()
        m = _RE_TOCAR.match(texto) or _RE_ABRIR_SPOTIFY.match(texto)
        if m and (self.playlists.buscar(m.group(1)) is not None
                  or escolher_nome(m.group(1), list(getattr(self.tocar, "vistas", []) or [])) is not None):
            return "/tocar " + m.group(1).strip()
        m = _RE_MUSICA.match(texto) or _RE_ABRIR_SPOTIFY.match(texto)  # o resto: busca no Spotify (02/12/2026)
        busca = _busca_da_frase(m) if m else ""
        return "/musica " + busca if limpar_busca(busca) else None


__all__ = ["ModuloPlaylists"]
