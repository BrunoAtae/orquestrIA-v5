"""F7: conectar Google e Spotify pelo navegador (OAuth "aplicativo da web"), uma conta por usuário.

Caminho: o app pede `url_conectar` → abre a URL no navegador → a pessoa diz "permitir" → o provedor devolve o
navegador para `/v1/integracoes/{provedor}/retorno?code&state` → `retorno` confere o state, troca o code pelo
refresh token e grava CIFRADO no cofre do dono do state.

Segurança do "state" (ataque: alguém liga a conta Google DELE ao usuário A):
- assinado com HMAC-SHA256 (chave derivada de ORQUESTRIA_CHAVE_COFRE), com dono, provedor, validade e nonce;
- o nonce fica em oauth_states (com o verificador do PKCE) e é marcado usado de forma condicional: uso único;
- vale 10 minutos; provedor diferente é recusado.
Tokens nunca vão para a URL, para o log, para a Central nem para mensagem de erro.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Mapping, Optional

from app.integrations.base import Http, IntegracaoErro
from app.integrations.cofre_nuvem import ENV_CHAVE, CofreSupabase, fernet_da_chave

log = logging.getLogger("secretario.oauth_web")

VALIDADE = timedelta(minutes=10)
ENV_URL = "ORQUESTRIA_URL_PUBLICA"


def url_publica(colado: str) -> str:
    """O endereço do servidor como o Google exige: sempre https, sem "/" nem "/vivo" ou "/v1" sobrando no fim."""
    limpo = (colado or "").strip().rstrip("/")
    for sufixo in ("/vivo", "/v1"):
        if limpo.endswith(sufixo):
            limpo = limpo[: -len(sufixo)].rstrip("/")
    limpo = limpo.removeprefix("https://").removeprefix("http://")
    return "https://" + limpo


@dataclass(frozen=True)
class ProvedorOAuth:
    nome: str
    url_autorizar: str
    url_token: str
    url_revogar: Optional[str]
    escopos: tuple[str, ...]
    env_id: str
    env_segredo: str
    extras: tuple[tuple[str, str], ...] = ()
    chave_refresh: str = ""
    nome_bonito: str = ""


PROVEDORES: dict[str, ProvedorOAuth] = {
    "google": ProvedorOAuth(
        "google", "https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token",
        "https://oauth2.googleapis.com/revoke",
        ("https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/gmail.readonly"),
        "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
        (("access_type", "offline"), ("prompt", "consent"), ("include_granted_scopes", "true")),
        "google_refresh", "Google"),
    # Spotify não tem revogação por API: desconectar = apagar aqui + a pessoa remove o app na conta Spotify.
    "spotify": ProvedorOAuth(
        "spotify", "https://accounts.spotify.com/authorize", "https://accounts.spotify.com/api/token", None,
        ("user-read-playback-state", "user-modify-playback-state", "playlist-read-private",
         "user-top-read", "user-read-recently-played"),   # os dois últimos: "bota meu rock aí"
        "SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", (), "spotify_refresh", "Spotify"),
}

URL_PERFIL = {"google": "https://gmail.googleapis.com/gmail/v1/users/me/profile",
              "spotify": "https://api.spotify.com/v1/me"}


class OAuthErro(Exception):
    """Frase para a pessoa ler (nunca detalhe técnico)."""


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _de_b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def adaptar_transporte(transporte):
    """O Supabase usa (metodo, url, cab, corpo); o Http das integrações passa também o timeout."""
    if transporte is None:
        return None
    return lambda metodo, url, cab, corpo, _timeout=None: transporte(metodo, url, cab, corpo)


class ConectorOAuth:
    def __init__(self, cliente_pg, env: Mapping[str, str], transporte=None,
                 relogio: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.cliente, self.env, self.relogio = cliente_pg, env, relogio
        self.http = Http(adaptar_transporte(transporte), segredos=self._segredos)
        chave = env.get(ENV_CHAVE, "")
        self._chave = chave
        self._assinar = hmac.new(chave.encode(), b"orquestria-oauth-state", hashlib.sha256).digest() if chave else b""

    # ------------------------------------------------------------ configuração
    def _segredos(self) -> list:
        return [self.env.get(p.env_segredo) for p in PROVEDORES.values() if self.env.get(p.env_segredo)]

    def provedor(self, nome: str) -> ProvedorOAuth:
        p = PROVEDORES.get(nome)
        if p is None:
            raise OAuthErro("Esse serviço não existe.")
        return p

    def ligado(self, nome: str) -> bool:
        p = PROVEDORES.get(nome)
        return bool(p and self._chave and self.env.get(ENV_URL) and self.env.get(p.env_id)
                    and self.env.get(p.env_segredo))

    def cliente_oauth(self, nome: str) -> dict:
        p = self.provedor(nome)
        return {"client_id": self.env[p.env_id], "client_secret": self.env[p.env_segredo]}

    def redirect_uri(self, nome: str) -> str:
        return f"{url_publica(self.env[ENV_URL])}/v1/integracoes/{nome}/retorno"

    def cofre(self, dono: str, espaco: str, nome: str) -> CofreSupabase:
        return CofreSupabase(self.cliente, dono, espaco, nome, self._chave)

    # ------------------------------------------------------------ state
    def _assinatura(self, carga: str) -> str:
        return _b64(hmac.new(self._assinar, carga.encode(), hashlib.sha256).digest())

    def criar_state(self, dono: str, nome: str, verificador: str) -> str:
        nonce = secrets.token_urlsafe(24)
        expira = self.relogio() + VALIDADE
        self.cliente.inserir("oauth_states", {"nonce": nonce, "dono": dono, "provedor": nome,
                                              "verificador": verificador, "expira_em": expira.isoformat()})
        carga = _b64(json.dumps({"d": dono, "p": nome, "v": int(expira.timestamp()), "n": nonce},
                                separators=(",", ":")).encode())
        return f"{carga}.{self._assinatura(carga)}"

    def conferir_state(self, state: str, nome: str) -> tuple[str, str]:
        """Devolve (dono, verificador do PKCE). Marca o state como usado."""
        try:
            carga, assinatura = str(state).split(".", 1)
            if not hmac.compare_digest(assinatura, self._assinatura(carga)):
                raise ValueError("assinatura")
            d = json.loads(_de_b64(carga))
            dono, prov, validade, nonce = str(d["d"]), str(d["p"]), int(d["v"]), str(d["n"])
        except (ValueError, KeyError, TypeError):
            raise OAuthErro("O link de conexão não é válido. Volte ao app e toque em Conectar de novo.") from None
        if prov != nome:
            raise OAuthErro("O link de conexão não é deste serviço. Volte ao app e toque em Conectar de novo.")
        if self.relogio().timestamp() > validade:
            raise OAuthErro("O link de conexão venceu (vale 10 minutos). Volte ao app e toque em Conectar de novo.")
        marcados = self.cliente.atualizar("oauth_states", {"nonce": nonce, "dono": dono, "provedor": nome,
                                                           "usado": False}, {"usado": True})
        if not marcados:
            raise OAuthErro("Esse link de conexão já foi usado. Volte ao app e toque em Conectar de novo.")
        return dono, str(marcados[0]["verificador"])

    # ------------------------------------------------------------ fluxo
    def url_conectar(self, dono: str, espaco: str, nome: str) -> str:
        p = self.provedor(nome)
        if not self.ligado(nome):
            raise OAuthErro(f"O {p.nome_bonito} ainda não foi configurado no servidor. "
                            "Avise o administrador (passo a passo em docs/CONECTAR_GOOGLE_E_SPOTIFY.md).")
        verificador = secrets.token_urlsafe(64)
        desafio = _b64(hashlib.sha256(verificador.encode()).digest())
        params = {"client_id": self.env[p.env_id], "redirect_uri": self.redirect_uri(nome), "response_type": "code",
                  "scope": " ".join(p.escopos), "state": self.criar_state(dono, nome, verificador),
                  "code_challenge": desafio, "code_challenge_method": "S256", **dict(p.extras)}
        return p.url_autorizar + "?" + urllib.parse.urlencode(params)

    def _trocar(self, p: ProvedorOAuth, form: dict) -> dict:
        cab = {}
        if p.nome == "spotify":   # Spotify: cliente pela autenticação Basic
            par = f"{self.env[p.env_id]}:{self.env[p.env_segredo]}".encode()
            cab["Authorization"] = "Basic " + base64.b64encode(par).decode()
        else:
            form = {**form, "client_id": self.env[p.env_id], "client_secret": self.env[p.env_segredo]}
        return self.http.chamar("POST", p.url_token, form=form, headers=cab)

    def retorno(self, nome: str, code: str, state: str) -> str:
        """Devolve o dono que conectou. Erros viram OAuthErro com frase curta."""
        p = self.provedor(nome)
        if not self.ligado(nome):
            raise OAuthErro(f"O {p.nome_bonito} não está configurado no servidor.")
        dono, verificador = self.conferir_state(state, nome)
        if not code:
            raise OAuthErro("A conexão foi cancelada. Pode tentar de novo pelo app.")
        try:
            r = self._trocar(p, {"grant_type": "authorization_code", "code": code, "code_verifier": verificador,
                                 "redirect_uri": self.redirect_uri(nome)})
        except IntegracaoErro as e:
            log.warning("troca do código OAuth falhou (%s, %s)", nome, e.codigo)
            raise OAuthErro("Não deu certo falar com o serviço. Tente de novo pelo app em alguns minutos.") from None
        refresh = r.get("refresh_token")
        if not refresh:
            raise OAuthErro("O serviço não liberou o acesso contínuo. Tente conectar de novo pelo app.")
        espaco = self._espaco(dono)
        self.cofre(dono, espaco, nome).gravar(p.chave_refresh, str(refresh))
        concedidos = str(r.get("scope") or " ".join(p.escopos)).split()
        self.cliente.inserir("conexoes", {
            "dono": dono, "espaco": espaco, "provedor": nome, "conta_exibicao": self._conta(nome, r.get("access_token")),
            "escopos": concedidos, "conectado_em": self.relogio().isoformat(), "situacao": "ok",
        }, on_conflict="dono,provedor", mesclar=True)
        return dono

    def _conta(self, nome: str, acesso: Optional[str]) -> Optional[str]:
        """Só para mostrar no app ("conectado como …"). Falhar aqui não impede a conexão."""
        if not acesso:
            return None
        try:
            r = self.http.chamar("GET", URL_PERFIL[nome], headers={"Authorization": f"Bearer {acesso}"})
        except IntegracaoErro:
            return None
        v = r.get("emailAddress") if nome == "google" else (r.get("display_name") or r.get("id"))
        return str(v)[:200] if v else None

    def _espaco(self, dono: str) -> str:
        membros = self.cliente.selecionar("membros", {"usuario": dono, "papel": "dono"})
        ids = [m["espaco"] for m in membros]
        pessoais = self.cliente.selecionar("espacos", {"id": ("in", ids), "tipo": "pessoal"}, limite=1) if ids else []
        if not pessoais:
            raise OAuthErro("Sua conta ainda não está pronta no servidor. Avise o administrador.")
        return str(pessoais[0]["id"])

    def desconectar(self, dono: str, espaco: str, nome: str) -> int:
        """Revoga no Google (o Spotify não tem como), apaga os segredos e a conexão. Devolve quantos segredos saíram."""
        p = self.provedor(nome)
        cofre = self.cofre(dono, espaco, nome)
        if p.url_revogar:
            refresh = cofre.ler(p.chave_refresh)
            if refresh:
                try:
                    self.http.chamar("POST", p.url_revogar, form={"token": refresh})
                except IntegracaoErro as e:   # já revogado ou fora do ar: apaga daqui mesmo assim
                    log.warning("revogação no %s falhou (%s); apagando daqui assim mesmo", nome, e.codigo)
        n = cofre.apagar_tudo()
        self.cliente.apagar("conexoes", {"dono": dono, "provedor": nome})
        return n

    def marcar_reconectar(self, dono: str, nome: str) -> None:
        self.cliente.atualizar("conexoes", {"dono": dono, "provedor": nome}, {"situacao": "reconectar"})


__all__ = ["ConectorOAuth", "OAuthErro", "PROVEDORES", "ProvedorOAuth", "adaptar_transporte", "VALIDADE",
           "fernet_da_chave"]
