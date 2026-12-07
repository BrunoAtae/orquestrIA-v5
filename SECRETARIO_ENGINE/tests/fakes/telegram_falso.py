"""Telegram de mentira: mesma interface da TelegramAPI, tudo em memória (para os testes)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.telegram.api import TelegramErro, validar_botoes


@dataclass
class Msg:
    id: int
    chat_id: str
    texto: str
    botoes: list = field(default_factory=list)
    silencioso: bool = True
    editada: int = 0


class TelegramFalso:
    def __init__(self, dono: str = "111"):
        self.dono = dono
        self.msgs: dict[int, Msg] = {}
        self.fila: list[dict] = []
        self.respostas_clique: list[tuple[str, str]] = []
        self._prox_msg = 100
        self._prox_update = 1
        self.falhar_envio: Optional[TelegramErro] = None
        self.offsets_pedidos: list[Optional[int]] = []

    # ---- lado do bot (interface API)
    def get_updates(self, offset, timeout=0):
        self.offsets_pedidos.append(offset)
        return [u for u in self.fila if offset is None or u["update_id"] >= offset]

    def send_message(self, chat_id, texto, botoes=None, silencioso=True):
        if self.falhar_envio:
            raise self.falhar_envio
        self._prox_msg += 1
        self.msgs[self._prox_msg] = Msg(self._prox_msg, str(chat_id), texto, validar_botoes(botoes), silencioso)
        return self._prox_msg

    def send_voice(self, chat_id, arquivo):
        from pathlib import Path as _P
        self.vozes = getattr(self, "vozes", [])
        self.vozes.append((str(chat_id), _P(arquivo).read_bytes()))
        return len(self.vozes)

    def edit_message(self, chat_id, message_id, texto, botoes=None):
        if self.falhar_envio:
            raise self.falhar_envio
        m = self.msgs[int(message_id)]
        m.texto, m.botoes, m.editada = texto, validar_botoes(botoes), m.editada + 1

    def answer_callback(self, callback_id, texto=""):
        self.respostas_clique.append((callback_id, texto))

    def digitando(self, chat_id):
        self.digitou = getattr(self, "digitou", 0) + 1

    def mostrar_menu(self, chat_id, texto, linhas):
        mid = self.send_message(chat_id, texto)
        self.menus = getattr(self, "menus", []) + [(str(chat_id), linhas)]
        return mid

    def baixar_arquivo(self, file_id, destino, limite_bytes=20 * 1024 * 1024):
        from pathlib import Path
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(b"OggS-falso-" + str(file_id).encode())
        self.baixados = getattr(self, "baixados", []) + [file_id]
        return destino

    def mandar_audio(self, de: Optional[str] = None, file_id: str = "voz1") -> dict:
        de = de or self.dono
        return self._update({"message": {"message_id": 8000 + self._prox_update, "from": {"id": int(de)},
                                         "chat": {"id": int(de)}, "voice": {"file_id": file_id, "duration": 3}}})

    # ---- lado do usuário
    def _update(self, corpo: dict) -> dict:
        u = {"update_id": self._prox_update, **corpo}
        self._prox_update += 1
        self.fila.append(u)
        return u

    def escrever(self, texto: str, de: Optional[str] = None, message_id: Optional[int] = None) -> dict:
        de = de or self.dono
        mid = message_id if message_id is not None else 5000 + self._prox_update
        return self._update({"message": {"message_id": mid, "from": {"id": int(de)},
                                         "chat": {"id": int(de), "type": "private"}, "text": texto}})

    def mandar_foto(self, de: Optional[str] = None) -> dict:
        de = de or self.dono
        return self._update({"message": {"message_id": 7000 + self._prox_update, "from": {"id": int(de)},
                                         "chat": {"id": int(de)}, "photo": [{}]}})

    def clicar(self, msg_id: int, rotulo: str, de: Optional[str] = None) -> dict:
        m = self.msgs[msg_id]
        cb = next(c for r, c in m.botoes if rotulo.lower() in r.lower())
        return self.clicar_dado(msg_id, cb, de)

    def clicar_dado(self, msg_id: int, dado: str, de: Optional[str] = None) -> dict:
        de = de or self.dono
        m = self.msgs[msg_id]
        return self._update({"callback_query": {
            "id": f"cb{self._prox_update}", "from": {"id": int(de)}, "data": dado,
            "message": {"message_id": msg_id, "chat": {"id": int(m.chat_id)}, "text": m.texto}}})

    # ---- consulta
    def para(self, chat_id: str) -> list[Msg]:
        return [m for m in self.msgs.values() if m.chat_id == str(chat_id)]

    def com_botoes(self) -> list[Msg]:
        return [m for m in self.msgs.values() if m.botoes]

    def textos(self) -> list[str]:
        return [m.texto for m in self.msgs.values()]
