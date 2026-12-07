"""F7: Spotify pela API oficial (Web API), na conta de cada usuário. Não usa tela nem tecla de mídia.

- `SpotifyAuth.token()`: renova com o refresh token do cofre (Basic id:segredo). Se o Spotify mandar um refresh
  token novo, grava no cofre.
- Erros com frase clara: sem Premium, sem aparelho aberto, limite (429: espera o Retry-After UMA vez).
"""
from __future__ import annotations

import base64
import time
from typing import Callable, Optional

from app.integrations.base import Cofre, Http, IntegracaoErro

URL_TOKEN = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
CHAVE_REFRESH = "spotify_refresh"
ESPERA_MAX_S = 10.0

SEM_PREMIUM = "Precisa do Spotify Premium para tocar por aqui."
SEM_APARELHO = "Abra o Spotify em algum aparelho e tente de novo."
LIMITE = "O Spotify pediu para esperar um pouco. Tente de novo daqui a pouco."


class SpotifyErro(Exception):
    """Frase para a pessoa ler."""


class SpotifyAuth:
    def __init__(self, cofre: Cofre, cliente: dict, http: Optional[Http] = None, relogio=time.time):
        self.cofre, self.cliente = cofre, dict(cliente)
        self.http = http or Http(segredos=self._segredos)
        self._relogio = relogio
        self._acesso: Optional[str] = None
        self._vence_em = 0.0

    def _segredos(self) -> list:
        try:
            s = [self._acesso, self.cliente.get("client_secret"), self.cofre.ler(CHAVE_REFRESH)]
        except Exception:  # noqa: BLE001
            s = [self._acesso, self.cliente.get("client_secret")]
        return [x for x in s if x]

    def token(self) -> str:
        if self._acesso and self._relogio() < self._vence_em - 60:
            return self._acesso
        refresh = self.cofre.ler(CHAVE_REFRESH)
        if not refresh:
            raise IntegracaoErro("nao_conectada", "Spotify não conectado.")
        par = f"{self.cliente['client_id']}:{self.cliente['client_secret']}".encode()
        try:
            r = self.http.chamar("POST", URL_TOKEN, form={"grant_type": "refresh_token", "refresh_token": refresh},
                                 headers={"Authorization": "Basic " + base64.b64encode(par).decode()})
        except IntegracaoErro as e:
            if e.status in (400, 401):
                raise IntegracaoErro("credenciais", "A conexão com o Spotify venceu ou foi revogada.",
                                     status=e.status) from None
            raise
        if r.get("refresh_token") and r["refresh_token"] != refresh:
            self.cofre.gravar(CHAVE_REFRESH, str(r["refresh_token"]))
        self._acesso = str(r["access_token"])
        self._vence_em = self._relogio() + float(r.get("expires_in", 3600))
        return self._acesso


class Spotify:
    def __init__(self, auth: SpotifyAuth, dormir: Callable[[float], None] = time.sleep):
        self.auth, self.http, self.dormir = auth, auth.http, dormir

    def _chamar(self, metodo: str, caminho: str, **kw):
        for tentativa in (1, 2):
            try:
                return self.http.chamar(metodo, API + caminho, headers={"Authorization": f"Bearer {self.auth.token()}"},
                                        **kw)
            except IntegracaoErro as e:
                if e.status == 429 and tentativa == 1:
                    self.dormir(min(ESPERA_MAX_S, 1.0))   # Retry-After não chega até aqui pelo Http: espera curta
                    continue
                if e.status == 429:
                    raise SpotifyErro(LIMITE) from None
                if e.status == 403 and "premium" in str(e).lower():
                    raise SpotifyErro(SEM_PREMIUM) from None
                if e.status == 404 and ("NO_ACTIVE_DEVICE" in str(e) or "device" in str(e).lower()):
                    raise SpotifyErro(SEM_APARELHO) from None
                raise
        raise SpotifyErro(LIMITE)

    def aparelhos(self) -> list[dict]:
        return list(self._chamar("GET", "/me/player/devices").get("devices") or [])

    def minhas_playlists(self, limite: int = 200) -> list[dict]:
        saida, ini = [], 0
        while len(saida) < limite:
            r = self._chamar("GET", "/me/playlists", params={"limit": 50, "offset": ini})
            itens = r.get("items") or []
            saida.extend(itens)
            if not r.get("next") or not itens:
                break
            ini += len(itens)
        return saida[:limite]

    def tocar(self, context_uri: str, device_id: Optional[str] = None, comecar_em: Optional[str] = None) -> None:
        """Toca um contexto (álbum, artista, playlist). `comecar_em`: URI da faixa por onde começar no álbum."""
        corpo: dict = {"context_uri": context_uri}
        if comecar_em:
            corpo["offset"] = {"uri": comecar_em}
        self._chamar("PUT", "/me/player/play", json_corpo=corpo,
                     params={"device_id": device_id} if device_id else None)

    def pausar(self) -> None:
        self._chamar("PUT", "/me/player/pause")

    # ------------------------------------------------ "bota meu rock aí" (escopos user-top-read e recently-played)
    def mais_ouvidos(self, tipo: str, periodo: str = "short_term", limite: int = 50) -> list[dict]:
        """tipo "artists" (vem com os gêneros) ou "tracks". Período: short_term (~4 semanas) ou medium_term."""
        r = self._chamar("GET", f"/me/top/{tipo}", params={"time_range": periodo, "limit": limite})
        return [x for x in (r.get("items") or []) if x]

    def tocadas_recentes(self, limite: int = 50) -> list[dict]:
        r = self._chamar("GET", "/me/player/recently-played", params={"limit": limite})
        return [x["track"] for x in (r.get("items") or []) if x and x.get("track")]

    def buscar_playlists(self, termo: str, limite: int = 10) -> list[dict]:
        r = self._chamar("GET", "/search", params={"q": termo, "type": "playlist", "limit": limite})
        return [x for x in ((r.get("playlists") or {}).get("items") or []) if x and x.get("uri")]

    def buscar(self, termo: str, tipos: tuple[str, ...] = ("track", "artist", "playlist", "show"),
               limite: int = 10) -> dict[str, list[dict]]:
        """Uma chamada só para todos os tipos: {"track": [...], "artist": [...], ...}, na ordem do Spotify."""
        r = self._chamar("GET", "/search", params={"q": termo, "type": ",".join(tipos), "limit": limite,
                                                    "market": "from_token"})
        return {t: [x for x in ((r.get(t + "s") or {}).get("items") or []) if x and x.get("uri")] for t in tipos}

    def ultimo_episodio(self, show_id: str) -> Optional[str]:
        r = self._chamar("GET", f"/shows/{show_id}/episodes", params={"limit": 1, "market": "from_token"})
        itens = [x for x in (r.get("items") or []) if x and x.get("uri")]
        return str(itens[0]["uri"]) if itens else None

    def tocar_musicas(self, uris: list[str], device_id: Optional[str] = None) -> None:
        self._chamar("PUT", "/me/player/play", json_corpo={"uris": uris[:50]},
                     params={"device_id": device_id} if device_id else None)


__all__ = ["SpotifyAuth", "Spotify", "SpotifyErro", "SEM_PREMIUM", "SEM_APARELHO", "LIMITE", "CHAVE_REFRESH"]
