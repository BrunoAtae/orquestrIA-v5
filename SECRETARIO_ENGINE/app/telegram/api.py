"""Cliente mínimo da Bot API do Telegram (só biblioteca padrão: sem dependência nova).

Regras de repetição (lição da v2, canal_telegram.py):
- Repete só o que com certeza NÃO foi entregue: falha de conexão, 5xx e pedido de espera (429).
- Nunca repete tempo esgotado ao ENVIAR: o Telegram pode ter entregue mesmo assim (duplicaria).
- Erro de pedido (400, 403) não se repete: não adianta.
O token nunca aparece em mensagem de erro (a URL não é incluída e o texto passa pela máscara).
"""
from __future__ import annotations

import json
import logging
import socket
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional, Protocol, Sequence

from app.utils.logger import mascarar
from app.utils.rede import preferir_ipv4

log = logging.getLogger("secretario.telegram")

Botoes = Sequence[tuple[str, str]]  # (rótulo, callback_data)
LIMITE_CALLBACK_BYTES = 64
LIMITE_MENSAGEM = 4000  # o Telegram aceita 4096; folga
TENTATIVAS = 3


class TelegramErro(Exception):
    def __init__(self, mensagem: str, *, repetir: bool = False, talvez_entregue: bool = False,
                 retry_after: Optional[float] = None, codigo: Optional[int] = None):
        super().__init__(mensagem)
        self.repetir = repetir
        self.talvez_entregue = talvez_entregue
        self.retry_after = retry_after
        self.codigo = codigo


class API(Protocol):
    """O que o resto do motor usa. O falso dos testes implementa o mesmo."""
    def get_updates(self, offset: Optional[int], timeout: int) -> list[dict]: ...
    def send_message(self, chat_id: str, texto: str, botoes: Optional[Botoes] = None,
                     silencioso: bool = True) -> int: ...
    def edit_message(self, chat_id: str, message_id: int, texto: str, botoes: Optional[Botoes] = None) -> None: ...
    def answer_callback(self, callback_id: str, texto: str = "") -> None: ...
    def baixar_arquivo(self, file_id: str, destino: Path, limite_bytes: int = ...) -> Path: ...
    def mostrar_menu(self, chat_id: str, texto: str, linhas: list[list[str]]) -> int: ...
    def digitando(self, chat_id: str) -> None: ...
    def send_voice(self, chat_id: str, arquivo: Path) -> int: ...


def validar_botoes(botoes: Optional[Botoes]) -> list[tuple[str, str]]:
    saida = []
    for rotulo, cb in botoes or []:
        if len(str(cb).encode("utf-8")) > LIMITE_CALLBACK_BYTES:
            raise ValueError(f"callback_data maior que {LIMITE_CALLBACK_BYTES} bytes: {cb!r}")
        saida.append((str(rotulo), str(cb)))
    return saida


def teclado(botoes: Optional[Botoes]) -> dict:
    """Até 3 botões numa linha; mais que isso, linhas de 2 (como na v2). Vazio remove os botões."""
    itens = validar_botoes(botoes)
    tam = 3 if len(itens) <= 3 else 2
    linhas = [[{"text": r, "callback_data": cb} for r, cb in itens[i:i + tam]] for i in range(0, len(itens), tam)]
    return {"inline_keyboard": linhas}


def quebrar_texto(texto: str, limite: int = LIMITE_MENSAGEM) -> list[str]:
    """Divide em pedaços que cabem numa mensagem, preferindo quebrar em linhas (da v2)."""
    texto = texto or ""
    if len(texto) <= limite:
        return [texto]
    partes, atual = [], ""
    for linha in texto.split("\n"):
        while len(linha) > limite:
            if atual:
                partes.append(atual)
                atual = ""
            partes.append(linha[:limite])
            linha = linha[limite:]
        if len(atual) + len(linha) + 1 > limite:
            partes.append(atual)
            atual = linha
        else:
            atual = f"{atual}\n{linha}" if atual else linha
    if atual:
        partes.append(atual)
    return partes


class TelegramAPI:
    BASE = "https://api.telegram.org"

    def __init__(self, token: str, pausa: Callable[[float], None] = time.sleep):
        if not token or ":" not in token:
            raise ValueError("TELEGRAM_TOKEN ausente ou em formato estranho.")
        self._token = token
        self._pausa = pausa
        preferir_ipv4()  # o IPv6 deste PC trava 21 s por chamada (medido em 28/11/2026)

    def _seguro(self, texto: str) -> str:
        return mascarar(texto, [self._token])

    def _chamar(self, metodo: str, dados: dict, timeout: float) -> Any:
        url = f"{self.BASE}/bot{self._token}/{metodo}"
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        pedido = urllib.request.Request(url, data=corpo, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(pedido, timeout=timeout) as r:
                resp = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                resp = json.loads(e.read().decode("utf-8"))
            except (ValueError, OSError):
                raise TelegramErro(f"{metodo}: HTTP {e.code}", repetir=e.code >= 500, codigo=e.code) from None
        except (TimeoutError, socket.timeout) as e:
            raise TelegramErro(f"{metodo}: tempo esgotado", talvez_entregue=True) from None
        except urllib.error.URLError as e:
            motivo = e.reason
            if isinstance(motivo, (TimeoutError, socket.timeout)):
                raise TelegramErro(f"{metodo}: tempo esgotado", talvez_entregue=True) from None
            raise TelegramErro(self._seguro(f"{metodo}: sem conexão ({type(motivo).__name__})"),
                               repetir=True) from None
        except (ConnectionError, OSError) as e:
            raise TelegramErro(self._seguro(f"{metodo}: falha de rede ({type(e).__name__})"), repetir=True) from None
        if not resp.get("ok"):
            codigo = resp.get("error_code")
            espera = (resp.get("parameters") or {}).get("retry_after")
            desc = self._seguro(str(resp.get("description", "erro desconhecido")))[:300]
            raise TelegramErro(f"{metodo}: {desc}", codigo=codigo,
                               repetir=bool(espera) or (isinstance(codigo, int) and codigo >= 500),
                               retry_after=float(espera) if espera else None)
        return resp.get("result")

    def _com_repeticao(self, metodo: str, dados: dict, timeout: float) -> Any:
        ultimo: Optional[TelegramErro] = None
        for n in range(TENTATIVAS):
            try:
                return self._chamar(metodo, dados, timeout)
            except TelegramErro as e:
                ultimo = e
                if not e.repetir or n == TENTATIVAS - 1:
                    break
                self._pausa(min(60.0, e.retry_after) if e.retry_after else (1.0 if n == 0 else 2.0))
        log.warning("Telegram: %s", ultimo)
        raise ultimo  # type: ignore[misc]

    # ------------------------------------------------------------ métodos
    def get_updates(self, offset: Optional[int], timeout: int = 25) -> list[dict]:
        dados: dict[str, Any] = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            dados["offset"] = offset
        try:
            return self._chamar("getUpdates", dados, timeout=timeout + 15) or []
        except TelegramErro as e:
            if e.talvez_entregue:  # em leitura, tempo esgotado é inofensivo
                return []
            raise

    def send_message(self, chat_id: str, texto: str, botoes: Optional[Botoes] = None,
                     silencioso: bool = True) -> int:
        tec = teclado(botoes) if botoes else None
        partes = quebrar_texto(texto)
        ultimo = 0
        for i, parte in enumerate(partes):
            dados: dict[str, Any] = {"chat_id": chat_id, "text": parte, "disable_notification": silencioso}
            if tec and i == len(partes) - 1:
                dados["reply_markup"] = tec
            ultimo = int(self._com_repeticao("sendMessage", dados, timeout=30)["message_id"])
        return ultimo

    def edit_message(self, chat_id: str, message_id: int, texto: str, botoes: Optional[Botoes] = None) -> None:
        dados = {"chat_id": chat_id, "message_id": message_id, "text": quebrar_texto(texto)[0],
                 "reply_markup": teclado(botoes)}
        try:
            self._com_repeticao("editMessageText", dados, timeout=30)
        except TelegramErro as e:
            if "not modified" in str(e):  # mesmo texto: nada a fazer
                return
            raise

    def send_voice(self, chat_id: str, arquivo: Path) -> int:
        """Manda um áudio (OGG/Opus) como mensagem de voz. Envio de arquivo vai em multipart, não em JSON."""
        import uuid
        limite = uuid.uuid4().hex
        cabeca = (f"--{limite}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n"
                  f"--{limite}\r\nContent-Disposition: form-data; name=\"voice\"; filename=\"resposta.ogg\"\r\n"
                  "Content-Type: audio/ogg\r\n\r\n")
        corpo = cabeca.encode("utf-8") + Path(arquivo).read_bytes() + f"\r\n--{limite}--\r\n".encode("utf-8")
        pedido = urllib.request.Request(f"{self.BASE}/bot{self._token}/sendVoice", data=corpo,
                                        headers={"Content-Type": f"multipart/form-data; boundary={limite}"})
        try:
            with urllib.request.urlopen(pedido, timeout=60) as r:
                resp = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise TelegramErro(self._seguro(f"sendVoice: falhou ({type(e).__name__})")) from None
        if not resp.get("ok"):
            raise TelegramErro(self._seguro(f"sendVoice: {str(resp.get('description', 'erro'))[:200]}"))
        return int((resp.get("result") or {}).get("message_id") or 0)

    def digitando(self, chat_id: str) -> None:
        """Mostra "digitando..." no Telegram (some sozinho em ~5 s ou quando a resposta chega)."""
        try:
            self._chamar("sendChatAction", {"chat_id": chat_id, "action": "typing"}, timeout=10)
        except TelegramErro:
            pass  # é só enfeite: nunca atrapalha a resposta

    def mostrar_menu(self, chat_id: str, texto: str, linhas: list[list[str]]) -> int:
        """Mensagem que deixa um menu FIXO de botões no lugar do teclado (o botão manda o próprio texto)."""
        dados = {"chat_id": chat_id, "text": quebrar_texto(texto)[0], "disable_notification": True,
                 "reply_markup": {"keyboard": [[{"text": b} for b in linha] for linha in linhas],
                                  "resize_keyboard": True, "is_persistent": True}}
        return int(self._com_repeticao("sendMessage", dados, timeout=30)["message_id"])

    def baixar_arquivo(self, file_id: str, destino: Path, limite_bytes: int = 20 * 1024 * 1024) -> Path:
        """Baixa um arquivo enviado ao bot (ex.: áudio). O Telegram só entrega até 20 MB por bot."""
        info = self._com_repeticao("getFile", {"file_id": file_id}, timeout=30) or {}
        caminho = info.get("file_path")
        if not caminho:
            raise TelegramErro("getFile: o Telegram não informou o arquivo")
        if int(info.get("file_size") or 0) > limite_bytes:
            raise TelegramErro("getFile: arquivo grande demais")
        url = f"{self.BASE}/file/bot{self._token}/{caminho}"
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                dados = r.read(limite_bytes + 1)
        except (urllib.error.URLError, OSError) as e:
            raise TelegramErro(self._seguro(f"download: falha de rede ({type(e).__name__})"), repetir=True) from None
        if len(dados) > limite_bytes:
            raise TelegramErro("download: arquivo grande demais")
        destino.write_bytes(dados)
        return destino

    def answer_callback(self, callback_id: str, texto: str = "") -> None:
        dados: dict[str, Any] = {"callback_query_id": callback_id}
        if texto:
            dados["text"] = texto[:190]
        try:
            self._chamar("answerCallbackQuery", dados, timeout=15)
        except TelegramErro as e:  # clique velho ("query is too old"): não é grave
            log.info("Telegram: resposta ao clique não foi aceita: %s", e)
