"""Tocar playlist do Spotify sem ver a tela (pedido do usuário, 02/12/2026).

| Tipo | Nível | Prova |
|---|---|---|
| playlist_salvar | P1 | a linha da playlist está no `01_MEMORIA/PLAYLISTS.md` (relida do arquivo) |
| playlist_apagar | P1 | a linha não está mais no arquivo |
| playlist_tocar  | P1 | o Spotify está rodando e o título da janela é "Artista - Música" (tocando) |

Como toca (sem login, sem senha, sem API web), desde 02/12/2026:
1. Abre o Spotify se estiver fechado e lê a Sua Biblioteca pela acessibilidade do Windows (`spotify_tela.py`).
2. Acha a playlist pelo nome (sem acento/maiúscula, aproximado) e clica no botão "Tocar <nome>" dela. Se ela já
   está tocando (botão "Pausar <nome>"), não clica. Confere pelo título da janela ("Artista - Música" = tocando;
   "Spotify"/"Spotify Premium"/"Spotify Free" = parado), sem esperas fixas.
3. Plano B (fora da Biblioteca, mas com link salvo): abre a URI e aperta a tecla de mídia UMA vez, só se estiver
   parado; avisa que a tecla continua a última música. Nem na Biblioteca nem salva: não toca nada e diz o porquê.
`play`/`pausa` (sem playlist) usam só a tecla de mídia, com as mesmas travas.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.maos import KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, TECLAS_MIDIA  # noqa: F401 (nomes antigos)
from app.maos import abrir_link as abrir_uri, apertar_tecla_midia, esperar_ate, eventos_tecla
from app.maos.fichas import FICHAS
from app.memory.playlists import Playlists, escolher_nome, limpar_nome, link_para_uri, normal
from app.workers.spotify_tela import Biblioteca, TelaSpotify, janelas_do_spotify, ler_biblioteca
from app.workers.executor import Contexto

log = logging.getLogger("secretario.playlist")

SPOTIFY = FICHAS["spotify"]  # links e conferência do Spotify (app/maos/fichas.py)
VK_MEDIA_PLAY_PAUSE = TECLAS_MIDIA["play_pause"]
TITULOS_PARADO = frozenset({"spotify", "spotify premium", "spotify free"})
# processos filhos e janelas internas do Spotify (não dizem nada sobre tocar ou não)
TITULOS_SEM_JANELA = frozenset({"", "n/a", "n/d", "olemainthreadwndname", "default ime", "msctfime ui",
                                "gdi+ window (spotify.exe)"})

COMO_SALVAR = ("No Spotify: três pontinhos (⋯) da playlist > Compartilhar > Copiar link. Depois me mande: "
               "salva playlist <nome> <link>.")


def eventos_tecla_play_pause() -> list[tuple[int, int, int]]:
    """Os dois eventos de apertar e soltar a tecla Play/Pause (as mãos comuns, em `app/maos`)."""
    return eventos_tecla("play_pause")


def apertar_play_pause(keybd_event: Optional[Callable[[int, int, int, int], Any]] = None) -> None:
    """Manda a tecla de mídia Play/Pause ao Windows. `keybd_event` é trocado nos testes."""
    apertar_tecla_midia("play_pause", keybd_event)


def classificar_titulos(titulos: list[str]) -> str:
    """Títulos das janelas do Spotify.exe -> 'fechado' (nenhum), 'parado', 'tocando' ou 'desconhecido'.
    Regra: título "Artista - Música" = tocando; "Spotify"/"Spotify Premium"/"Spotify Free" = parado;
    sem nenhuma janela com título (ex.: na bandeja) = desconhecido."""
    if titulos is None:
        return "desconhecido"
    limpos = [t.strip() for t in titulos if t.strip().lower() not in TITULOS_SEM_JANELA]
    if not limpos:
        return "desconhecido"
    if any(t.lower() not in TITULOS_PARADO for t in limpos):
        return "tocando"
    return "parado"


def titulos_do_spotify() -> Optional[list[str]]:
    """Títulos da janela PRINCIPAL do Spotify (EnumWindows, ~30 ms; o `tasklist /V` de antes trazia janelas internas
    como "OleMainThreadWndName", lidas como "tocando", e o play nunca era apertado). [] = fechado; None = falhou."""
    j = janelas_do_spotify()
    return None if j is None else [t for _, t in j]


def estado_do_spotify() -> str:
    t = titulos_do_spotify()
    if t is None:
        return "desconhecido"
    return "fechado" if not t else classificar_titulos(t)


def musica_tocando() -> str:
    """'Artista - Música' do título da janela ('' = nada tocando ou não deu para ler). Dado de terceiros: só mostrar."""
    for t in titulos_do_spotify() or []:
        if t.strip().lower() not in TITULOS_SEM_JANELA | TITULOS_PARADO:
            return t.strip()[:150]
    return ""


class PlaylistNaoTocou(Exception):
    codigo = "playlist_nao_tocou"


class PlaylistNaoCadastrada(Exception):
    codigo = "playlist_nao_cadastrada"


class PayloadSalvar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(min_length=1, max_length=60)
    uri: str = Field(min_length=20, max_length=80)


class PayloadNome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(min_length=1, max_length=80)


class TarefaPlaylistSalvar:
    def __init__(self, playlists: Playlists):
        self.playlists = playlists

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadSalvar.model_validate(req.payload or {})
        if link_para_uri(p.uri) != p.uri:
            raise ValueError("só aceito link ou URI de playlist do Spotify")
        nova, era_nova = self.playlists.salvar(p.nome, p.uri)  # repetir é seguro: troca a mesma linha
        quando = "Salvei" if era_nova else "Atualizei"
        return {"message": f"🎵 {quando} a playlist \"{nova.nome}\". Para tocar: toca {nova.nome}",
                "nome": nova.nome, "uri": nova.uri}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        achada = self.playlists.exata(resultado.get("nome") or "")
        ok = achada is not None and achada.uri == resultado.get("uri")
        return Evidence(verified=ok, verification_method="releitura_do_vault",
                        details={"arquivo": "01_MEMORIA/PLAYLISTS.md", "nome": resultado.get("nome")})


class TarefaPlaylistApagar:
    def __init__(self, playlists: Playlists):
        self.playlists = playlists

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadNome.model_validate(req.payload or {})
        tirada = self.playlists.apagar(p.nome)
        if tirada is None:
            raise PlaylistNaoCadastrada(f"Não achei a playlist \"{limpar_nome(p.nome)}\" no cadastro. "
                                        "Para ver as salvas: playlists")
        return {"message": f"🗑️ Tirei \"{tirada.nome}\" do cadastro de playlists (no Spotify ela continua lá).",
                "nome": tirada.nome, "uri": tirada.uri}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        sumiu = self.playlists.exata(resultado.get("nome") or "") is None
        return Evidence(verified=sumiu, verification_method="releitura_do_vault",
                        details={"arquivo": "01_MEMORIA/PLAYLISTS.md", "nome": resultado.get("nome")})


class TarefaPlaylistTocar:
    """Toca a playlist pelo NOME clicando no botão "Tocar <nome>" da Sua Biblioteca do Spotify (acessibilidade do
    Windows, ver `spotify_tela.py`). Medido em 02/12/2026: ~1,5 s com o Spotify aberto. Começa a PRÓPRIA playlist
    (a tecla de mídia só retomava a última música).
    Plano B, quando a playlist não está na Biblioteca mas tem link salvo: abre o link e aperta a tecla de mídia,
    avisando que a tecla continua a última música."""

    def __init__(self, playlists: Playlists, abrir: Callable[[str], None] = abrir_uri,
                 estado: Callable[[], str] = estado_do_spotify,
                 apertar: Callable[[], None] = apertar_play_pause,
                 dormir: Callable[[float], None] = time.sleep,
                 tela: Optional[TelaSpotify] = None, musica: Callable[[], str] = musica_tocando,
                 espera_carregar_s: float = 8.0, espera_abrir_s: float = 25.0, espera_play_s: float = 3.0,
                 espera_tela_s: float = 5.0, buscar: Optional[Callable[[str], dict[str, Any]]] = None):
        self.buscar = buscar  # "toca X" sem playlist X: toca o 1º resultado da busca do Spotify (02/12/2026)
        self.playlists, self.abrir, self.estado, self.apertar, self.dormir = playlists, abrir, estado, apertar, dormir
        self.tela, self.musica = tela or TelaSpotify(), musica
        self.espera_carregar_s, self.espera_abrir_s, self.espera_play_s = espera_carregar_s, espera_abrir_s, espera_play_s
        self.espera_tela_s = espera_tela_s
        self.vistas: list[str] = []  # playlists da Biblioteca vistas na última vez (o roteador usa para "toca X")

    # ------------------------------------------------------------ peças
    def _abrir(self, uri: str, o_que: str) -> None:
        try:
            self.abrir(uri)
        except OSError as e:
            raise PlaylistNaoTocou("🎵 Não consegui abrir o Spotify neste PC (ele está instalado?). "
                                   f"Nada foi tocado. ({type(e).__name__})") from e
        if not esperar_ate(lambda: self.estado() != "fechado", self.espera_abrir_s, self.dormir):
            raise PlaylistNaoTocou(f"🎵 Mandei abrir {o_que}, mas o Spotify não apareceu em {int(self.espera_abrir_s)} s.")
        esperar_ate(lambda: self.estado() in ("parado", "tocando"), self.espera_carregar_s, self.dormir)

    def _ler_tela(self) -> Biblioteca:
        """A acessibilidade do Spotify liga na primeira pergunta: tenta de novo até o prazo. Vazia de vez = a janela
        está escondida na bandeja: abre o Spotify (mostra a janela) e tenta mais uma vez."""
        achada = Biblioteca()

        def leu() -> bool:
            nonlocal achada
            achada = self.tela.biblioteca()
            return bool(achada.todas)
        if not esperar_ate(leu, self.espera_tela_s, self.dormir, passo_s=0.3):
            self._abrir(SPOTIFY.link("abrir"), "o Spotify")
            esperar_ate(leu, self.espera_tela_s, self.dormir, passo_s=0.3)
        if achada.todas:
            self.vistas = achada.todas
        return achada

    # ------------------------------------------------------------ tarefa
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadNome.model_validate(req.payload or {})
        pedido = limpar_nome(p.nome)
        cadastrada = self.playlists.buscar(pedido)
        antes = self.estado()
        if antes == "fechado":
            self._abrir(SPOTIFY.link("abrir"), "o Spotify")
        tela = self._ler_tela()
        alvo = escolher_nome(pedido, tela.todas) or (escolher_nome(cadastrada.nome, tela.todas) if cadastrada else None)
        base = {"nome": (alvo or (cadastrada.nome if cadastrada else pedido)).strip(), "estado_antes": antes}
        if alvo is not None and alvo in tela.tocando and alvo not in tela.paradas:
            return {**base, "jeito": "biblioteca", "clicou": False, "tocando": True, "conferido": True,
                    "message": f"🎵 A playlist \"{alvo.strip()}\" já está tocando: {self.musica() or 'música sem título'}."}
        if alvo is not None:
            musica_antes = self.musica()
            if not self.tela.clicar_tocar(alvo):
                raise PlaylistNaoTocou(f"🎵 Achei \"{alvo.strip()}\" na sua Biblioteca, mas o clique no Tocar não "
                                       "pegou. Veja o Spotify.")

            def mudou() -> bool:
                return self.estado() == "tocando" and (antes != "tocando" or self.musica() != musica_antes)
            if not esperar_ate(mudou, self.espera_play_s, self.dormir):
                raise PlaylistNaoTocou(f"🎵 Cliquei no Tocar de \"{alvo.strip()}\", mas não consegui confirmar que "
                                       "começou a tocar. Veja o Spotify.")
            return {**base, "jeito": "biblioteca", "clicou": True, "tocando": True, "conferido": True,
                    "message": f"🎵 Tocando a playlist \"{alvo.strip()}\": {self.musica() or 'música sem título'}."}
        if cadastrada is None and self.buscar is not None:
            r = self.buscar(pedido)
            return {**r, "nome": r.get("resultado") or pedido, "tocando": bool(r.get("conferido"))}
        if cadastrada is None:
            vistas = ", ".join(n.strip() for n in tela.todas[:8]) or "nenhuma (não consegui ler a tela do Spotify)"
            raise PlaylistNaoCadastrada(
                f"Não achei a playlist \"{pedido}\" na sua Biblioteca do Spotify. Salve ela na Biblioteca (botão + "
                f"na página da playlist) e peça de novo, ou mande o link. Na Biblioteca agora: {vistas}.")
        return self._plano_b(cadastrada, base)

    def _plano_b(self, lista, base: dict) -> dict[str, Any]:
        """Não está na Biblioteca, mas tem link salvo: abre o link e usa a tecla de mídia (com o aviso do limite)."""
        self._abrir(lista.uri, f"a playlist \"{lista.nome}\"")
        base = {**base, "jeito": "link", "uri": lista.uri, "conferido": True}
        agora = self.estado()
        if agora == "tocando":
            return {**base, "clicou": False, "tocando": True,
                    "message": f"🎵 Abri a playlist \"{lista.nome}\" no Spotify. Ele já estava tocando, então não "
                               "apertei o play para não pausar."}
        if agora != "parado":
            return {**base, "clicou": False, "tocando": False, "conferido": False,
                    "message": f"🎵 Abri a playlist \"{lista.nome}\" no Spotify, mas não consegui conferir se ele "
                               "estava parado, e por isso não apertei o play (poderia pausar). Aperte o play lá."}
        self.apertar()
        if not esperar_ate(lambda: self.estado() == "tocando", self.espera_play_s, self.dormir):
            raise PlaylistNaoTocou(f"🎵 Abri a playlist \"{lista.nome}\" e mandei o play, mas não consegui "
                                   "confirmar que começou a tocar. Veja o Spotify.")
        return {**base, "clicou": False, "tocando": True,
                "message": f"🎵 Abri a playlist \"{lista.nome}\" e dei play. Ela não está na sua Biblioteca do "
                           "Spotify, então a tecla de play continuou a última música; salve a playlist na Biblioteca "
                           "(botão +) para eu tocar ela direto."}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        ok = bool(resultado.get("conferido"))
        return Evidence(verified=ok, verification_method="titulo_da_janela_do_spotify" if ok else "sem_prova",
                        details={k: resultado.get(k) for k in ("nome", "jeito", "estado_antes", "clicou", "tocando")})


class PayloadTecla(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acao: Literal["play", "pausa"]


class TarefaSpotifyTecla:
    """`play` / `pausa` (pedido do usuário, 02/12/2026: "abrir meu spotify e clicar no play, em menos de 5 s").
    Sem IA e sem ver a tela: abre o Spotify se estiver fechado, confere o estado pelo título da janela e só aperta a
    tecla de mídia (liga/desliga, vale para o PC todo) quando o estado confirmado pede, UMA vez. Medido em 02/12:
    ler o estado ~30 ms; o título muda ~0,3 s depois da tecla."""

    def __init__(self, abrir: Callable[[str], None] = abrir_uri, estado: Callable[[], str] = estado_do_spotify,
                 apertar: Callable[[], None] = apertar_play_pause, dormir: Callable[[float], None] = time.sleep,
                 musica: Callable[[], str] = musica_tocando,
                 espera_abrir_s: float = 25.0, espera_carregar_s: float = 8.0, espera_tecla_s: float = 3.0):
        self.abrir, self.estado, self.apertar, self.dormir, self.musica = abrir, estado, apertar, dormir, musica
        self.espera_abrir_s, self.espera_carregar_s, self.espera_tecla_s = espera_abrir_s, espera_carregar_s, espera_tecla_s

    def _abrir_spotify(self) -> str:
        try:
            self.abrir(SPOTIFY.link("abrir"))
        except OSError as e:
            raise PlaylistNaoTocou("▶️ Não consegui abrir o Spotify neste PC (ele está instalado?). "
                                   f"Nada foi tocado. ({type(e).__name__})") from e
        if not esperar_ate(lambda: self.estado() != "fechado", self.espera_abrir_s, self.dormir):
            raise PlaylistNaoTocou(f"▶️ Mandei abrir o Spotify, mas ele não apareceu em {int(self.espera_abrir_s)} s.")
        esperar_ate(lambda: self.estado() in ("parado", "tocando"), self.espera_carregar_s, self.dormir)
        return self.estado()

    def _pausa(self, antes: str) -> dict[str, Any]:
        base = {"acao": "pausa", "estado_antes": antes}
        if antes == "parado":
            return {**base, "apertou": False, "conferido": True, "message": "⏸️ O Spotify já está pausado."}
        if antes == "fechado":
            return {**base, "apertou": False, "conferido": True, "message": "⏸️ O Spotify nem está aberto."}
        if antes != "tocando":
            return {**base, "apertou": False, "conferido": False,
                    "message": "⏸️ Não consegui conferir se o Spotify está tocando, então não apertei nada "
                               "(a tecla é liga/desliga e poderia dar play)."}
        self.apertar()
        if not esperar_ate(lambda: self.estado() == "parado", self.espera_tecla_s, self.dormir):
            raise PlaylistNaoTocou("⏸️ Mandei pausar, mas não consegui confirmar que parou. Veja o Spotify.")
        return {**base, "apertou": True, "conferido": True, "message": "⏸️ Pausei o Spotify."}

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        acao = PayloadTecla.model_validate(req.payload or {}).acao
        antes = self.estado()
        if acao == "pausa":
            return self._pausa(antes)
        base = {"acao": "play", "estado_antes": antes}
        agora = self._abrir_spotify() if antes == "fechado" else antes
        if agora == "tocando":
            return {**base, "apertou": False, "conferido": True,
                    "message": f"▶️ O Spotify já está tocando: {self.musica() or 'música sem título'}."}
        if agora != "parado":
            return {**base, "apertou": False, "conferido": False,
                    "message": "▶️ Não consegui conferir se o Spotify está parado, então não apertei o play "
                               "(a tecla é liga/desliga e poderia pausar). Aperte o play lá."}
        self.apertar()
        if not esperar_ate(lambda: self.estado() == "tocando", self.espera_tecla_s, self.dormir):
            raise PlaylistNaoTocou("▶️ Mandei o play, mas não consegui confirmar que começou a tocar. Veja o Spotify.")
        return {**base, "apertou": True, "conferido": True,
                "message": f"▶️ Tocando: {self.musica() or 'música sem título'}."}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        ok = bool(resultado.get("conferido"))
        return Evidence(verified=ok, verification_method="titulo_da_janela_do_spotify" if ok else "sem_prova",
                        details={k: resultado.get(k) for k in ("acao", "estado_antes", "apertou")})


class PayloadMusica(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busca: str = Field(min_length=1, max_length=100)


def limpar_busca(texto: str) -> str:
    """O que vai na URI `spotify:search:...`: sem ':' (separa partes da URI), sem caractere de controle, 100 letras."""
    t = "".join(c if c.isprintable() else " " for c in (texto or "")).replace(":", " ")
    return " ".join(t.split())[:100].strip(" .,;!?\"'")


class TarefaSpotifyMusica:
    """Toca uma música (ou artista, álbum) que não está em playlist nenhuma: abre a busca do Spotify do PC
    (`spotify:search:<texto>`) e clica no "Tocar" do resultado, pela acessibilidade do Windows. Medido ao vivo em
    02/12/2026 com "modo turbo": a busca leva ~4,5 s para aparecer (depende da internet do Spotify) e o clique até a
    música trocar no título ~2 s; tocou "Luísa Sonza - MODO TURBO".
    Qual botão (pedido do usuário, 02/12/2026: "tocar a top1 da lista de busca… n necessariamente tem que ser a que
    for pedida"): o primeiro "Tocar" da área "Busque <texto> | Spotify", que é o "melhor resultado" do Spotify. Se
    ele já está tocando (botão "Pausar X"), não clica. O nome vindo da tela é dado de terceiros: só para comparar e mostrar."""

    def __init__(self, abrir: Callable[[str], None] = abrir_uri, estado: Callable[[], str] = estado_do_spotify,
                 dormir: Callable[[float], None] = time.sleep, tela: Optional[TelaSpotify] = None,
                 musica: Callable[[], str] = musica_tocando, espera_abrir_s: float = 25.0,
                 espera_carregar_s: float = 8.0, espera_busca_s: float = 12.0, espera_play_s: float = 4.0,
                 espera_igual_s: float = 4.0):
        self.abrir, self.estado, self.dormir, self.musica = abrir, estado, dormir, musica
        self.tela = tela or TelaSpotify()
        self.espera_abrir_s, self.espera_carregar_s = espera_abrir_s, espera_carregar_s
        self.espera_busca_s, self.espera_play_s, self.espera_igual_s = espera_busca_s, espera_play_s, espera_igual_s

    def _abrir(self, uri: str) -> None:
        try:
            self.abrir(uri)
        except OSError as e:
            raise PlaylistNaoTocou("🎵 Não consegui abrir o Spotify neste PC (ele está instalado?). "
                                   f"Nada foi tocado. ({type(e).__name__})") from e

    def _da_biblioteca(self, busca: str, nomes: list[str], antes: str) -> Optional[dict[str, Any]]:
        """"toca esquenta sertanejo" logo depois de religar (o roteador ainda não viu a Biblioteca) caiu na busca e
        tocou OUTRA playlist (02/12/2026). Nome IGUAL (sem acento/maiúscula) a uma playlist da sua Biblioteca: toca a
        sua, sem buscar. Só igual: parecido não, para "toca modo turbo" não virar uma playlist qualquer."""
        bib = ler_biblioteca(nomes)
        q = normal(busca)
        nome = next((n for n in bib.todas if normal(n) == q), None)
        if nome is None:
            return None
        base = {"busca": busca, "resultado": nome.strip(), "estado_antes": antes, "jeito": "biblioteca"}
        if nome in bib.tocando and nome not in bib.paradas:
            return {**base, "clicou": False, "conferido": True,
                    "message": f"🎵 A playlist \"{nome.strip()}\" já está tocando: {self.musica() or 'música sem título'}."}
        musica_antes = self.musica()
        if not self.tela.clicar_tocar(nome):
            raise PlaylistNaoTocou(f"🎵 Achei \"{nome.strip()}\" na sua Biblioteca, mas o clique no Tocar não pegou.")
        if not esperar_ate(lambda: self.estado() == "tocando" and (antes != "tocando" or self.musica() != musica_antes),
                           self.espera_play_s, self.dormir):
            raise PlaylistNaoTocou(f"🎵 Cliquei no Tocar de \"{nome.strip()}\", mas não consegui confirmar que começou "
                                   "a tocar. Veja o Spotify.")
        return {**base, "clicou": True, "conferido": True,
                "message": f"🎵 Tocando a sua playlist \"{nome.strip()}\": {self.musica() or 'música sem título'}."}

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        return self.tocar(PayloadMusica.model_validate(req.payload or {}).busca)

    def tocar(self, busca: str) -> dict[str, Any]:
        """Toca a busca (também usado pelo "toca X" quando X não é playlist sua)."""
        busca = limpar_busca(busca)
        if not busca:
            raise ValueError("busca vazia")
        antes = self.estado()
        if antes == "fechado":
            self._abrir(SPOTIFY.link("abrir"))
            if not esperar_ate(lambda: self.estado() != "fechado", self.espera_abrir_s, self.dormir):
                raise PlaylistNaoTocou(f"🎵 Mandei abrir o Spotify, mas ele não apareceu em {int(self.espera_abrir_s)} s.")
            esperar_ate(lambda: self.estado() in ("parado", "tocando"), self.espera_carregar_s, self.dormir)
        nomes_agora = self.tela.nomes_dos_botoes()
        sua = self._da_biblioteca(busca, nomes_agora, antes)
        if sua is not None:
            return sua
        # 02/12/2026, pedido do usuário: "toca a top 1 da busca, rápido; não precisa ser exatamente a pedida".
        # Espera a área "Busque <busca> | Spotify" (a da busca ATUAL; botões velhos de outra busca ficam de fora) e
        # clica no primeiro "Tocar" dela, que é o "melhor resultado" do próprio Spotify.
        # Espaços vão como %20: com espaço cru o Windows cortava a busca na 1ª palavra ("Busque hard", 02/12/2026).
        # O Spotify troca o nome da área antes do conteúdo: anota o topo de antes e só clica quando ele mudar. Se o
        # topo novo for igual ao velho de verdade, aceita depois de `espera_igual_s`.
        velho = self.tela.topo_da_busca()
        self._abrir(SPOTIFY.link("buscar", busca))
        musica_antes = self.musica()
        achado: dict[str, str] = {}
        relogio = {"t": 0.0}

        def clicou() -> bool:
            relogio["t"] += 0.3
            evitar = velho if relogio["t"] < self.espera_igual_s else None
            r = self.tela.tocar_primeiro_da_busca(busca, diferente_de=evitar)
            if r:
                achado["botao"] = r
            return bool(r)
        if not esperar_ate(clicou, self.espera_busca_s, self.dormir, passo_s=0.3):
            raise PlaylistNaoTocou(f"🎵 Procurei \"{busca}\" no Spotify, mas a busca não carregou em "
                                   f"{int(self.espera_busca_s)} s (internet lenta?). Nada foi tocado.")
        botao = achado["botao"]
        nome = botao.split(" ", 1)[1].strip() if " " in botao else botao
        base = {"busca": busca, "resultado": nome, "estado_antes": antes, "jeito": "busca"}
        if botao.startswith("Pausar "):
            return {**base, "clicou": False, "conferido": True,
                    "message": f"🎵 \"{nome}\" já está tocando: {self.musica() or 'música sem título'}."}

        def trocou() -> bool:
            return self.estado() == "tocando" and (antes != "tocando" or self.musica() != musica_antes)
        if not esperar_ate(trocou, self.espera_play_s, self.dormir):
            raise PlaylistNaoTocou(f"🎵 Cliquei no Tocar de \"{nome}\" (1º resultado da busca por \"{busca}\"), mas "
                                   "não consegui confirmar que começou a tocar. Veja o Spotify.")
        return {**base, "clicou": True, "conferido": True,
                "message": f"🎵 Tocando: {self.musica() or nome} (1º resultado do Spotify para \"{busca}\": {nome})."}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        ok = bool(resultado.get("conferido"))
        return Evidence(verified=ok, verification_method="titulo_da_janela_do_spotify" if ok else "sem_prova",
                        details={k: resultado.get(k) for k in ("busca", "resultado", "estado_antes", "clicou")})


__all__ = ["TarefaPlaylistSalvar", "TarefaPlaylistApagar", "TarefaPlaylistTocar", "TarefaSpotifyTecla",
           "TarefaSpotifyMusica", "limpar_busca", "PlaylistNaoTocou",
           "PlaylistNaoCadastrada", "eventos_tecla_play_pause", "apertar_play_pause", "classificar_titulos"]
