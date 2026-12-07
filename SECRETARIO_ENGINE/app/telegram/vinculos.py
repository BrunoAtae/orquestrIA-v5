"""Quem é o dono do bot, o pareamento e a ligação mensagem <-> request_id.

Onde fica cada coisa:
- Dono e pareamento: `~/.orquestria/telegram/` (fora do Drive). O ID do `.env` (TELEGRAM_USER_ID) vence.
- Ligações com pedidos: `07_SISTEMA_DADOS/telegram/` (junto do estado; escrito só pelo Python).
  * `origem/REQ.json`: de qual chat e mensagem veio o pedido e qual mensagem de "recebido" mostra o
    estado. Escrito UMA vez, pela recepção (criação exclusiva).
  * `avisos/REQ.json`: o que já foi avisado. Escrito só pelo avisador (laço principal).
  Dois escritores, dois arquivos: nunca disputam o mesmo arquivo.
"""
from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.utils.arquivos import criar_exclusivo, gravar_atomico, ler_json, para_json

MAX_TENTATIVAS_PAREAMENTO = 5


class Dono:
    """Só um usuário (ID numérico) é atendido. Sem dono ainda: pareamento por código de uso único."""

    def __init__(self, pasta_privada_tg: Path, id_do_env: Optional[str], relogio):
        self.pasta = Path(pasta_privada_tg)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self._id_env = (id_do_env or "").strip() or None
        self._relogio = relogio
        if self._id_env and not self._id_env.lstrip("-").isdigit():
            raise ValueError("TELEGRAM_USER_ID deve ser o número do usuário, não o @nome.")

    @property
    def _arq_dono(self) -> Path:
        return self.pasta / "dono.json"

    @property
    def _arq_codigo(self) -> Path:
        return self.pasta / "pareamento.json"

    def id(self) -> Optional[str]:
        if self._id_env:
            return self._id_env
        try:
            return str(ler_json(self._arq_dono)["user_id"])
        except (OSError, ValueError, KeyError):
            return None

    def autorizado(self, user_id: str) -> bool:
        dono = self.id()
        return dono is not None and str(user_id) == dono

    def codigo(self) -> Optional[str]:
        """Código de pareamento atual (cria um se ainda não há dono). None = já pareado."""
        if self.id():
            return None
        try:
            return str(ler_json(self._arq_codigo)["codigo"])
        except (OSError, ValueError, KeyError):
            novo = f"{secrets.randbelow(1_000_000):06d}"
            gravar_atomico(self._arq_codigo, para_json({"codigo": novo, "erros": 0}))
            return novo

    def tentar_parear(self, user_id: str, codigo: str) -> bool:
        """/start <código>. Acertou: vira o dono (código some). Errou 5 vezes: código novo."""
        atual = self.codigo()
        if atual is None:
            return False
        if secrets.compare_digest(codigo.strip(), atual):
            gravar_atomico(self._arq_dono, para_json({
                "user_id": str(user_id), "pareado_em": self._relogio().isoformat(timespec="seconds")}))
            self._arq_codigo.unlink(missing_ok=True)
            return True
        dados = ler_json(self._arq_codigo)
        dados["erros"] = int(dados.get("erros", 0)) + 1
        if dados["erros"] >= MAX_TENTATIVAS_PAREAMENTO:
            self._arq_codigo.unlink(missing_ok=True)  # o próximo codigo() gera outro
        else:
            gravar_atomico(self._arq_codigo, para_json(dados))
        return False


class Vinculos:
    def __init__(self, pasta_estado: Path):
        self.raiz = Path(pasta_estado) / "telegram"
        self.pasta_origem = self.raiz / "origem"
        self.pasta_avisos = self.raiz / "avisos"
        for p in (self.pasta_origem, self.pasta_avisos):
            p.mkdir(parents=True, exist_ok=True)

    # ---- origem (recepção; escrita uma vez)
    def registrar_origem(self, request_id: str, chat_id: str, message_id: Optional[int],
                         msg_estado: Optional[int], quando: datetime, audio: bool = False) -> bool:
        return criar_exclusivo(self.pasta_origem / f"{request_id}.json", para_json({
            "request_id": request_id, "chat_id": str(chat_id), "message_id": message_id,
            "msg_estado": msg_estado, "em": quando.isoformat(timespec="seconds"), "audio": audio}))

    def tem_origem(self, request_id: str) -> bool:
        return (self.pasta_origem / f"{request_id}.json").exists()

    def origem(self, request_id: str) -> Optional[dict]:
        arq = self.pasta_origem / f"{request_id}.json"
        try:
            return ler_json(arq) if arq.exists() else None
        except (OSError, ValueError):
            return None

    # ---- avisos (só o avisador escreve)
    def avisos(self, request_id: str) -> dict:
        arq = self.pasta_avisos / f"{request_id}.json"
        try:
            return ler_json(arq) if arq.exists() else {}
        except (OSError, ValueError):
            return {}

    def gravar_avisos(self, request_id: str, dados: dict) -> None:
        gravar_atomico(self.pasta_avisos / f"{request_id}.json", para_json(dados))


class Offset:
    """Até onde as atualizações do Telegram já foram tratadas (fora do Drive: muda a toda mensagem)."""

    def __init__(self, pasta_privada_tg: Path):
        self.arq = Path(pasta_privada_tg) / "offset.json"

    def ler(self) -> Optional[int]:
        try:
            return int(ler_json(self.arq)["offset"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def gravar(self, offset: int) -> None:
        gravar_atomico(self.arq, para_json({"offset": int(offset)}))
