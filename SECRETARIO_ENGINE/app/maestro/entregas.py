"""Onde ficam os arquivos do Maestro (F6, Tarefa 7).

- Entregas: bucket PRIVADO `entregas`, caminho `<dono>/<request_id>/<nome>`.
- Entradas (o CSV que o usuário mandou): bucket privado `entradas`, caminho `<dono>/<nome>`.
O `link_temporario` só devolve arquivo cujo caminho começa com o próprio dono (nunca o de outro).
Implementações: Supabase Storage (nuvem), pasta privada (PC do dono) e memória (testes).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable, Optional, Protocol

from app.maestro.plano import nome_seguro

Transporte = Callable[[str, str, dict[str, str], Optional[bytes]], tuple[int, bytes]]


class EntregaErro(Exception):
    pass


class ArmazemEntregas(Protocol):
    def guardar(self, dono: str, request_id: str, nome: str, dados: bytes, tipo_mime: str) -> str: ...

    def link_temporario(self, dono: str, caminho: str, validade_s: int = 600) -> str: ...

    def ler_entrada(self, dono: str, nome: str) -> bytes: ...


def _caminho_entrega(dono: str, request_id: str, nome: str) -> str:
    rid = "".join(c for c in request_id if c.isalnum() or c in "-_")
    return f"{dono}/{rid}/{nome_seguro(nome)}"


def _conferir_dono(dono: str, caminho: str) -> None:
    if not caminho.startswith(f"{dono}/") or ".." in caminho.split("/"):
        raise EntregaErro("Esse arquivo não existe.")  # o de outro dono parece inexistente


class EntregasMemoria:
    def __init__(self):
        self.entregas: dict[str, bytes] = {}
        self.entradas: dict[str, bytes] = {}

    def guardar(self, dono, request_id, nome, dados, tipo_mime):
        caminho = _caminho_entrega(dono, request_id, nome)
        self.entregas[caminho] = dados
        return caminho

    def link_temporario(self, dono, caminho, validade_s=600):
        _conferir_dono(dono, caminho)
        if caminho not in self.entregas:
            raise EntregaErro("Esse arquivo não existe.")
        return f"memoria://{caminho}"

    def ler_entrada(self, dono, nome):
        chave = f"{dono}/{nome_seguro(nome)}"
        if chave not in self.entradas:
            raise EntregaErro(f"Não achei o arquivo {nome} que você mandou.")
        return self.entradas[chave]


class EntregasNaPasta:
    """Modo PC (o dono): `<pasta>/entregas/<dono>/<rid>/` e `<pasta>/entradas/<dono>/` (pasta privada, fora do Drive)."""

    def __init__(self, pasta: Path | str):
        self.pasta = Path(pasta)

    def guardar(self, dono, request_id, nome, dados, tipo_mime):
        caminho = _caminho_entrega(dono, request_id, nome)
        alvo = self.pasta / "entregas" / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(dados)
        return caminho

    def link_temporario(self, dono, caminho, validade_s=600):
        _conferir_dono(dono, caminho)
        alvo = self.pasta / "entregas" / caminho
        if not alvo.is_file():
            raise EntregaErro("Esse arquivo não existe.")
        return alvo.resolve().as_uri()

    def ler_entrada(self, dono, nome):
        alvo = self.pasta / "entradas" / dono / nome_seguro(nome)
        if not alvo.is_file():
            raise EntregaErro(f"Não achei o arquivo {nome}. Ponha em {alvo.parent} e peça de novo.")
        return alvo.read_bytes()


def _http(metodo: str, url: str, cabecalhos: dict[str, str], corpo: Optional[bytes]) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cabecalhos)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class EntregasSupabase:
    """Storage do Supabase pela chave de serviço (só no servidor). Erros sem segredo."""

    def __init__(self, url: str, chave_servico: str, transporte: Optional[Transporte] = None):
        if not url.startswith("https://") and not url.startswith("http://127.0.0.1"):
            raise ValueError("SUPABASE_URL precisa ser https")
        self.url = url.rstrip("/")
        self._chave = chave_servico
        self._http = transporte or _http

    def _cab(self, extra: Optional[dict[str, str]] = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._chave}", "apikey": self._chave, **(extra or {})}

    def _pedir(self, metodo: str, caminho: str, corpo: Optional[bytes], extra: Optional[dict] = None) -> bytes:
        try:
            status, bruto = self._http(metodo, f"{self.url}/storage/v1/{caminho}", self._cab(extra), corpo)
        except Exception:  # noqa: BLE001 - rede: nunca vaza cabeçalho
            raise EntregaErro("O armazenamento de arquivos não respondeu agora.") from None
        if status == 404 or status == 400 and b"not found" in bruto.lower():
            raise EntregaErro("Esse arquivo não existe.")
        if status >= 300:
            raise EntregaErro(f"O armazenamento recusou o arquivo (HTTP {status}).")
        return bruto

    def guardar(self, dono, request_id, nome, dados, tipo_mime):
        caminho = _caminho_entrega(dono, request_id, nome)
        self._pedir("POST", f"object/entregas/{urllib.parse.quote(caminho)}", dados,
                    {"Content-Type": tipo_mime, "x-upsert": "true"})
        return caminho

    def link_temporario(self, dono, caminho, validade_s=600):
        _conferir_dono(dono, caminho)
        bruto = self._pedir("POST", f"object/sign/entregas/{urllib.parse.quote(caminho)}",
                            json.dumps({"expiresIn": int(validade_s)}).encode(), {"Content-Type": "application/json"})
        try:
            assinado = json.loads(bruto)["signedURL"]
        except (ValueError, KeyError, TypeError):
            raise EntregaErro("O armazenamento mandou um link que eu não entendi.") from None
        return f"{self.url}/storage/v1{assinado}" if assinado.startswith("/") else assinado

    def ler_entrada(self, dono, nome):
        return self._pedir("GET", f"object/entradas/{urllib.parse.quote(f'{dono}/{nome_seguro(nome)}')}", None)


__all__ = ["ArmazemEntregas", "EntregasMemoria", "EntregasNaPasta", "EntregasSupabase", "EntregaErro"]
