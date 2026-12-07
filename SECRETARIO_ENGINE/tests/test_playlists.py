"""Tocar playlist do Spotify sem ver a tela (02/12/2026): cadastro no Vault, link -> URI, busca aproximada, abrir a
URI e apertar a tecla de mídia só se o Spotify estiver parado. Nada aqui abre o Spotify nem aperta tecla de verdade."""
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido, Responder
from app.memory.playlists import Playlists, link_para_uri, separar_nome_e_link
from app.workers.spotify_tela import Biblioteca, ler_biblioteca
from app.workers.spotify_tela import e_area_da_busca, primeiro_tocar
from app.workers.tarefas_playlist import TarefaSpotifyMusica, limpar_busca
from app.workers.tarefas_playlist import (PlaylistNaoCadastrada, PlaylistNaoTocou, TarefaPlaylistTocar, TarefaSpotifyTecla,
                                          apertar_play_pause, classificar_titulos, eventos_tecla_play_pause)

ID = "37i9dQZF1DX0XUsuxWHRQd"
URI = f"spotify:playlist:{ID}"
LINK = f"https://open.spotify.com/playlist/{ID}?si=abc123def456"


def _req(nome):
    return SimpleNamespace(payload={"nome": nome}, request_id="REQ-20261202-0099")


def _pedir(m, frase):
    d = m.roteador.decidir(frase)
    assert isinstance(d, NovoPedido), (frase, d)
    req = m.estado.criar(d.task_type, d.payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


# ---------------------------------------------------------------- link -> URI
@pytest.mark.parametrize("texto", [
    LINK,
    f"https://open.spotify.com/playlist/{ID}",
    f"https://open.spotify.com/intl-pt/playlist/{ID}?si=xyz&pt=1",
    f"olha esta: {LINK} é boa",
    URI,
    f"spotify:user:fulano:playlist:{ID}",
])
def test_link_ou_uri_vira_uri_sem_parametros(texto):
    assert link_para_uri(texto) == URI


@pytest.mark.parametrize("texto", ["", "esquenta sertanejo", f"https://open.spotify.com/track/{ID}",
                                   f"https://open.spotify.com/album/{ID}", "https://exemplo.com/playlist/abc"])
def test_o_que_nao_e_playlist_nao_vira_uri(texto):
    assert link_para_uri(texto) is None


def test_nome_antes_ou_depois_do_link():
    assert separar_nome_e_link(f"Esquenta Sertanejo {LINK}") == ("Esquenta Sertanejo", URI)
    assert separar_nome_e_link(f"{LINK} Esquenta Sertanejo") == ("Esquenta Sertanejo", URI)
    assert separar_nome_e_link("só o nome") == ("só o nome", None)


# ---------------------------------------------------------------- cadastro e busca
@pytest.fixture
def cadastro(tmp_path):
    c = Playlists(tmp_path)
    c.salvar("Esquenta Sertanejo", URI)
    c.salvar("Treino Pesado", "spotify:playlist:AAAAAAAAAAAAAAAAAAAAAA")
    c.salvar("Música Calma", "spotify:playlist:BBBBBBBBBBBBBBBBBBBBBB")
    return c


@pytest.mark.parametrize("consulta,esperado", [
    ("Esquenta Sertanejo", "Esquenta Sertanejo"),
    ("esquenta sertanejo", "Esquenta Sertanejo"),
    ("ESQUENTA SERTANEJÓ", "Esquenta Sertanejo"),
    ("musica calma", "Música Calma"),            # sem acento acha o nome com acento
    ("Música CALMA", "Música Calma"),
    ("treino", "Treino Pesado"),                  # parte do nome
    ("o esquenta sertanejo do alex", "Esquenta Sertanejo"),  # nome cadastrado dentro do que foi dito
    ("esquenta sertaneja", "Esquenta Sertanejo"),  # erro de digitação
])
def test_busca_aproximada_sem_acento_e_sem_maiuscula(cadastro, consulta, esperado):
    achada = cadastro.buscar(consulta)
    assert achada is not None and achada.nome == esperado


@pytest.mark.parametrize("consulta", ["rock anos 80", "forró", "", "xx"])
def test_nome_nao_cadastrado_nao_acha(cadastro, consulta):
    assert cadastro.buscar(consulta) is None


def test_salvar_repetido_troca_o_link_e_nao_duplica(cadastro):
    nova, era_nova = cadastro.salvar("esquenta sertanejo", "spotify:playlist:CCCCCCCCCCCCCCCCCCCCCC")
    assert era_nova is False and nova.nome == "Esquenta Sertanejo"
    assert len(cadastro.todas()) == 3 and cadastro.exata("Esquenta Sertanejo").uri.endswith("CCCCCCCCCCCCCCCCCCCCCC")


def test_apagar_tira_so_a_linha(cadastro):
    assert cadastro.apagar("treino").nome == "Treino Pesado"
    assert [p.nome for p in cadastro.todas()] == ["Esquenta Sertanejo", "Música Calma"]
    assert cadastro.apagar("forró") is None
    assert cadastro.arquivo.read_text(encoding="utf-8").startswith("---\nid: memoria-playlists")


def test_uri_torta_e_recusada(tmp_path):
    with pytest.raises(ValueError):
        Playlists(tmp_path).salvar("X", "https://open.spotify.com/playlist/" + ID)  # só a URI entra no arquivo
    with pytest.raises(ValueError):
        Playlists(tmp_path).salvar("   ", URI)


# ---------------------------------------------------------------- tecla de mídia (simulada)
def test_comando_da_tecla_de_midia():
    assert eventos_tecla_play_pause() == [(0xB3, 0, 0x0001), (0xB3, 0, 0x0001 | 0x0002)]  # apertar e soltar
    chamadas = []
    apertar_play_pause(lambda vk, scan, flags, extra: chamadas.append((vk, scan, flags, extra)))
    assert chamadas == [(0xB3, 0, 1, 0), (0xB3, 0, 3, 0)]


@pytest.mark.parametrize("titulos,estado", [
    (["Spotify Premium"], "parado"), (["Spotify"], "parado"), (["Spotify Free", "N/A", ""], "parado"),
    (["Anitta - Envolver"], "tocando"), (["N/A", "Artista - Música", ""], "tocando"),
    (["N/A", ""], "desconhecido"), ([], "desconhecido"),
    # 02/12: janelas internas do Spotify fechado na bandeja NÃO são música (antes "OleMainThreadWndName" = tocando)
    (["OleMainThreadWndName", "Default IME", "MSCTFIME UI", "GDI+ Window (Spotify.exe)"], "desconhecido"),
    (["OleMainThreadWndName", "Spotify Premium"], "parado"),
    (["Default IME", "Anitta - Envolver"], "tocando"),
])
def test_titulo_da_janela_diz_se_esta_tocando(titulos, estado):
    assert classificar_titulos(titulos) == estado


# ---------------------------------------------------------------- tocar (tudo simulado)
class Spotify:
    """Um Spotify de mentira: estado, o que foi aberto, teclas apertadas e a Sua Biblioteca da tela."""
    def __init__(self, estado="parado", ao_abrir=None, apertar_funciona=True, biblioteca=(), tocando_pl=None,
                 clique_funciona=True, tela_acorda_em=0):
        self.estado, self.abertos, self.teclas, self.cliques = estado, [], 0, []
        self.ao_abrir, self.apertar_funciona, self.clique_funciona = ao_abrir, apertar_funciona, clique_funciona
        self.biblioteca, self.tocando_pl = list(biblioteca), tocando_pl
        self.musica = "Anitta - Envolver" if estado == "tocando" else ""
        self.leituras, self.tela_acorda_em = 0, tela_acorda_em  # leituras vazias antes da acessibilidade ligar

    def abrir(self, uri):
        self.abertos.append(uri)
        if self.ao_abrir:
            self.estado = self.ao_abrir

    def apertar(self):
        self.teclas += 1
        if self.apertar_funciona:
            self.estado = "tocando"
            self.musica = self.musica or "Musica - Antiga"

    # tela (acessibilidade)
    def ler(self):
        self.leituras += 1
        if self.leituras <= self.tela_acorda_em or self.estado == "fechado":
            return Biblioteca()
        return Biblioteca(paradas=[n for n in self.biblioteca if n != self.tocando_pl],
                          tocando=[self.tocando_pl] if self.tocando_pl else [])

    def clicar(self, nome):
        self.cliques.append(nome)
        if self.clique_funciona and nome in self.biblioteca:
            self.estado, self.tocando_pl, self.musica = "tocando", nome, f"Kaique e Felipe - {nome}"
        return nome in self.biblioteca

    def tarefa(self, cadastro):
        tela = SimpleNamespace(biblioteca=self.ler, clicar_tocar=self.clicar)
        return TarefaPlaylistTocar(cadastro, abrir=self.abrir, estado=lambda: self.estado, apertar=self.apertar,
                                   dormir=lambda s: None, tela=tela, musica=lambda: self.musica)


BIBLIOTECA = ["Músicas curtidas", "Esquenta Sertanejo", "O Melhor de Esquenta Sertanejo 2025", "Treino Eletrônico",
              "Dentro do Carro da Mamãe "]


def test_le_a_biblioteca_pelos_nomes_dos_botoes_da_tela():
    """Nomes reais lidos do Spotify do usuário em 02/12/2026 (resumidos)."""
    botoes = ["Voltar", "Músicas curtidas Fixado Playlist • Nóis é pica", "Tocar Músicas curtidas",
              "Esquenta Sertanejo Playlist • Spotify", "Tocar Esquenta Sertanejo",
              "Treino Eletrônico Playlist • Fulano", "Pausar Treino Eletrônico",
              "Tocar Babydoll de Jamie Miller", "Tocar Today’s Top Hits", "Play"]
    b = ler_biblioteca(botoes)
    assert b.paradas == ["Músicas curtidas", "Esquenta Sertanejo"]   # música solta e página aberta ficam de fora
    assert b.tocando == ["Treino Eletrônico"]
    assert ler_biblioteca([]).todas == []


def test_clica_no_tocar_da_playlist_da_biblioteca(cadastro):
    s = Spotify("parado", biblioteca=BIBLIOTECA)
    t = s.tarefa(cadastro)
    r = t.executar(_req("esquenta sertanejo"), None)
    assert s.cliques == ["Esquenta Sertanejo"] and s.teclas == 0 and s.abertos == []  # nem link nem tecla
    assert r["message"] == "🎵 Tocando a playlist \"Esquenta Sertanejo\": Kaique e Felipe - Esquenta Sertanejo."
    assert t.verificar(_req("x"), r, None).verified and r["jeito"] == "biblioteca"
    assert "Esquenta Sertanejo" in t.vistas  # o roteador passa a reconhecer "toca esquenta sertanejo"


@pytest.mark.parametrize("pedido,alvo", [
    ("ESQUENTA SERTANEJO", "Esquenta Sertanejo"), ("musicas curtidas", "Músicas curtidas"),
    ("o melhor de esquenta sertanejo 2025", "O Melhor de Esquenta Sertanejo 2025"),
    ("dentro do carro da mamae", "Dentro do Carro da Mamãe "), ("treino eletronico", "Treino Eletrônico")])
def test_acha_o_nome_sem_acento_nem_maiuscula(cadastro, pedido, alvo):
    s = Spotify("parado", biblioteca=BIBLIOTECA)
    s.tarefa(cadastro).executar(_req(pedido), None)
    assert s.cliques == [alvo]


def test_tocando_outra_coisa_clica_e_confere_a_troca_de_musica(cadastro):
    s = Spotify("tocando", biblioteca=BIBLIOTECA)
    r = s.tarefa(cadastro).executar(_req("esquenta sertanejo"), None)
    assert s.cliques == ["Esquenta Sertanejo"] and r["tocando"] and "Kaique e Felipe" in r["message"]


def test_a_propria_playlist_ja_tocando_nao_clica_para_nao_pausar(cadastro):
    s = Spotify("tocando", biblioteca=BIBLIOTECA, tocando_pl="Esquenta Sertanejo")
    r = s.tarefa(cadastro).executar(_req("esquenta sertanejo"), None)
    assert s.cliques == [] and s.teclas == 0 and "já está tocando" in r["message"]


def test_spotify_fechado_abre_e_clica(cadastro):
    s = Spotify("fechado", ao_abrir="parado", biblioteca=BIBLIOTECA)
    r = s.tarefa(cadastro).executar(_req("esquenta sertanejo"), None)
    assert s.abertos == ["spotify:"] and s.cliques == ["Esquenta Sertanejo"] and r["tocando"]


def test_acessibilidade_que_demora_a_ligar_tenta_de_novo(cadastro):
    s = Spotify("parado", biblioteca=BIBLIOTECA, tela_acorda_em=3)
    s.tarefa(cadastro).executar(_req("esquenta sertanejo"), None)
    assert s.cliques == ["Esquenta Sertanejo"] and s.abertos == []


def test_tela_vazia_de_vez_abre_o_spotify_para_mostrar_a_janela(cadastro):
    s = Spotify("parado", biblioteca=BIBLIOTECA, tela_acorda_em=10**6)
    with pytest.raises(PlaylistNaoCadastrada, match="não consegui ler a tela"):
        s.tarefa(cadastro).executar(_req("forró"), None)
    assert s.abertos == ["spotify:"] and s.cliques == [] and s.teclas == 0


def test_clique_que_nao_toca_nao_conclui(cadastro):
    s = Spotify("parado", biblioteca=BIBLIOTECA, clique_funciona=False)
    with pytest.raises(PlaylistNaoTocou, match="não consegui confirmar"):
        s.tarefa(cadastro).executar(_req("esquenta sertanejo"), None)
    assert s.cliques == ["Esquenta Sertanejo"]  # um clique só (o botão é liga/desliga)


def test_fora_da_biblioteca_e_sem_link_nao_toca_e_diz_o_que_ha(cadastro):
    s = Spotify("parado", biblioteca=BIBLIOTECA)
    with pytest.raises(PlaylistNaoCadastrada, match="Não achei a playlist \"rock anos 80\".*Esquenta Sertanejo"):
        s.tarefa(cadastro).executar(_req("rock anos 80"), None)
    assert s.cliques == [] and s.teclas == 0 and s.abertos == []


# plano B: fora da Biblioteca, mas com link salvo (o comportamento antigo, com o aviso do limite)
def test_plano_b_abre_o_link_e_aperta_play_uma_vez(cadastro):
    s = Spotify("parado", biblioteca=["Outra"])
    t = s.tarefa(cadastro)
    r = t.executar(_req("treino pesado"), None)
    assert s.abertos == ["spotify:playlist:AAAAAAAAAAAAAAAAAAAAAA"] and s.teclas == 1 and r["jeito"] == "link"
    assert "continuou a última música" in r["message"] and "Biblioteca" in r["message"]
    assert t.verificar(_req("x"), r, None).verified


def test_plano_b_ja_tocando_nao_aperta(cadastro):
    s = Spotify("tocando", biblioteca=["Outra"])
    r = s.tarefa(cadastro).executar(_req("treino pesado"), None)
    assert s.teclas == 0 and "não apertei o play" in r["message"]


def test_plano_b_sem_conferir_nao_aperta_e_nao_finge_prova(cadastro):
    s = Spotify("desconhecido", biblioteca=["Outra"])
    t = s.tarefa(cadastro)
    r = t.executar(_req("treino pesado"), None)
    assert s.teclas == 0 and "não consegui conferir" in r["message"] and not t.verificar(_req("x"), r, None).verified


def test_plano_b_play_que_nao_pega_nao_conclui(cadastro):
    s = Spotify("parado", apertar_funciona=False, biblioteca=["Outra"])
    with pytest.raises(PlaylistNaoTocou, match="não consegui confirmar"):
        s.tarefa(cadastro).executar(_req("treino pesado"), None)


def test_spotify_que_nao_abre_nao_conclui(cadastro):
    def quebra(uri):
        raise OSError("sem Spotify")
    t = TarefaPlaylistTocar(cadastro, abrir=quebra, estado=lambda: "fechado", apertar=lambda: 1 / 0,
                            dormir=lambda s: None, tela=SimpleNamespace(biblioteca=Biblioteca, clicar_tocar=None))
    with pytest.raises(PlaylistNaoTocou, match="Não consegui abrir o Spotify"):
        t.executar(_req("esquenta sertanejo"), None)
    parado = Spotify("fechado")  # manda abrir mas o programa nunca aparece
    with pytest.raises(PlaylistNaoTocou, match="não apareceu"):
        parado.tarefa(cadastro).executar(_req("esquenta sertanejo"), None)


# ---------------------------------------------------------------- pelo roteador e pelo motor
def test_salvar_pela_frase_e_pelo_comando(motor):
    for frase in (f"salva playlist esquenta sertanejo {LINK}", f"/salvar_playlist esquenta sertanejo {LINK}",
                  f"Guarda a playlist esquenta sertanejo {LINK}"):
        d = motor.roteador.decidir(frase)
        assert isinstance(d, NovoPedido) and d.task_type is TaskType.PLAYLIST_SALVAR, (frase, d)
        assert d.payload == {"nome": "esquenta sertanejo", "uri": URI}  # sem o ?si=
    sem_link = motor.roteador.decidir("salva playlist esquenta sertanejo")
    assert isinstance(sem_link, Responder) and "Copiar link" in sem_link.texto
    sem_nome = motor.roteador.decidir(f"/salvar_playlist {LINK}")
    assert isinstance(sem_nome, Responder) and "Qual nome" in sem_nome.texto


def test_ciclo_salvar_listar_tocar_apagar(motor, cfg):
    assert "Ainda não há playlist salva" in motor.roteador.decidir("/playlists").texto
    r = _pedir(motor, f"salva playlist Esquenta Sertanejo {LINK}")
    assert r.status is Status.COMPLETED, r
    assert Playlists(cfg.vault).exata("esquenta sertanejo").uri == URI
    assert "Esquenta Sertanejo" in motor.roteador.decidir("minhas playlists").texto

    spotify = Spotify("parado", biblioteca=["Esquenta Sertanejo"])
    mod = next(m for m in motor.modulos if m.nome == "playlists")
    falsa = spotify.tarefa(Playlists(cfg.vault))
    mod.tocar.abrir, mod.tocar.estado, mod.tocar.apertar, mod.tocar.dormir, mod.tocar.tela, mod.tocar.musica = (
        falsa.abrir, falsa.estado, falsa.apertar, falsa.dormir, falsa.tela, falsa.musica)
    for frase in ("toca esquenta sertanejo", "coloca a playlist esquenta sertanejo", "abre esquenta sertanejo no spotify",
                  "/tocar ESQUENTA sertanejó"):
        d = motor.roteador.decidir(frase)
        assert isinstance(d, NovoPedido) and d.task_type is TaskType.PLAYLIST_TOCAR, (frase, d)
        assert d.payload == {"nome": "Esquenta Sertanejo"}
    r = _pedir(motor, "toca esquenta sertanejo")
    assert r.status is Status.COMPLETED and "Tocando a playlist" in r.result["message"]
    assert spotify.cliques == ["Esquenta Sertanejo"] and spotify.teclas == 0 and spotify.abertos == []

    r = _pedir(motor, "apaga a playlist esquenta sertanejo")
    assert r.status is Status.COMPLETED and Playlists(cfg.vault).todas() == []


def test_tocar_fora_do_cadastro_vira_pedido_para_procurar_na_biblioteca(motor):
    for frase, nome in (("coloca a playlist forró do alex", "forró do alex"), ("/tocar forró", "forró"),
                        ("Toca alguma música da playlist esquenta sertanejo.", "esquenta sertanejo"),
                        ("dá play na playlist Treino Eletrônico no spotify", "Treino Eletrônico")):
        d = motor.roteador.decidir(frase)
        assert isinstance(d, NovoPedido) and d.task_type is TaskType.PLAYLIST_TOCAR, (frase, d)
        assert d.payload == {"nome": nome}
    assert isinstance(motor.roteador.decidir("/tocar"), Responder)


def test_toca_sem_a_palavra_playlist_vale_para_o_que_ja_vi_na_biblioteca(motor):
    mod = next(m for m in motor.modulos if m.nome == "playlists")
    assert motor.roteador.decidir("toca esquenta sertanejo").task_type is TaskType.SPOTIFY_MUSICA  # ainda não vista
    mod.tocar.vistas = ["Esquenta Sertanejo"]
    d = motor.roteador.decidir("toca esquenta sertanejo")
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.PLAYLIST_TOCAR


def test_toca_nome_desconhecido_vira_busca_de_musica_e_nao_playlist(motor):
    d = motor.roteador.decidir("toca forró")
    assert d.task_type is TaskType.SPOTIFY_MUSICA and d.payload == {"busca": "forró"}, d
    assert motor.roteador.decidir("abre o excel").task_type is TaskType.ABRIR_APP  # os outros seguem iguais


def test_aparece_no_ajuda(motor):
    ajuda = motor.roteador.texto_ajuda()
    assert "/salvar_playlist nome link" in ajuda and "/playlists" in ajuda and "/tocar nome" in ajuda


# ---------------------------------------------------------------- play/pausa sem IA (02/12/2026, "menos de 5 s")
class Relogio:
    """Conta o tempo que a tarefa esperou (soma dos dormir)."""
    def __init__(self):
        self.total = 0.0

    def dormir(self, s):
        self.total += s


def _tecla(s, relogio=None, demora_abrir=0):
    """`demora_abrir`: quantas leituras o Spotify fica 'fechado' depois de mandar abrir."""
    r = relogio or Relogio()
    leituras = {"n": 0}

    def estado():
        if s.abertos and s.estado == "fechado":
            leituras["n"] += 1
            if leituras["n"] > demora_abrir and s.ao_abrir:
                s.estado = s.ao_abrir
        return s.estado

    def abrir(uri):
        s.abertos.append(uri)

    def apertar():
        s.teclas += 1
        if s.apertar_funciona:
            s.estado = {"parado": "tocando", "tocando": "parado"}.get(s.estado, s.estado)

    return TarefaSpotifyTecla(abrir=abrir, estado=estado, apertar=apertar, dormir=r.dormir,
                              musica=lambda: "Anitta - Envolver")


def _pl(acao):
    return SimpleNamespace(payload={"acao": acao}, request_id="REQ-20261202-0098")


def test_play_parado_aperta_uma_vez_e_diz_a_musica():
    s, rel = Spotify("parado"), Relogio()
    t = _tecla(s, rel)
    r = t.executar(_pl("play"), None)
    assert s.teclas == 1 and s.abertos == [] and r["apertou"] is True
    assert r["message"] == "▶️ Tocando: Anitta - Envolver."
    assert t.verificar(_pl("play"), r, None).verified
    assert rel.total < 5  # sem espera fixa


def test_play_com_spotify_fechado_abre_e_da_play():
    s = Spotify("fechado", ao_abrir="parado")
    r = _tecla(s, demora_abrir=10).executar(_pl("play"), None)
    assert s.abertos == ["spotify:"] and s.teclas == 1 and s.estado == "tocando" and r["conferido"]


def test_play_ja_tocando_nao_aperta_para_nao_pausar():
    s = Spotify("tocando")
    r = _tecla(s).executar(_pl("play"), None)
    assert s.teclas == 0 and "já está tocando: Anitta - Envolver" in r["message"]


def test_play_sem_conferir_estado_nao_aperta_e_nao_finge_prova():
    s = Spotify("desconhecido")
    t = _tecla(s)
    r = t.executar(_pl("play"), None)
    assert s.teclas == 0 and r["conferido"] is False and "não apertei o play" in r["message"]
    assert not t.verificar(_pl("play"), r, None).verified


def test_play_que_nao_pega_nao_conclui_e_desiste_rapido():
    s, rel = Spotify("parado", apertar_funciona=False), Relogio()
    with pytest.raises(PlaylistNaoTocou, match="não consegui confirmar"):
        _tecla(s, rel).executar(_pl("play"), None)
    assert s.teclas == 1 and rel.total <= 3.1  # não insiste apertando de novo (é liga/desliga)


def test_spotify_que_nunca_abre_nao_conclui():
    s = Spotify("fechado")  # sem ao_abrir: nunca aparece
    with pytest.raises(PlaylistNaoTocou, match="não apareceu"):
        _tecla(s).executar(_pl("play"), None)
    assert s.teclas == 0


def test_pausa_tocando_pausa_e_confere():
    s = Spotify("tocando")
    t = _tecla(s)
    r = t.executar(_pl("pausa"), None)
    assert s.teclas == 1 and s.estado == "parado" and r["message"] == "⏸️ Pausei o Spotify."
    assert t.verificar(_pl("pausa"), r, None).verified


@pytest.mark.parametrize("estado,trecho,conferido", [
    ("parado", "já está pausado", True), ("fechado", "nem está aberto", True),
    ("desconhecido", "não apertei nada", False)])
def test_pausa_que_nao_precisa_ou_nao_pode_nao_aperta(estado, trecho, conferido):
    s = Spotify(estado)
    r = _tecla(s).executar(_pl("pausa"), None)
    assert s.teclas == 0 and trecho in r["message"] and r["conferido"] is conferido and s.abertos == []


def test_acao_desconhecida_e_recusada():
    with pytest.raises(Exception):
        _tecla(Spotify("parado")).executar(_pl("desliga o pc"), None)


def test_esperas_padrao_cabem_em_5_segundos_com_o_spotify_aberto():
    t = TarefaSpotifyTecla()
    assert t.espera_tecla_s <= 3  # play com o Spotify aberto: ~0,3 s medido; desiste em 3 s


@pytest.mark.parametrize("frase", [
    "play", "Play", "dá play", "da play no spotify", "aperta o play", "abre o spotify e dá play",
    "abre meu spotify e clica no play", "toca uma música", "coloca uma música", "volta a tocar",
    "continua a música", "despausa", "toca o spotify", "dá play por favor", "/play"])
def test_frases_de_play_viram_pedido_sem_ia(motor, frase):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.SPOTIFY_TECLA, (frase, d)
    assert d.payload == {"acao": "play"}


@pytest.mark.parametrize("frase", ["pausa", "pause", "pausa a música", "para a música", "para o spotify",
                                   "para de tocar", "/pausa"])
def test_frases_de_pausa_viram_pedido_sem_ia(motor, frase):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.SPOTIFY_TECLA, (frase, d)
    assert d.payload == {"acao": "pausa"}


@pytest.mark.parametrize("frase", ["playlists", "minhas playlists", "pausa para o almoço amanhã às 12h",
                                   "toca esquenta sertanejo", "o play do vídeo travou"])
def test_frases_parecidas_nao_viram_play_pausa(motor, frase):
    d = motor.roteador.decidir(frase)
    assert not (isinstance(d, NovoPedido) and d.task_type is TaskType.SPOTIFY_TECLA), (frase, d)


def test_play_pelo_motor_ponta_a_ponta(motor):
    s = Spotify("parado")
    mod = next(m for m in motor.modulos if m.nome == "playlists")
    falsa = _tecla(s)
    mod.tecla.abrir, mod.tecla.estado, mod.tecla.apertar, mod.tecla.dormir, mod.tecla.musica = (
        falsa.abrir, falsa.estado, falsa.apertar, falsa.dormir, falsa.musica)
    r = _pedir(motor, "dá play")
    assert r.status is Status.COMPLETED, r
    assert s.teclas == 1 and "Tocando" in r.result["message"]


def test_play_e_pausa_no_ajuda(motor):
    ajuda = motor.roteador.texto_ajuda()
    assert "/play" in ajuda and "/pausa" in ajuda


# ---------------------------------------------------------------- música pela busca do Spotify (02/12/2026, "MODO TURBO")
class Busca:
    """Spotify de mentira para a busca, como visto ao vivo em 02/12/2026: depois de abrir a busca, o NOME da área
    ("Busque <texto> | Spotify") já é o novo, mas por `demora` leituras o conteúdo ainda é o da busca `anterior`;
    depois vêm os `resultados` em ordem (o 1º é o "melhor resultado"). `pausar` = resultados que já estão tocando."""
    def __init__(self, resultados, estado="parado", musica="", demora=2, clique_funciona=True, pausar=(),
                 anterior=(), inicio=("Tocar Babydoll de Jamie Miller", "Esquenta Sertanejo Playlist • Spotify",
                                      "Tocar Esquenta Sertanejo")):
        self.anterior = list(anterior)
        self.resultados, self.estado, self.musica_atual, self.demora = list(resultados), estado, musica, demora
        self.clique_funciona, self.pausar, self.inicio = clique_funciona, list(pausar), list(inicio)
        self.abertos, self.cliques, self.leituras_depois, self.buscas_lidas = [], [], 0, []

    def abrir(self, uri):
        self.abertos.append(uri)
        if self.estado == "fechado":
            self.estado = "parado"

    def nomes(self):
        return self.inicio + ["Pausar " + n for n in self.pausar]

    def clicar(self, nome):
        self.cliques.append(nome)
        if self.clique_funciona:
            self.estado, self.musica_atual = "tocando", "Artista - " + nome.split(" de ")[0]
        return True

    def topo_antes(self):
        return ("Tocar " + self.anterior[0]) if self.anterior else None

    def primeiro_da_busca(self, busca, diferente_de=None):
        self.buscas_lidas.append((busca, diferente_de))
        if not self.abertos or self.abertos[-1] != "spotify:search:" + quote(busca):
            return None  # a área da busca ATUAL não está na tela
        self.leituras_depois += 1
        lista = self.anterior if self.leituras_depois <= self.demora else self.resultados
        if not lista:
            return None  # ainda carregando
        top = lista[0]
        if diferente_de is not None and top == diferente_de.split(" ", 1)[1]:
            return None  # conteúdo velho: a tarefa espera
        if top in self.pausar:
            return "Pausar " + top
        self.clicar(top)
        return "Tocar " + top

    def tarefa(self):
        tela = SimpleNamespace(nomes_dos_botoes=self.nomes, clicar_tocar=self.clicar, topo_da_busca=self.topo_antes,
                               tocar_primeiro_da_busca=self.primeiro_da_busca)
        return TarefaSpotifyMusica(abrir=self.abrir, estado=lambda: self.estado, dormir=lambda s: None,
                                   tela=tela, musica=lambda: self.musica_atual)


def _pm(busca):
    return SimpleNamespace(payload={"busca": busca}, request_id="REQ-20261202-0097")


def test_busca_toca_o_primeiro_resultado():
    b = Busca(["MODO TURBO", "MODO TURBO de Luísa Sonza, Pabllo Vittar, Anitta"])
    t = b.tarefa()
    r = t.executar(_pm("modo turbo"), None)
    assert b.abertos == ["spotify:search:modo%20turbo"] and b.cliques == ["MODO TURBO"]
    assert r["message"].startswith("🎵 Tocando: Artista - MODO TURBO") and t.verificar(_pm("x"), r, None).verified
    assert r["resultado"] == "MODO TURBO"


@pytest.mark.parametrize("busca,top", [("got7", "GOT7"), ("just right got7", "Just Right de GOT7"),
                                       ("hard carry got7", "Hard Carry de GOT7"),
                                       ("aquela do chitaozinho", "Evidências de Chitãozinho & Xororó")])
def test_toca_o_top1_mesmo_sem_o_nome_bater(busca, top):
    """02/12/2026, pedido do usuário: "tocar a top1 da lista de busca… n necessariamente tem que ser a que for
    pedida". Antes, "Just Right Got7" era recusado por não bater o nome."""
    b = Busca([top, "Outra"])
    r = b.tarefa().executar(_pm(busca), None)
    assert b.cliques == [top] and top in r["message"]


def test_botoes_velhos_da_tela_nunca_sao_clicados():
    """02/12/2026: "Legião Urbana" tocou "Chico Buarque - A Banda" (sobra da busca anterior). Só conta a área da
    busca atual."""
    b = Busca(["Tempo Perdido de Legião Urbana"], demora=3, inicio=["Tocar A Banda de Chico Buarque"])
    r = b.tarefa().executar(_pm("Legião Urbana"), None)
    assert b.cliques == ["Tempo Perdido de Legião Urbana"] and "Chico" not in r["message"]
    assert {x[0] for x in b.buscas_lidas} == {"Legião Urbana"}


def test_conteudo_velho_com_nome_novo_nao_e_clicado():
    """02/12/2026, ao vivo: a área já dizia "Busque legiao+urbana" mas ainda mostrava "Just Right de GOT7"."""
    b = Busca(["Pais E Filhos"], anterior=["Just Right de GOT7"], demora=4)
    r = b.tarefa().executar(_pm("legiao urbana"), None)
    assert b.cliques == ["Pais E Filhos"] and "GOT7" not in r["message"]


def test_topo_novo_igual_ao_velho_toca_depois_de_esperar():
    b = Busca(["GOT7"], anterior=["GOT7"], demora=10**6)
    r = b.tarefa().executar(_pm("got7 hits"), None)
    assert b.cliques == ["GOT7"] and "Tocando" in r["message"]
    assert b.buscas_lidas[0][1] == "Tocar GOT7" and b.buscas_lidas[-1][1] is None


def test_espacos_vao_codificados_na_busca():
    """02/12/2026: com espaço cru o Spotify recebia só a 1ª palavra ("Busque hard")."""
    b = Busca(["Hard Carry"])
    b.tarefa().executar(_pm("hard carry got7"), None)
    assert b.abertos == ["spotify:search:hard%20carry%20got7"]


def test_top1_que_ja_toca_nao_clica_para_nao_pausar():
    b = Busca(["MODO TURBO"], estado="tocando", musica="Luísa Sonza - MODO TURBO", pausar=["MODO TURBO"])
    r = b.tarefa().executar(_pm("modo turbo"), None)
    assert b.cliques == [] and "já está tocando" in r["message"]


def test_spotify_fechado_abre_antes_de_buscar():
    b = Busca(["MODO TURBO"], estado="fechado")
    b.tarefa().executar(_pm("modo turbo"), None)
    assert b.abertos == ["spotify:", "spotify:search:modo%20turbo"] and b.cliques == ["MODO TURBO"]


def test_busca_que_nao_carrega_nao_toca_nada():
    b = Busca([], demora=10**6)
    with pytest.raises(PlaylistNaoTocou, match="a busca não carregou"):
        b.tarefa().executar(_pm("xyzxyz"), None)
    assert b.cliques == []


def test_clique_que_nao_troca_a_musica_nao_conclui():
    b = Busca(["MODO TURBO"], clique_funciona=False)
    with pytest.raises(PlaylistNaoTocou, match="não consegui confirmar"):
        b.tarefa().executar(_pm("modo turbo"), None)
    assert b.cliques == ["MODO TURBO"]  # um clique só


@pytest.mark.parametrize("area,busca,vale", [
    ("Busque got7 | Spotify", "got7", True), ("Busque GOT7 | Spotify", "got7", True),
    ("Busque legião urbana | Spotify", "legiao urbana", True), ("Busque legiao+urbana | Spotify", "legião urbana", True),
    ("Busque hard%20carry | Spotify", "hard carry", True), ("Busque hard | Spotify", "hard carry got7", False), ("Busque chico | Spotify", "got7", False),
    ("Sua Biblioteca", "got7", False), ("Busque  | Spotify", "", False)])
def test_area_da_busca_so_a_da_busca_atual(area, busca, vale):
    assert e_area_da_busca(area, busca) is vale


def test_primeiro_tocar_e_o_primeiro_botao_de_tocar_ou_pausar():
    assert primeiro_tocar(["Voltar", "Tocar GOT7", "Tocar Outra"]) == "Tocar GOT7"
    assert primeiro_tocar(["Pausar GOT7", "Tocar Outra"]) == "Pausar GOT7"
    assert primeiro_tocar(["Voltar"]) is None


def test_toca_x_que_nao_e_playlist_cai_na_busca_top1(cadastro):
    """"toca got7" era tratado como playlist e respondia "Não achei a playlist". Agora toca o 1º da busca."""
    s = Spotify("parado", biblioteca=BIBLIOTECA)
    pedidos = []

    def buscar(busca):
        pedidos.append(busca)
        return {"busca": busca, "resultado": "GOT7", "conferido": True, "clicou": True, "jeito": "busca",
                "message": "🎵 Tocando: GOT7 - Just Right"}
    t = TarefaPlaylistTocar(cadastro, abrir=s.abrir, estado=lambda: s.estado, apertar=s.apertar,
                            dormir=lambda x: None, tela=SimpleNamespace(biblioteca=s.ler, clicar_tocar=s.clicar),
                            musica=lambda: s.musica, buscar=buscar)
    r = t.executar(_req("got7"), None)
    assert pedidos == ["got7"] and r["nome"] == "GOT7" and "Tocando" in r["message"]
    assert t.verificar(_req("x"), r, None).verified and s.cliques == [] and s.teclas == 0


@pytest.mark.parametrize("texto,limpo", [("modo turbo", "modo turbo"), ("  MODO   TURBO!! ", "MODO TURBO"),
                                         ("spotify:track:abc", "spotify track abc"), ("a\nb\x00c", "a b c"),
                                         ("x" * 300, "x" * 100), ("...", "")])
def test_limpar_busca_nao_deixa_mexer_na_uri(texto, limpo):
    assert limpar_busca(texto) == limpo


@pytest.mark.parametrize("frase,busca", [
    ("toca modo turbo", "modo turbo"), ("Toca MODO TURBO", "MODO TURBO"), ("coloca a música Evidências", "Evidências"),
    ("põe Anitta no spotify", "Anitta"), ("me toca modo turbo da luisa sonza!", "modo turbo da luisa sonza"),
    ("/musica modo turbo", "modo turbo")])
def test_frases_de_musica_viram_busca_sem_ia(motor, frase, busca):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.SPOTIFY_MUSICA, (frase, d)
    assert d.payload == {"busca": busca}


@pytest.mark.parametrize("frase,tipo", [
    ("toca uma música", TaskType.SPOTIFY_TECLA), ("toca a playlist esquenta sertanejo", TaskType.PLAYLIST_TOCAR),
    ("dá play", TaskType.SPOTIFY_TECLA)])
def test_playlist_e_play_continuam_com_prioridade(motor, frase, tipo):
    assert motor.roteador.decidir(frase).task_type is tipo


@pytest.mark.parametrize("frase", ["põe sabão em pó na lista de compras", "coloca leite na lista",
                                   "bota um lembrete amanhã às 9h"])
def test_poe_e_coloca_sem_musica_nem_spotify_nao_e_musica(motor, frase):
    d = motor.roteador.decidir(frase)
    assert not (isinstance(d, NovoPedido) and d.task_type is TaskType.SPOTIFY_MUSICA), (frase, d)


def test_musica_pelo_motor_ponta_a_ponta(motor):
    b = Busca(["MODO TURBO"])
    mod = next(m for m in motor.modulos if m.nome == "playlists")
    falsa = b.tarefa()
    mod.musica.abrir, mod.musica.estado, mod.musica.dormir, mod.musica.tela, mod.musica.musica = (
        falsa.abrir, falsa.estado, falsa.dormir, falsa.tela, falsa.musica)
    r = _pedir(motor, "toca modo turbo")
    assert r.status is Status.COMPLETED, r
    assert b.cliques == ["MODO TURBO"] and "Tocando" in r.result["message"]
    assert "/musica" in motor.roteador.texto_ajuda()


def test_nome_igual_a_playlist_da_biblioteca_toca_a_sua_sem_buscar():
    """02/12/2026: logo depois de religar, "toca esquenta sertanejo" caiu na busca e tocou OUTRA playlist."""
    b = Busca(["ESQUENTA SERTANEJO 2024 🔥"])
    t = b.tarefa()
    r = t.executar(_pm("esquenta sertanejo"), None)
    assert b.cliques == ["Esquenta Sertanejo"] and b.abertos == []  # nem abriu a busca
    assert "sua playlist" in r["message"] and t.verificar(_pm("x"), r, None).verified


def test_nome_so_parecido_com_a_biblioteca_vai_para_a_busca():
    b = Busca(["ESQUENTA SERTANEJO 2024 🔥"])
    b.tarefa().executar(_pm("esquenta sertanejo 2024"), None)
    assert b.abertos == ["spotify:search:esquenta%20sertanejo%202024"] and b.cliques == ["ESQUENTA SERTANEJO 2024 🔥"]
