"""Avisador: mostra no Telegram o estado de cada pedido. Roda no laço principal, a cada ciclo.

- Pedido que veio do Telegram: a mensagem "Recebido" é EDITADA a cada mudança de estado; no fim,
  chega uma mensagem nova com o resultado (ou o motivo da falha).
- Pedido aguardando aprovação (de qualquer origem, inclusive o pedido de ajuda da recuperação):
  mensagem com ✅ / ❌ para o dono, uma por rodada. Quando o pedido sai da espera, os botões somem.
- O que já foi avisado fica em `07_SISTEMA_DADOS/telegram/avisos/`. Falha de rede: tenta no próximo
  ciclo (aviso pode, no pior caso, sair duas vezes; decisão nunca, porque o clique é idempotente).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

from app.core.contracts import TERMINAIS, Status, TaskRequest
from app.core.permissions import MOTIVO_P2_AUTO, Aprovacoes, rodada
from app.core.state_manager import Estado
from app.telegram import textos
from app.telegram.api import API, TelegramErro
from app.telegram.callbacks import callbacks_aprovacao
from app.telegram.vinculos import Dono, Vinculos
from app.utils.arquivos import ler_json

log = logging.getLogger("secretario.telegram")


class Avisador:
    def __init__(self, api: API, estado: Estado, aprovacoes: Aprovacoes, dono: Dono, vinculos: Vinculos,
                 falador=None):
        self.falador = falador  # parte 4: o resultado também em áudio, se o pedido veio por áudio
        self.api = api
        self.estado = estado
        self.aprovacoes = aprovacoes
        self.dono = dono
        self.vinculos = vinculos
        self.ao_final = None  # (request_id, texto) -> None: a conversa fica sabendo do resultado (ligado no motor)

    def _texto_aprovacao(self, req: TaskRequest, n: int) -> str:
        pedido = self.aprovacoes.pedido_atual(req.request_id, n) or {}
        return textos.texto_aprovacao(req, pedido.get("motivo", "Ação restrita (P2)."))

    def _decisao_txt(self, rid: str, n: int) -> str:
        arq = self.aprovacoes.pasta / f"{rid}.{n}.decisao.json"
        if not arq.exists():
            return ""
        try:
            d = ler_json(arq)
        except (OSError, ValueError):
            return ""
        return textos.texto_decisao(bool(d["aprovado"]), f"{datetime.fromisoformat(d['em']):%d/%m/%Y %H:%M}",
                                    ja_existia=False)

    def verificar(self) -> int:
        """Um passe. Devolve quantas mensagens mandou ou editou. Sem dono pareado: nada a avisar."""
        dono = self.dono.id()
        if dono is None:
            return 0
        feitos = 0
        for req in self.estado.listar():
            try:
                feitos += self._um(req, dono)
            except TelegramErro as e:
                log.warning("aviso de %s ficou para o próximo ciclo: %s", req.request_id, e)
                break  # sem rede: não insiste nos outros agora
        return feitos

    def _um(self, req: TaskRequest, dono: str) -> int:
        rid = req.request_id
        av = self.vinculos.avisos(rid)
        if av.get("final") and req.status in TERMINAIS:
            return 0
        feitos = 0
        origem: Optional[dict] = self.vinculos.origem(rid) if req.from_ in ("telegram", "telegram_ia") else None
        aprov: dict = dict(av.get("aprovacoes") or {})

        def gravar() -> None:
            av["aprovacoes"] = aprov
            self.vinculos.gravar_avisos(rid, av)

        # 1. estado na mensagem "Recebido"
        if origem and av.get("ultimo_status") != req.status.value:
            if origem.get("msg_estado"):
                self.api.edit_message(origem["chat_id"], int(origem["msg_estado"]), textos.texto_recebido(req))
                feitos += 1
            av["ultimo_status"] = req.status.value
            gravar()

        # 2. aprovação: uma mensagem com botões por rodada
        if req.status is Status.AWAITING_APPROVAL:
            n = rodada(req)
            if str(n) not in aprov:
                mid = self.api.send_message(dono, self._texto_aprovacao(req, n), botoes=callbacks_aprovacao(req),
                                            silencioso=False)
                aprov[str(n)] = {"msg": mid, "aberta": True}
                feitos += 1
                gravar()
        # 3. saiu da espera: tira os botões das mensagens que ficaram abertas
        else:
            for chave, info in aprov.items():
                if info.get("aberta"):
                    n = int(chave)
                    fim = self._decisao_txt(rid, n) or f"Encerrado: o pedido está {textos.NOME_STATUS[req.status]}."
                    self.api.edit_message(dono, int(info["msg"]), f"{self._texto_aprovacao(req, n)}\n\n{fim}")
                    info["aberta"] = False
                    feitos += 1
                    gravar()

        # 4. resultado final: pedidos do Telegram (na conversa de origem) e das rotinas agendadas (ao dono)
        if req.status in TERMINAIS and not av.get("final"):
            autoaprovado = any(h.motivo == MOTIVO_P2_AUTO for h in req.history)
            destino = origem["chat_id"] if origem else (
                dono if req.from_ == "agendador" or autoaprovado else None)
            if destino:
                final = textos.texto_final(req)
                self.api.send_message(destino, final, silencioso=req.status is Status.COMPLETED)
                feitos += 1
                if origem and origem.get("audio"):
                    from app.telegram.handlers import falar_em_audio
                    falar_em_audio(self.api, self.falador, destino, final)
                if self.ao_final is not None:
                    try:
                        self.ao_final(rid, final)
                    except Exception:  # noqa: BLE001 - anotar na conversa nunca atrapalha o aviso
                        log.exception("não consegui anotar o resultado de %s na conversa", rid)
            av["final"] = True
            gravar()
        return feitos
