"""Internet de mentira para a F7: Supabase (PostgrestFalso) + Google + Spotify num transporte só.

Cada pessoa tem a própria conta no Google/Spotify de mentira, achada pelo token de acesso. Nenhum teste toca a rede.
Aceita as duas formas de transporte do código: (metodo, url, cab, corpo) e (…, timeout).
"""
from __future__ import annotations

import base64
import json
import urllib.parse
from typing import Optional


class WebFalsa:
    def __init__(self, falso):
        self.falso = falso
        self.chamadas: list[tuple[str, str, dict, Optional[bytes]]] = []
        self.codigos: dict[str, str] = {}        # code do OAuth -> pessoa
        self.refresh: dict[str, str] = {}        # refresh token -> pessoa
        self.acesso: dict[str, str] = {}         # access token -> pessoa
        self.revogados: set[str] = set()
        self.agenda: dict[str, list[dict]] = {}  # pessoa -> eventos
        self.emails: dict[str, list[dict]] = {}  # pessoa -> e-mails
        self.playlists: dict[str, list[dict]] = {}
        self.aparelhos: dict[str, list[dict]] = {}
        self.tocando: dict[str, dict] = {}
        self.premium: dict[str, bool] = {}
        self.top_artistas: dict[str, list[dict]] = {}   # pessoa -> artistas com "genres" ("bota meu rock aí")
        self.top_musicas: dict[str, list[dict]] = {}
        self.recentes: dict[str, list[dict]] = {}       # músicas tocadas por último
        self.busca: dict[str, list[dict]] = {}          # termo -> playlists da busca do Spotify
        self.buscas: list[dict] = []                    # cada busca feita (q, type, ...)
        self.episodios: dict[str, list[dict]] = {}      # id do podcast -> episódios, o mais novo primeiro
        self.sem_escopo_top: set[str] = set()           # pessoas conectadas antes dos escopos novos
        self.spotify_novo_refresh = False
        self.limite_429: int = 0
        self._n = 0

    # ------------------------------------------------------------ ajuda dos testes
    def pessoa_autoriza(self, pessoa: str) -> str:
        """O que acontece no navegador: a pessoa diz "permitir" e o provedor manda um code."""
        self._n += 1
        code = f"code-{pessoa}-{self._n}"
        self.codigos[code] = pessoa
        return code

    def __call__(self, metodo, url, cab, corpo, timeout=None):
        self.chamadas.append((metodo, url, dict(cab or {}), corpo))
        u = urllib.parse.urlparse(url)
        host, caminho = u.netloc, u.path
        if host.endswith("supabase.co"):
            return self.falso(metodo, url, cab, corpo)
        form = dict(urllib.parse.parse_qsl(corpo.decode())) if corpo and b"=" in corpo and not corpo.startswith(b"{") \
            else {}
        if (host, caminho) in (("oauth2.googleapis.com", "/token"), ("accounts.spotify.com", "/api/token")):
            return self._token(host, form, cab)
        if (host, caminho) == ("oauth2.googleapis.com", "/revoke"):
            self.revogados.add(form.get("token", ""))
            return 200, b"{}"
        pessoa = self.acesso.get(str((cab or {}).get("Authorization", "")).removeprefix("Bearer "))
        if pessoa is None:
            return 401, b'{"error": "invalid_token"}'
        if host == "gmail.googleapis.com":
            return self._gmail(pessoa, caminho, u.query)
        if host == "www.googleapis.com" and caminho.startswith("/calendar/v3/calendars/primary/events"):
            return self._agenda(pessoa, metodo, caminho, corpo)
        if host == "api.spotify.com":
            return self._spotify(pessoa, metodo, caminho, u.query, corpo)
        return 404, b"{}"

    # ------------------------------------------------------------ OAuth
    def _token(self, host, form, cab):
        prov = "google" if "google" in host else "spotify"
        if prov == "spotify":
            basic = str(cab.get("Authorization", ""))
            if not basic.startswith("Basic ") or b":" not in base64.b64decode(basic[6:]):
                return 400, b'{"error": "invalid_client"}'
        if form.get("grant_type") == "authorization_code":
            pessoa = self.codigos.pop(form.get("code", ""), None)
            if pessoa is None or not form.get("code_verifier") or not form.get("redirect_uri"):
                return 400, b'{"error": "invalid_grant"}'
            self._n += 1
            rt, at = f"refresh-{prov}-{pessoa}-{self._n}", f"acesso-{prov}-{pessoa}-{self._n}"
            self.refresh[rt], self.acesso[at] = pessoa, pessoa
            return 200, json.dumps({"access_token": at, "refresh_token": rt, "expires_in": 3600,
                                    "scope": form.get("scope", "")}).encode()
        if form.get("grant_type") == "refresh_token":
            rt = form.get("refresh_token", "")
            pessoa = self.refresh.get(rt)
            if pessoa is None or rt in self.revogados:
                return 400, b'{"error": "invalid_grant"}'
            self._n += 1
            at = f"acesso-{prov}-{pessoa}-{self._n}"
            self.acesso[at] = pessoa
            r = {"access_token": at, "expires_in": 3600}
            if prov == "spotify" and self.spotify_novo_refresh:
                novo = f"refresh-{prov}-{pessoa}-{self._n}"
                self.refresh[novo] = pessoa
                r["refresh_token"] = novo
            return 200, json.dumps(r).encode()
        return 400, b'{"error": "unsupported_grant_type"}'

    # ------------------------------------------------------------ Google
    def _gmail(self, pessoa, caminho, query):
        if caminho.endswith("/profile"):
            return 200, json.dumps({"emailAddress": f"{pessoa[:4]}@gmail.com"}).encode()
        if caminho.endswith("/messages"):
            return 200, json.dumps({"messages": [{"id": m["id"]} for m in self.emails.get(pessoa, [])]}).encode()
        msg_id = caminho.rsplit("/", 1)[-1]
        m = next((x for x in self.emails.get(pessoa, []) if x["id"] == msg_id), None)
        if m is None:
            return 404, b"{}"
        return 200, json.dumps({"id": m["id"], "snippet": m["trecho"], "labelIds": ["UNREAD"], "payload": {
            "headers": [{"name": "From", "value": m["de"]}, {"name": "Subject", "value": m["assunto"]},
                        {"name": "Date", "value": m.get("data", "Fri, 04 Dec 2026 09:00:00 -0300")}]}}).encode()

    def _agenda(self, pessoa, metodo, caminho, corpo):
        eventos = self.agenda.setdefault(pessoa, [])
        if metodo == "POST":
            ev = json.loads(corpo)
            if any(e["id"] == ev["id"] for e in eventos):
                return 409, b'{"error": {"code": 409}}'
            eventos.append(ev)
            return 200, json.dumps(ev).encode()
        if caminho.rstrip("/").endswith("/events"):
            return 200, json.dumps({"items": eventos}).encode()
        id_ = urllib.parse.unquote(caminho.rsplit("/", 1)[-1])
        ev = next((e for e in eventos if e["id"] == id_), None)
        return (200, json.dumps(ev).encode()) if ev else (404, b"{}")

    # ------------------------------------------------------------ Spotify
    def _spotify(self, pessoa, metodo, caminho, query, corpo):
        if self.limite_429:
            self.limite_429 -= 1
            return 429, b'{"error": {"status": 429}}'
        if caminho == "/v1/me":
            return 200, json.dumps({"display_name": f"Spotify de {pessoa[:4]}"}).encode()
        if caminho == "/v1/me/player/devices":
            return 200, json.dumps({"devices": self.aparelhos.get(pessoa, [])}).encode()
        if caminho == "/v1/me/playlists":
            q = dict(urllib.parse.parse_qsl(query))
            ini, lim = int(q.get("offset", 0)), int(q.get("limit", 50))
            todas = self.playlists.get(pessoa, [])
            prox = "x" if ini + lim < len(todas) else None
            return 200, json.dumps({"items": todas[ini:ini + lim], "next": prox}).encode()
        if caminho.startswith("/v1/me/top/") or caminho == "/v1/me/player/recently-played":
            if pessoa in self.sem_escopo_top:
                return 403, b'{"error": {"status": 403, "message": "Insufficient client scope"}}'
            if caminho == "/v1/me/player/recently-played":
                itens = [{"track": m} for m in self.recentes.get(pessoa, [])]
            elif caminho.endswith("/artists"):
                itens = self.top_artistas.get(pessoa, [])
            else:
                itens = self.top_musicas.get(pessoa, [])
            return 200, json.dumps({"items": itens}).encode()
        if caminho == "/v1/search":
            q = dict(urllib.parse.parse_qsl(query))
            achado = self.busca.get(q.get("q", ""), [])   # lista = playlists; dict = {"track": [...], "artist": ...}
            if isinstance(achado, list):
                achado = {"playlist": achado}
            self.buscas.append(q)
            return 200, json.dumps({t + "s": {"items": [None, *achado.get(t, [])]}
                                    for t in q.get("type", "playlist").split(",")}).encode()
        if caminho.startswith("/v1/shows/") and caminho.endswith("/episodes"):
            eps = self.episodios.get(caminho.split("/")[3], [])
            return 200, json.dumps({"items": eps}).encode()
        if caminho in ("/v1/me/player/play", "/v1/me/player/pause"):
            if not self.premium.get(pessoa, True):
                return 403, b'{"error": {"status": 403, "message": "Player command failed: Premium required", ' \
                            b'"reason": "PREMIUM_REQUIRED"}}'
            if not self.aparelhos.get(pessoa):
                return 404, b'{"error": {"status": 404, "message": "Player command failed: No active device found", ' \
                            b'"reason": "NO_ACTIVE_DEVICE"}}'
            if caminho.endswith("/play"):
                self.tocando[pessoa] = {**json.loads(corpo or b"{}"), "query": query}
            else:
                self.tocando.pop(pessoa, None)
            return 204, b""
        return 404, b"{}"
