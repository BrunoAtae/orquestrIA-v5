"""Caixa postal: de onde vem o .zip do dia.

* `CaixaPostal`      interface (etapa 1 da rotina zip_hotmail_hub: `buscar_anexo`).
* `PastaLocalCaixa`  implementacao de MOCK/uso real simples: uma pasta com os .zip.
* `OutlookGraphCaixa` ESQUELETO para Hotmail/Outlook.com via Microsoft Graph com login
   "device code" (o usuario autoriza uma vez num codigo curto). NAO testado ao vivo:
   so testado contra respostas simuladas. Veja docs/rotinas.md (secao "Ligar o Hotmail de verdade").
   Pede SO a permissao Mail.Read (leitura); nunca envia nem apaga nada.
Conteudo dos e-mails/anexos e DADO: nada aqui interpreta texto de e-mail.
"""
from __future__ import annotations

import base64
import shutil
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from .base import nome_seguro


class CaixaErro(Exception):
    """Erro com mensagem pronta para o usuario."""


class CaixaPostal(ABC):
    @abstractmethod
    def buscar_anexo(self, destino: Path) -> list[Path]:
        """Baixa os anexos .zip novos para `destino` e devolve os caminhos (mais novo por ultimo)."""


class PastaLocalCaixa(CaixaPostal):
    def __init__(self, pasta: Path, padrao: str = "*.zip"):
        self.pasta, self.padrao = Path(pasta), padrao

    def buscar_anexo(self, destino: Path) -> list[Path]:
        if not self.pasta.is_dir():
            raise CaixaErro(f"A pasta de entrada dos zips nao existe: {self.pasta}")
        destino = Path(destino)
        destino.mkdir(parents=True, exist_ok=True)
        achados = sorted((f for f in self.pasta.glob(self.padrao) if f.is_file()), key=lambda f: f.stat().st_mtime)
        copias = []
        for f in achados:
            c = destino / nome_seguro(f.name)
            shutil.copyfile(f, c)
            copias.append(c)
        return copias


class OutlookGraphCaixa(CaixaPostal):
    GRAPH = "https://graph.microsoft.com/v1.0"
    ESCOPOS = ["Mail.Read"]

    def __init__(self, client_id: str, cache_token: Path, remetente: str = "", dias: int = 3,
                 tenant: str = "consumers", http=None, token_fn: Optional[Callable[[], str]] = None):
        self.client_id, self.tenant, self.cache_token = client_id, tenant, Path(cache_token)
        self.remetente, self.dias = remetente, dias
        self._http = http
        self._token_fn = token_fn  # injecao para testes

    # ---- autenticacao -------------------------------------------------------
    def _app(self):
        import msal

        cache = msal.SerializableTokenCache()
        if self.cache_token.exists():
            cache.deserialize(self.cache_token.read_text(encoding="utf-8"))
        app = msal.PublicClientApplication(
            self.client_id, authority=f"https://login.microsoftonline.com/{self.tenant}", token_cache=cache)
        return app, cache

    def _salvar_cache(self, cache) -> None:
        if cache.has_state_changed:
            self.cache_token.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_token.with_name(self.cache_token.name + ".tmp")
            tmp.write_text(cache.serialize(), encoding="utf-8")
            tmp.replace(self.cache_token)

    def autorizar_uma_vez(self, avisar: Callable[[str], None] = print) -> None:
        """Passo unico (interativo): mostra um codigo; o usuario abre microsoft.com/devicelogin e digita."""
        app, cache = self._app()
        fluxo = app.initiate_device_flow(scopes=self.ESCOPOS)
        if "user_code" not in fluxo:
            raise CaixaErro("A Microsoft nao deu o codigo de autorizacao (confira o client_id).")
        avisar(fluxo["message"])
        res = app.acquire_token_by_device_flow(fluxo)  # espera o usuario
        if "access_token" not in res:
            raise CaixaErro("A autorizacao nao foi concluida: " + str(res.get("error_description", ""))[:150])
        self._salvar_cache(cache)

    def _token(self) -> str:
        if self._token_fn:
            return self._token_fn()
        app, cache = self._app()
        contas = app.get_accounts()
        res = app.acquire_token_silent(self.ESCOPOS, account=contas[0]) if contas else None
        if not res or "access_token" not in res:
            raise CaixaErro("Preciso que voce autorize o acesso ao Hotmail uma vez (veja docs/rotinas.md).")
        self._salvar_cache(cache)
        return res["access_token"]

    # ---- leitura ---------------------------------------------------------------
    def _get(self, url: str, params: Optional[dict] = None):
        import httpx

        cli = self._http or httpx.Client(timeout=30)
        r = cli.get(url, params=params, headers={"Authorization": f"Bearer {self._token()}"})
        if r.status_code == 401:
            raise CaixaErro("O Hotmail recusou o acesso (autorizacao vencida). Autorize de novo.")
        if r.status_code >= 400:
            raise CaixaErro(f"O Hotmail respondeu erro {r.status_code}.")
        return r

    def buscar_anexo(self, destino: Path) -> list[Path]:
        destino = Path(destino)
        destino.mkdir(parents=True, exist_ok=True)
        desde = (datetime.now(timezone.utc) - timedelta(days=self.dias)).strftime("%Y-%m-%dT%H:%M:%SZ")
        filtro = f"hasAttachments eq true and receivedDateTime ge {desde}"
        if self.remetente:
            addr = self.remetente.replace("'", "''")
            filtro += f" and from/emailAddress/address eq '{addr}'"
        msgs = self._get(f"{self.GRAPH}/me/messages",
                         {"$filter": filtro, "$top": "25", "$select": "id,subject,receivedDateTime"}).json().get("value", [])
        baixados: list[Path] = []
        for m in sorted(msgs, key=lambda x: x.get("receivedDateTime", "")):
            anexos = self._get(f"{self.GRAPH}/me/messages/{m['id']}/attachments").json().get("value", [])
            for a in anexos:
                nome = str(a.get("name", ""))
                if not nome.lower().endswith(".zip") or "fileAttachment" not in str(a.get("@odata.type", "")):
                    continue
                dados = base64.b64decode(a["contentBytes"]) if a.get("contentBytes") else \
                    self._get(f"{self.GRAPH}/me/messages/{m['id']}/attachments/{a['id']}/$value").content
                alvo = destino / nome_seguro(nome)
                alvo.write_bytes(dados)
                baixados.append(alvo)
        return baixados
