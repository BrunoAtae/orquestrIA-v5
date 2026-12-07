"""F3: conferir o login do Supabase em toda rota de dados da API da nuvem.

Como: `GET {url}/auth/v1/user` com `apikey: <chave pública>` e `Authorization: Bearer <passe do usuário>`. É o
jeito mais simples e certo para o nosso tamanho: não depende de saber se o projeto assina os passes com chave
simétrica ou com JWKS, e um passe revogado deixa de valer na hora (em no máximo `cache_s`).

- O resultado fica guardado por `cache_s` (60 s), com o HASH do passe como chave: o passe nunca fica em claro.
- 401/403 do Supabase → `LoginErro("login_vencido")`. Rede, 5xx ou resposta estranha → `LoginErro("login_indisponivel")`:
  na dúvida, NUNCA deixa passar.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import urllib.error
from typing import Callable, Optional

from app.nuvem.supabase import Transporte, _http

FRASES = {
    "sem_login": "Entre na sua conta para continuar.",
    "login_vencido": "Seu login venceu. Entre de novo.",
    "login_indisponivel": "Não consegui conferir o seu login agora. Tente de novo em instantes.",
}


class LoginErro(Exception):
    def __init__(self, codigo: str):
        super().__init__(FRASES.get(codigo, codigo))
        self.codigo = codigo


class ConferidorLogin:
    def __init__(self, url: str, chave_publica: str, transporte: Optional[Transporte] = None,
                 relogio: Callable[[], float] = time.monotonic, cache_s: int = 60):
        self.url = (url or "").strip().rstrip("/")
        self._chave = (chave_publica or "").strip()
        self._http = transporte or _http
        self._relogio = relogio
        self.cache_s = cache_s
        self._cache: dict[str, tuple[str, float]] = {}   # hash do passe -> (uid, vale até)
        self._trava = threading.Lock()

    def __repr__(self) -> str:
        return f"ConferidorLogin({self.url!r})"

    @staticmethod
    def _hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def usuario(self, token: str) -> str:
        token = (token or "").strip()
        if not token:
            raise LoginErro("sem_login")
        chave = self._hash(token)
        agora = self._relogio()
        with self._trava:
            achado = self._cache.get(chave)
            if achado and achado[1] > agora:
                return achado[0]
        uid = self._perguntar(token)
        with self._trava:
            if len(self._cache) > 5000:  # não cresce sem limite
                self._cache = {k: v for k, v in self._cache.items() if v[1] > agora}
            self._cache[chave] = (uid, agora + self.cache_s)
        return uid

    def _perguntar(self, token: str) -> str:
        cab = {"apikey": self._chave, "Authorization": f"Bearer {token}", "Accept": "application/json"}
        try:
            status, corpo = self._http("GET", f"{self.url}/auth/v1/user", cab, None)
        except (urllib.error.URLError, TimeoutError, OSError):
            raise LoginErro("login_indisponivel") from None
        if status in (401, 403):
            raise LoginErro("login_vencido")
        if status != 200:
            raise LoginErro("login_indisponivel")
        try:
            uid = str(json.loads(corpo.decode("utf-8"))["id"]).strip().lower()
        except Exception:  # noqa: BLE001 - resposta estranha nunca deixa passar
            raise LoginErro("login_indisponivel") from None
        if len(uid) != 36:
            raise LoginErro("login_indisponivel")
        return uid


def token_do_cabecalho(autorizacao: Optional[str]) -> str:
    """'Bearer xyz' -> 'xyz'. Sem cabeçalho ou outro esquema -> LoginErro('sem_login')."""
    tipo, _, valor = (autorizacao or "").strip().partition(" ")
    if tipo.lower() != "bearer" or not valor.strip():
        raise LoginErro("sem_login")
    return valor.strip()
