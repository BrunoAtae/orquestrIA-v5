"""Botões de aprovação ✅ / ❌ (Vault: 00_SISTEMA/PERMISSOES.md, "Regras comuns").

callback_data = "<a|n>:<request_id>:<rodada>:<8 primeiros do hash do conteúdo>" (cabe em 64 bytes).
- Vale para UM request_id, UMA rodada de aprovação e o conteúdo EXATO (hash). Mudou: recusa.
- Clique repetido devolve a decisão já gravada e não decide de novo (Aprovacoes.decidir).
- Este módulo só GRAVA a decisão. Quem leva o pedido adiante é o laço principal.
Origem: botões ✅ ❌ do nucleo.py da v2.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Callable, Optional

from app.core.contracts import Status, TaskRequest
from app.core.permissions import Aprovacoes, PermissaoErro, hash_conteudo, rodada
from app.core.state_manager import Estado, EstadoErro
from app.telegram import textos
from app.telegram.api import API, TelegramErro
from app.utils.arquivos import ler_json

log = logging.getLogger("secretario.telegram")

_RE_CB = re.compile(r"^(a|n):(REQ-\d{8}-\d{4,}):(\d{1,3}):([0-9a-f]{8})$")


def callbacks_aprovacao(req: TaskRequest) -> list[tuple[str, str]]:
    n, h = rodada(req), hash_conteudo(req)[:8]
    return [("✅ Aprovar", f"a:{req.request_id}:{n}:{h}"), ("❌ Negar", f"n:{req.request_id}:{n}:{h}")]


def ler_clique(dado: str) -> Optional[tuple[bool, str, int, str]]:
    """'a:REQ-...:1:abcd1234' -> (aprovar, request_id, rodada, 8 do hash). Fora do formato: None."""
    m = _RE_CB.match(dado)
    return (m.group(1) == "a", m.group(2), int(m.group(3)), m.group(4)) if m else None


def decidir_clique(estado: Estado, aprovacoes: Aprovacoes, relogio: Callable[[], datetime], req: TaskRequest,
                   aprovar: bool, n: int, h8: str, por: str) -> tuple[str, Optional[str]]:
    """A regra de UM clique ✅/❌, igual para o Telegram e para o chat do app (03/12/2026, decisão do usuário:
    "a confirmação P2 continua pelos 2"). Vale só para a rodada e o conteúdo EXATOS que foram mostrados.
    Devolve (texto curto do clique, texto que entra na mensagem). Nunca levanta."""
    if n != rodada(req):
        return "Este botão é de um pedido de aprovação antigo.", "Botão antigo: nada foi decidido."
    if req.status is not Status.AWAITING_APPROVAL:
        # pode já ter sido decidido (o motor só anda no próximo ciclo): mostra a decisão gravada
        return _ja_decidido(aprovacoes, req, n) or (
            f"Este pedido não aguarda aprovação (está {textos.NOME_STATUS[req.status]}).",
            f"Nada decidido: o pedido está {textos.NOME_STATUS[req.status]}.")
    hash_atual = hash_conteudo(req)
    if hash_atual[:8] != h8:
        log.warning("%s: clique com hash antigo (conteúdo mudou)", req.request_id)
        return "O conteúdo mudou desde o pedido. Nada foi aprovado.", "Conteúdo mudou: nada foi aprovado."
    try:
        d = aprovacoes.decidir(req, aprovar, por=por, agora=relogio(), hash_visto=hash_atual)
    except PermissaoErro as e:
        return str(e)[:190], None
    quando = f"{d.em:%d/%m/%Y %H:%M}"
    log.info("%s: %s por %s%s", req.request_id, "aprovado" if d.aprovado else "negado", por,
             " (clique repetido)" if d.ja_existia else "")
    txt = textos.texto_decisao(d.aprovado, quando, d.ja_existia)
    return txt, txt


def _ja_decidido(aprovacoes: Aprovacoes, req: TaskRequest, n: int) -> Optional[tuple[str, str]]:
    arq = aprovacoes.pasta / f"{req.request_id}.{n}.decisao.json"
    if not arq.exists():
        return None
    d = ler_json(arq)
    quando = f"{datetime.fromisoformat(d['em']):%d/%m/%Y %H:%M}"
    txt = textos.texto_decisao(bool(d["aprovado"]), quando, ja_existia=True)
    return txt, txt


class Botoes:
    def __init__(self, api: API, estado: Estado, aprovacoes: Aprovacoes, relogio: Callable[[], datetime]):
        self.api = api
        self.estado = estado
        self.aprovacoes = aprovacoes
        self.relogio = relogio

    def _editar(self, q: dict, texto: str) -> None:
        msg = q.get("message") or {}
        chat = (msg.get("chat") or {}).get("id")
        mid = msg.get("message_id")
        if chat is None or mid is None:
            return
        try:
            self.api.edit_message(str(chat), int(mid), texto, botoes=None)  # tira os botões
        except TelegramErro as e:
            log.warning("não consegui atualizar a mensagem do botão: %s", e)

    def tratar(self, q: dict, user_id: str) -> None:
        cb_id = str(q.get("id", ""))
        m = _RE_CB.match(str(q.get("data", "")))
        if not m:
            self.api.answer_callback(cb_id, "Botão desconhecido.")
            return
        aprovar, rid, n, h8 = m.group(1) == "a", m.group(2), int(m.group(3)), m.group(4)
        try:
            req = self.estado.carregar(rid)
        except EstadoErro:
            self.api.answer_callback(cb_id, "Pedido não encontrado.")
            return
        texto_base = (q.get("message") or {}).get("text", "") or ""
        resposta, final = self._decidir(req, aprovar, n, h8, user_id)
        self.api.answer_callback(cb_id, resposta)
        if final:
            self._editar(q, f"{texto_base}\n\n{final}" if texto_base else final)

    def _decidir(self, req: TaskRequest, aprovar: bool, n: int, h8: str,
                 user_id: str) -> tuple[str, Optional[str]]:
        """(texto curto do clique, texto que entra na mensagem). Nunca levanta."""
        return decidir_clique(self.estado, self.aprovacoes, self.relogio, req, aprovar, n, h8,
                              por=f"telegram:{user_id}")
