"""F7, Tarefa 5: Spotify pela API oficial, na conta de cada usuário (Spotify de mentira)."""
from app.core.contracts import Status, TaskType
from app.core.permissions import REGRAS, Nivel
from app.integrations.cofre_nuvem import CofreSupabase
from app.nuvem.postgrest import ClientePostgrest
from tests.armazens import B, E, E2
from tests.nuvem_f7 import ENV_F7, conectar, srv  # noqa: F401 - fixture
from tests.nuvem_api import HA, HB, A

PLAYLISTS = [{"name": "Esquenta Sertanejo 2026", "uri": "spotify:playlist:sert"},
             {"name": "Foco no trabalho", "uri": "spotify:playlist:foco"}]
CELULAR = {"id": "cel-a", "name": "Celular", "is_active": True}


def _tarefa(srv, tipo):  # noqa: F811
    mod = next(m for m in srv.motor.modulos if m.nome == "integracoes_nuvem")
    t = mod.tarefas()[tipo]
    t.dormir = lambda s: None
    return t


def test_niveis():
    assert REGRAS[TaskType.INT_SPOTIFY_TOCAR][0] is Nivel.P1
    assert REGRAS[TaskType.INT_SPOTIFY_PAUSAR][0] is Nivel.P1
    assert REGRAS[TaskType.INT_SPOTIFY_PLAYLISTS][0] is Nivel.P0


def test_toca_playlist_por_nome_aproximado(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    srv.web.playlists[A] = PLAYLISTS
    srv.web.aparelhos[A] = [{"id": "pc", "name": "PC", "is_active": False}, CELULAR]
    req = srv.pedido("int_spotify_tocar", {"playlist": "esquenta sertanejo"})
    assert req.status is Status.COMPLETED, req.error
    assert srv.web.tocando[A]["context_uri"] == "spotify:playlist:sert" and "device_id=cel-a" in srv.web.tocando[A]["query"]
    assert "Esquenta Sertanejo 2026" in req.result["resposta"]
    pausa = srv.pedido("int_spotify_pausar", {})
    assert pausa.status is Status.COMPLETED and A not in srv.web.tocando


def test_playlist_que_nao_existe(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    srv.web.playlists[A] = PLAYLISTS
    srv.web.aparelhos[A] = [CELULAR]
    req = srv.pedido("int_spotify_tocar", {"playlist": "metal pesado"})
    assert req.status is Status.FAILED and "Não achei a playlist" in req.error.message


def test_paginacao_das_playlists(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    srv.web.playlists[A] = [{"name": f"Lista {i}", "uri": f"spotify:playlist:{i}"} for i in range(120)]
    req = srv.pedido("int_spotify_playlists", {})
    assert req.status is Status.COMPLETED and "Lista 0" in req.result["resposta"]
    paginas = [c for c in srv.web.chamadas if "/me/playlists" in c[1]]
    assert len(paginas) == 3


def test_sem_premium_frase_clara(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    srv.web.playlists[A], srv.web.aparelhos[A], srv.web.premium[A] = PLAYLISTS, [CELULAR], False
    req = srv.pedido("int_spotify_tocar", {"playlist": "foco"})
    assert req.status is Status.FAILED and req.error.message == "Precisa do Spotify Premium para tocar por aqui."


def test_sem_aparelho_frase_clara(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    srv.web.playlists[A] = PLAYLISTS
    req = srv.pedido("int_spotify_tocar", {"playlist": "foco"})
    assert req.status is Status.FAILED and req.error.message == "Abra o Spotify em algum aparelho e tente de novo."
    req = srv.pedido("int_spotify_pausar", {})
    assert req.error.message == "Abra o Spotify em algum aparelho e tente de novo."


def test_renova_token_e_grava_novo_refresh(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    cli = ClientePostgrest("https://teste.supabase.co", "k", transporte=srv.web)
    cofre = CofreSupabase(cli, A, E, "spotify", ENV_F7["ORQUESTRIA_CHAVE_COFRE"])
    antigo = cofre.ler("spotify_refresh")
    srv.web.spotify_novo_refresh = True
    srv.web.playlists[A] = PLAYLISTS
    assert srv.pedido("int_spotify_playlists", {}).status is Status.COMPLETED
    novo = cofre.ler("spotify_refresh")
    assert novo and novo != antigo and srv.web.refresh[novo] == A
    basic = [c for c in srv.web.chamadas if c[1].startswith("https://accounts.spotify.com/api/token")][-1][2]
    assert basic["Authorization"].startswith("Basic ")


def test_429_respeita_retry_after_uma_vez(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    srv.web.playlists[A] = PLAYLISTS
    t = _tarefa(srv, TaskType.INT_SPOTIFY_PLAYLISTS)
    esperas = []
    t.dormir = esperas.append
    srv.web.limite_429 = 1
    req = srv.pedido("int_spotify_playlists", {})
    assert req.status is Status.COMPLETED and len(esperas) == 1
    srv.web.limite_429 = 5
    req = srv.pedido("int_spotify_playlists", {})
    assert req.status is Status.FAILED and "esperar um pouco" in req.error.message and len(esperas) == 2


def test_dono_a_usa_so_conta_de_a(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    conectar(srv, HB, "spotify", pessoa=B)
    srv.web.playlists[A] = PLAYLISTS
    srv.web.playlists[B] = [{"name": "Só de B", "uri": "spotify:playlist:b"}]
    req = srv.pedido("int_spotify_playlists", {})
    assert "Esquenta" in req.result["resposta"] and "Só de B" not in req.result["resposta"]
    req = srv.pedido("int_spotify_playlists", {}, dono=B, espaco=E2)
    assert "Só de B" in req.result["resposta"] and "Esquenta" not in req.result["resposta"]


def test_conversa_toca(srv):  # noqa: F811
    conectar(srv, HA, "spotify")
    srv.web.playlists[A], srv.web.aparelhos[A] = PLAYLISTS, [CELULAR]
    conversa = srv.mensagem("toca esquenta sertanejo")
    assert "Vou tocar" in conversa.result["resposta"]
    srv.girar()
    assert srv.web.tocando[A]["context_uri"] == "spotify:playlist:sert"
