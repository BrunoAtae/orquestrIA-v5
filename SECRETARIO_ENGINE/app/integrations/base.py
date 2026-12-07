"""Base das integrações: cofre de segredos, HTTP mínimo e erro com código.

- Cofre: Windows Credential Manager (keyring, serviço "secretario_v3"), separado do da v2.
  Segredo nunca vai para o Vault, para o log nem para mensagem de erro.
- HTTP: só biblioteca padrão. O transporte é trocável (os testes usam um falso; nunca tocam a rede).
"""
from __future__ import annotations

import json
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional, Protocol

from app.utils.logger import mascarar

log = logging.getLogger("secretario.integracoes")
SERVICO_COFRE = "secretario_v3"

Transporte = Callable[[str, str, dict, Optional[bytes], float], tuple[int, bytes]]


class IntegracaoErro(Exception):
    """codigo: nao_conectada | credenciais | sem_rede | tempo_esgotado | nao_encontrado | conflito |
    recusado | limite | servidor | resposta_invalida | dado_faltando"""

    def __init__(self, codigo: str, mensagem: str, status: Optional[int] = None):
        super().__init__(mensagem)
        self.codigo = codigo
        self.status = status


_ROTULO = {"agenda": "Google Agenda", "gmail": "Gmail"}


class IntegracaoAusente:
    """No lugar de uma integração que não foi montada (ex.: Google na nuvem, onde cada um conecta o seu).
    Montar não quebra; usar responde "não conectado" em vez de tentar o cofre do Windows."""

    def __init__(self, nome: str):
        self._nome = nome

    def __getattr__(self, atributo: str):
        if atributo.startswith("_"):
            raise AttributeError(atributo)

        def _nao_conectada(*_a, **_k):
            rotulo = _ROTULO.get(self._nome, self._nome)
            raise IntegracaoErro("nao_conectada", f"O Google ainda não foi conectado ({rotulo} indisponível).")
        return _nao_conectada


def integracao(integracoes: Optional[dict], nome: str):
    """A integração `nome` montada pelo motor, ou uma `IntegracaoAusente` que avisa "não conectado"."""
    achada = (integracoes or {}).get(nome)
    return achada if achada is not None else IntegracaoAusente(nome)


class Cofre(Protocol):
    def ler(self, chave: str) -> Optional[str]: ...
    def gravar(self, chave: str, valor: str) -> None: ...


class CofreKeyring:
    def __init__(self, servico: str = SERVICO_COFRE):
        self.servico = servico

    def ler(self, chave: str) -> Optional[str]:
        import keyring
        return keyring.get_password(self.servico, chave)

    def gravar(self, chave: str, valor: str) -> None:
        import keyring
        keyring.set_password(self.servico, chave, valor)


class CofreMemoria:
    def __init__(self, dados: Optional[dict] = None):
        self.dados = dict(dados or {})

    def ler(self, chave: str) -> Optional[str]:
        return self.dados.get(chave)

    def gravar(self, chave: str, valor: str) -> None:
        self.dados[chave] = valor


def transporte_urllib(metodo: str, url: str, headers: dict, corpo: Optional[bytes], timeout: float) -> tuple[int, bytes]:
    pedido = urllib.request.Request(url, data=corpo, method=metodo, headers=headers)
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""
    except (TimeoutError, socket.timeout):
        raise IntegracaoErro("tempo_esgotado", "O serviço não respondeu a tempo.") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise IntegracaoErro("tempo_esgotado", "O serviço não respondeu a tempo.") from None
        raise IntegracaoErro("sem_rede", f"Sem conexão ({type(e.reason).__name__}).") from None
    except OSError as e:
        raise IntegracaoErro("sem_rede", f"Falha de rede ({type(e).__name__}).") from None


_POR_STATUS = {400: "recusado", 401: "credenciais", 403: "recusado", 404: "nao_encontrado", 409: "conflito",
               410: "nao_encontrado", 412: "conflito", 429: "limite"}


class Http:
    def __init__(self, transporte: Optional[Transporte] = None, segredos: Callable[[], list] = lambda: []):
        self.transporte = transporte or transporte_urllib
        self._segredos = segredos

    def chamar(self, metodo: str, url: str, *, json_corpo: Any = None, form: Optional[dict] = None,
               headers: Optional[dict] = None, params: Optional[dict] = None, timeout: float = 20) -> Any:
        if params:
            url = f"{url}?{urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}, doseq=True)}"
        cab = dict(headers or {})
        corpo = None
        if json_corpo is not None:
            corpo = json.dumps(json_corpo, ensure_ascii=False).encode("utf-8")
            cab["Content-Type"] = "application/json; charset=utf-8"
        elif form is not None:
            corpo = urllib.parse.urlencode(form).encode("utf-8")
            cab["Content-Type"] = "application/x-www-form-urlencoded"
        status, bruto = self.transporte(metodo, url, cab, corpo, timeout)
        texto = bruto.decode("utf-8", errors="replace") if bruto else ""
        if status >= 400:
            codigo = _POR_STATUS.get(status, "servidor" if status >= 500 else "recusado")
            detalhe = mascarar(texto[:300], self._segredos())
            raise IntegracaoErro(codigo, f"HTTP {status}: {detalhe}", status=status)
        if not texto.strip():
            return {}
        try:
            return json.loads(texto)
        except ValueError:
            raise IntegracaoErro("resposta_invalida", "O serviço devolveu algo que não é JSON.") from None
