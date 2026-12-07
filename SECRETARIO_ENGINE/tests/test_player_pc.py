"""05/12/2026: player do Spotify do PC pela porta (título da janela + tecla de mídia, sem pedido na fila)."""
from fastapi.testclient import TestClient

from app.api.player_pc import PlayerPC
from app.api.porta import criar_app

PORTA = 8766
SENHA = "p" * 43


class Falso:
    def __init__(self, titulos):
        self.titulos, self.apertadas, self.esperas = titulos, [], []

    def player(self):
        return PlayerPC(ler_titulos=lambda: self.titulos, apertar=self.apertadas.append, esperar=self.esperas.append)


def test_agora_tocando_separa_artista_e_musica():
    p = Falso(["Legião Urbana - Tempo Perdido - Ao Vivo"]).player()
    assert p.agora() == {"estado": "tocando", "artista": "Legião Urbana", "musica": "Tempo Perdido - Ao Vivo"}


def test_agora_parado_fechado_desconhecido():
    for titulos, estado in ((["Spotify Premium"], "parado"), ([], "fechado"), (None, "desconhecido")):
        assert Falso(titulos).player().agora() == {"estado": estado, "musica": "", "artista": ""}


def test_titulo_sem_traco_vira_musica():
    assert Falso(["Advertisement"]).player().agora() == {"estado": "tocando", "musica": "Advertisement",
                                                         "artista": ""}


def test_leitura_que_quebra_vira_desconhecido():
    def quebra():
        raise OSError("sem win32")
    assert PlayerPC(ler_titulos=quebra, apertar=print, esperar=print).agora()["estado"] == "desconhecido"


def test_tecla_aperta_e_devolve_agora():
    f = Falso(["Queen - Bohemian Rhapsody"])
    assert f.player().tecla("proxima") == {"estado": "tocando", "artista": "Queen", "musica": "Bohemian Rhapsody"}
    assert f.apertadas == ["proxima"] and f.esperas == [0.35]


def test_rotas_pedem_senha_e_recusam_tecla_estranha(cfg):
    f = Falso(["Queen - Bohemian Rhapsody"])
    cli = TestClient(criar_app(cfg, PORTA, SENHA, player=f.player()), base_url=f"http://127.0.0.1:{PORTA}")
    cab = {"Authorization": f"Bearer {SENHA}"}
    assert cli.get("/spotify/agora").status_code == 401
    assert cli.post("/spotify/tecla", json={"tecla": "proxima"}).status_code == 401
    for ruim in ({"tecla": "parar"}, {"tecla": "volume"}, {"tecla": "proxima", "x": 1}):
        assert cli.post("/spotify/tecla", json=ruim, headers=cab).status_code == 422
    assert f.apertadas == []
    r = cli.get("/spotify/agora", headers=cab)
    assert r.status_code == 200 and r.json()["musica"] == "Bohemian Rhapsody"
    r = cli.post("/spotify/tecla", json={"tecla": "anterior"}, headers=cab)
    assert r.status_code == 200 and f.apertadas == ["anterior"] and r.json()["artista"] == "Queen"
    # pedido vindo de outro site é barrado como nas outras rotas
    assert cli.post("/spotify/tecla", json={"tecla": "proxima"},
                    headers={**cab, "Origin": "https://malvado.com"}).status_code == 403
