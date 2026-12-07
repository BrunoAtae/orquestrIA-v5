"""04/12/2026: "bota meu rock aí" — tocar por estilo (playlist dele, o que ele ouve, ou a busca) e o Haiku pedindo."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.contracts import Status, TaskType
from app.integrations.payloads_nuvem import validar
from app.secretario.interpretar_ia import interpretar
from tests.armazens import B, E
from tests.nuvem_api import HA, A
from tests.nuvem_f7 import conectar, srv  # noqa: F401 - fixture
from tests.test_secretario_ia import GatewayFalso

SP = ZoneInfo("America/Sao_Paulo")
AGORA = datetime(2026, 12, 4, 10, 0, tzinfo=SP)


def _art(i, *generos):
    return {"id": f"art{i}", "name": f"Artista {i}", "genres": list(generos)}


def _mus(i, artista):
    return {"uri": f"spotify:track:m{i}", "name": f"Música {i}", "artists": [{"id": artista}]}


def test_payload_pede_playlist_ou_estilo_um_so():
    assert validar(TaskType.INT_SPOTIFY_TOCAR, {"estilo": "rock"})["estilo"] == "rock"
    assert validar(TaskType.INT_SPOTIFY_TOCAR, {"playlist": "Treino"})["playlist"] == "Treino"
    for ruim in ({}, {"playlist": "a b", "estilo": "rock"}):
        with pytest.raises(ValueError):
            validar(TaskType.INT_SPOTIFY_TOCAR, ruim)


def test_haiku_pode_pedir_spotify_agenda_e_email_mas_nao_criar_compromisso():
    i = interpretar("bota meu rock aí", A, E, AGORA, GatewayFalso({"tipo": "int_spotify_tocar",
                                                                    "payload": {"estilo": "rock"}}))
    assert i.tipo is TaskType.INT_SPOTIFY_TOCAR and i.payload == {"estilo": "rock"}
    assert interpretar("tenho algo amanhã?", A, E, AGORA,
                       GatewayFalso({"tipo": "int_agenda_ler", "payload": {"dia": "amanha"}})).tipo \
        is TaskType.INT_AGENDA_LER
    gw = GatewayFalso({"tipo": "int_agenda_criar", "payload": {"titulo": "x", "inicio": "2026-12-05"}})
    assert interpretar("marca algo", A, E, AGORA, gw) is None
    assert "int_spotify_tocar" in gw.chamadas[0]["sistema"]
    # payload errado (os dois campos) é recusado
    gw = GatewayFalso({"tipo": "int_spotify_tocar", "payload": {"estilo": "rock", "playlist": "x"}})
    assert interpretar("bota rock", A, E, AGORA, gw) is None


def _prepara(srv):  # noqa: F811
    assert "Pronto" in conectar(srv, HA, "spotify").text
    srv.web.aparelhos[A] = [{"id": "cel-a", "name": "Celular", "is_active": True}]
    srv.web.playlists[A] = [{"name": "Esquenta Sertanejo", "uri": "spotify:playlist:sert"}]


def test_estilo_acha_playlist_da_pessoa_pelo_nome(srv):  # noqa: F811
    _prepara(srv)
    srv.web.playlists[A].append({"name": "Rock Nacional 2026", "uri": "spotify:playlist:rock"})
    req = srv.pedido(TaskType.INT_SPOTIFY_TOCAR, {"estilo": "rock"})
    assert req.status is Status.COMPLETED, req.result
    assert srv.web.tocando[A]["context_uri"] == "spotify:playlist:rock"


def test_estilo_toca_o_que_a_pessoa_ouve_recentes_primeiro(srv):  # noqa: F811
    _prepara(srv)
    srv.web.top_artistas[A] = [_art(1, "hard rock"), _art(2, "sertanejo universitario"), _art(3, "rock")]
    srv.web.recentes[A] = [_mus(9, "art3"), _mus(8, "art2")]
    srv.web.top_musicas[A] = [_mus(1, "art1"), _mus(2, "art2"), _mus(9, "art3")]
    req = srv.pedido(TaskType.INT_SPOTIFY_TOCAR, {"estilo": "Rock"})
    assert req.status is Status.COMPLETED, req.result
    assert srv.web.tocando[A]["uris"] == ["spotify:track:m9", "spotify:track:m1"]   # sem sertanejo, sem repetir
    assert "cel-a" in srv.web.tocando[A]["query"]


def test_sem_nada_dele_usa_a_busca_e_conta_antiga_sem_escopo_nao_quebra(srv):  # noqa: F811
    _prepara(srv)
    srv.web.sem_escopo_top.add(A)
    srv.web.busca["forro"] = [{"name": "Forró das Antigas", "uri": "spotify:playlist:forro"}]
    req = srv.pedido(TaskType.INT_SPOTIFY_TOCAR, {"estilo": "forro"})
    assert req.status is Status.COMPLETED, req.result
    assert srv.web.tocando[A]["context_uri"] == "spotify:playlist:forro"
    assert "busca do Spotify" in req.result["resposta"]


def test_toca_x_sem_playlist_x_vira_estilo_e_nada_achado_diz_claro(srv):  # noqa: F811
    _prepara(srv)
    srv.web.top_artistas[A] = [_art(1, "rock")]
    srv.web.recentes[A] = [_mus(1, "art1")]
    assert "Vou tocar" in srv.mensagem("toca um rock aí").result["resposta"]
    srv.girar()
    assert srv.web.tocando[A]["uris"] == ["spotify:track:m1"]
    req = srv.pedido(TaskType.INT_SPOTIFY_TOCAR, {"playlist": "lista que nao existe"})
    assert req.status is not Status.COMPLETED
    assert B not in srv.web.tocando
