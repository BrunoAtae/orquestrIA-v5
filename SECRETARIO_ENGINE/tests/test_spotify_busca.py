"""04/12/2026: "toca X" procura música -> banda -> playlist -> podcast e só toca o que for parecido; senão, "não entendi"."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.contracts import Status, TaskType
from app.integrations.payloads_nuvem import validar
from app.secretario.regras import entender
from tests.nuvem_api import HA, A
from tests.nuvem_f7 import conectar, srv  # noqa: F401 - fixture


def _mus(id_, nome, artista, art_id=None, album=None):
    return {"uri": f"spotify:track:{id_}", "name": nome, "album": {"uri": f"spotify:album:{album or id_}"},
            "artists": [{"id": art_id or artista.lower(), "name": artista}]}


def _art(id_, nome):
    return {"id": id_, "uri": f"spotify:artist:{id_}", "name": nome}


def _pl(id_, nome):
    return {"uri": f"spotify:playlist:{id_}", "name": nome}


def _prepara(srv):  # noqa: F811
    assert "Pronto" in conectar(srv, HA, "spotify").text
    srv.web.aparelhos[A] = [{"id": "cel-a", "name": "Celular", "is_active": True}]
    srv.web.playlists[A] = [{"name": "Treino", "uri": "spotify:playlist:treino"}]


def _toca(srv, payload):  # noqa: F811
    req = srv.pedido(TaskType.INT_SPOTIFY_TOCAR, payload)
    return req, srv.web.tocando.get(A)


def test_payload_busca_e_tipo():
    assert validar(TaskType.INT_SPOTIFY_TOCAR, {"busca": "Evidências"}) == \
        {"busca": "Evidências", "tipo": None, "playlist": None, "estilo": None}
    assert validar(TaskType.INT_SPOTIFY_TOCAR, {"busca": "x", "tipo": "podcast"})["tipo"] == "podcast"
    for ruim in ({"busca": "x", "estilo": "rock"}, {"playlist": "x", "tipo": "musica"},
                 {"busca": "x", "tipo": "album"}):
        with pytest.raises(ValueError):
            validar(TaskType.INT_SPOTIFY_TOCAR, ruim)


@pytest.mark.parametrize("frase, payload", [
    ("toca Evidências", {"busca": "Evidências"}),
    ("toca a música Bohemian Rhapsody", {"busca": "Bohemian Rhapsody", "tipo": "musica"}),
    ("toca as músicas do Queen", {"busca": "Queen", "tipo": "banda"}),
    ("toca a banda Legião Urbana aí", {"busca": "Legião Urbana", "tipo": "banda"}),
    ("toca o podcast Nerdcast", {"busca": "Nerdcast", "tipo": "podcast"}),
    ("toca o último episódio do Flow", {"busca": "Flow", "tipo": "podcast"}),
    ("toca a playlist Treino", {"playlist": "Treino"}),
    ("bota pra tocar Coldplay", {"busca": "Coldplay"}),
    ("toca um rock aí", {"busca": "rock"}),
    # fala solta de verdade (04/12/2026, 2ª rodada)
    ("Secretário, toca aí Bohemian Rhapsody, por favor", {"busca": "Bohemian Rhapsody"}),
    ("quero ouvir Evidências", {"busca": "Evidências"}),
    ("coloca Coldplay agora", {"busca": "Coldplay"}),
    ("me toca evidências pra mim", {"busca": "evidências"}),
    ("toca música do Queen", {"busca": "Queen", "tipo": "banda"}),
    ("toca uma do Queen", {"busca": "Queen", "tipo": "banda"}),
    ("quero escutar o último episódio do Nerdcast", {"busca": "Nerdcast", "tipo": "podcast"}),
    ("Toca a música Tempo Perdido da Legião Urbana", {"busca": "Tempo Perdido da Legião Urbana", "tipo": "musica"}),
])
def test_regras_entendem_o_que_tocar(frase, payload):
    sp = ZoneInfo("America/Sao_Paulo")
    i = entender(frase, datetime(2026, 12, 4, 10, 0, tzinfo=sp), sp)
    assert i is not None and i.tipo is TaskType.INT_SPOTIFY_TOCAR and i.payload == payload


def test_musica_vem_primeiro_mesmo_com_erro_de_digitacao(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["bohemian rapsody"] = {
        "track": [_mus("t1", "Bohemian Rhapsody - Remastered 2011", "Queen", album="alb1")],
        "artist": [_art("queen", "Queen")],
        "playlist": [_pl("p1", "Bohemian Rhapsody Vibes")]}
    req, tocando = _toca(srv, {"busca": "bohemian rapsody"})
    assert req.status is Status.COMPLETED, req.result
    # toca o álbum a partir da música: depois dela o som continua
    assert tocando["context_uri"] == "spotify:album:alb1" and tocando["offset"] == {"uri": "spotify:track:t1"}
    assert req.result["achou"] == "musica" and "de Queen" in req.result["resposta"]
    assert srv.web.buscas[-1]["type"] == "track,artist,playlist,show"   # uma chamada só


def test_musica_com_o_nome_da_banda_junto(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["evidencias chitaozinho e xororo"] = {"track": [
        _mus("t0", "Evidências - Ao Vivo", "Ana Carolina"), _mus("t1", "Evidências", "Chitãozinho & Xororó")]}
    req, tocando = _toca(srv, {"busca": "evidencias chitaozinho e xororo"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["offset"] == {"uri": "spotify:track:t1"}


@pytest.mark.parametrize("frase", ["bota arroz na lista", "coloca um lembrete amanhã às 9"])
def test_bota_e_coloca_de_outras_coisas_nao_viram_musica(frase):
    sp = ZoneInfo("America/Sao_Paulo")
    i = entender(frase, datetime(2026, 12, 4, 10, 0, tzinfo=sp), sp)
    assert i is None or i.tipo is not TaskType.INT_SPOTIFY_TOCAR


def test_musica_com_parte_do_nome_do_artista(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["tempo perdido legiao"] = {"track": [
        _mus("t5", "Índios", "Legião Urbana"), _mus("t6", "Tempo Perdido", "Legião Urbana")]}
    req, tocando = _toca(srv, {"busca": "tempo perdido legiao"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["offset"] == {"uri": "spotify:track:t6"}


def test_nome_da_banda_toca_a_banda_e_nao_uma_musica_com_esse_nome(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["Queen"] = {
        "track": [_mus("t1", "Bohemian Rhapsody", "Queen"), _mus("t2", "Queen", "Outra Cantora", "outra")],
        "artist": [_art("queen", "Queen")]}
    req, tocando = _toca(srv, {"busca": "Queen"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["context_uri"] == "spotify:artist:queen" and req.result["achou"] == "banda"


def test_sem_musica_nem_banda_vai_para_playlist_e_depois_podcast(srv):  # noqa: F811
    _prepara(srv)
    lixo = {"track": [_mus("t9", "Outra Coisa", "Fulano")], "artist": [_art("x", "Fulano")]}
    srv.web.busca["modo turbo"] = {**lixo, "playlist": [_pl("pq", "Qualquer"), _pl("mt", "MODO TURBO 🔥")]}
    req, tocando = _toca(srv, {"busca": "modo turbo"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["context_uri"] == "spotify:playlist:mt"

    srv.web.busca["nerdcast"] = {**lixo, "show": [{"id": "nc", "uri": "spotify:show:nc", "name": "NerdCast"}]}
    srv.web.episodios["nc"] = [{"uri": "spotify:episode:novo", "name": "Ep 1000"}]
    req, tocando = _toca(srv, {"busca": "nerdcast"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["uris"] == ["spotify:episode:novo"] and req.result["achou"] == "podcast"


def test_playlist_da_pessoa_com_o_nome_exato_ganha(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["treino"] = {"track": [_mus("t1", "Treino", "MC Alguém")]}
    req, tocando = _toca(srv, {"busca": "treino"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["context_uri"] == "spotify:playlist:treino"


def test_tipo_dito_olha_so_aquele_tipo(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["Flow"] = {"show": [{"id": "flow", "uri": "spotify:show:flow", "name": "Flow Podcast"},
                                      {"id": "f2", "uri": "spotify:show:f2", "name": "Flow"}]}
    srv.web.episodios["f2"] = [{"uri": "spotify:episode:f2e"}]
    req, tocando = _toca(srv, {"busca": "Flow", "tipo": "podcast"})
    assert req.status is Status.COMPLETED, req.result
    assert srv.web.buscas[-1]["type"] == "show" and tocando["uris"] == ["spotify:episode:f2e"]


def test_genero_na_busca_vira_estilo(srv):  # noqa: F811
    _prepara(srv)
    srv.web.playlists[A].append({"name": "Rock Nacional", "uri": "spotify:playlist:rock"})
    req, tocando = _toca(srv, {"busca": "rock"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["context_uri"] == "spotify:playlist:rock" and not srv.web.buscas


def test_nada_parecido_diz_que_nao_entendeu_e_nao_toca(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["xablau do zé"] = {"track": [_mus("t1", "Zé Ninguém", "Banda X")],
                                     "artist": [_art("b", "Banda X")], "playlist": [_pl("p", "Top Brasil")],
                                     "show": [{"id": "s", "uri": "spotify:show:s", "name": "Café com Zé"}]}
    req, tocando = _toca(srv, {"busca": "xablau do zé"})
    assert req.status is not Status.COMPLETED
    assert tocando is None
    assert "Não entendi" in str(req.result) or "Não entendi" in str(req.error)


# ------------------------------------------------ nome escrito errado (05/12/2026)
def _modulo(srv):  # noqa: F811
    return next(m for m in srv.motor.modulos if getattr(m, "nome", "") == "integracoes_nuvem")


def test_escrito_como_se_fala_acha_pelo_som_sem_ia(srv):  # noqa: F811
    _prepara(srv)
    srv.web.busca["xau mendis"] = {"track": [_mus("t1", "Mercy", "Shawn Mendes")],
                                   "artist": [_art("sm", "Shawn Mendes")]}
    req, tocando = _toca(srv, {"busca": "xau mendis"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["context_uri"] == "spotify:artist:sm"
    srv.web.busca["ALELUIA DE BON JOVI"] = {"track": [_mus("t2", "It's My Life", "Bon Jovi", "bj"),
                                                      _mus("t3", "Hallelujah", "Bon Jovi", "bj")]}
    req, tocando = _toca(srv, {"busca": "ALELUIA DE BON JOVI"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["offset"] == {"uri": "spotify:track:t3"}


def test_sem_achar_a_ia_corrige_o_nome_uma_vez(srv):  # noqa: F811
    from tests.test_secretario_ia import GatewayFalso
    _prepara(srv)
    gw = GatewayFalso("Evidências")
    _modulo(srv).servicos.gateway = gw
    srv.web.busca["evnidencias"] = {"track": [_mus("t9", "Outra Coisa", "Fulano")]}
    srv.web.busca["Evidências"] = {"track": [_mus("t1", "Evidências", "Chitãozinho & Xororó")]}
    req, tocando = _toca(srv, {"busca": "evnidencias"})
    assert req.status is Status.COMPLETED, req.result
    assert tocando["offset"] == {"uri": "spotify:track:t1"}
    assert "Entendi \"Evidências\"" in req.result["resposta"] and len(gw.chamadas) == 1
    assert gw.chamadas[0]["texto"] == "evnidencias"


def test_ia_sem_saber_fica_o_nao_entendi(srv):  # noqa: F811
    from tests.test_secretario_ia import GatewayFalso
    _prepara(srv)
    _modulo(srv).servicos.gateway = GatewayFalso("NADA")
    srv.web.busca["xablau"] = {"track": [_mus("t9", "Outra Coisa", "Fulano")]}
    req, tocando = _toca(srv, {"busca": "xablau"})
    assert req.status is not Status.COMPLETED and tocando is None
    assert "Não entendi" in str(req.error)
