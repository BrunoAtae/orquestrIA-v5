"""F3: o aviso no celular (push) sai do SERVIDOR da nuvem.

    App ──PUT /v1/dispositivos──> servidor ──> tabela `dispositivos` (dono = o do login)
    Motor da nuvem: pedido do app terminou ou espera o seu OK ──> AvisadorNuvem.avisar(dono, …)
    AvisadorNuvem ──> Supabase: os endereços SÓ daquele dono ──> Google (passe) ──> Firebase (um aviso por aparelho)

Regra mantida do PC: o aviso NUNCA leva o texto da conversa nem o resultado (aparece na tela de bloqueio).
Só textos fixos: "O Secretário respondeu" / "🔐 Um pedido precisa do seu OK" (e, na F5, o título curto que o próprio
usuário deu ao lembrete). Endereço que o Firebase diz não existir mais é apagado (só daquele dono).

Configuração: variável FIREBASE_CONTA_JSON_B64 (o JSON da conta de serviço do Firebase em base64). Sem ela, o aviso
fica desligado, com UMA linha no log dizendo por quê; o resto do servidor funciona igual.
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import threading
import urllib.parse
from collections import deque
from datetime import datetime, timezone
from typing import Mapping, Optional

from fastapi import APIRouter, Depends, Response

from app.api.modelos_nuvem import Dispositivo
from app.core.contracts import Status, TaskRequest
from app.nuvem.aviso_push import (CORPO_OK, CORPO_RESPOSTA, ETIQUETA, FCM, TITULO_OK, TITULO_RESPOSTA, AvisoErro,
                                  AvisoPush, ContaServico, Transporte, ler_conta_de_texto)

log = logging.getLogger("secretario.nuvem")

ENV_CONTA_B64 = "FIREBASE_CONTA_JSON_B64"
ORIGEM_APP = "app_nuvem"   # só pedidos que vieram do app geram aviso
MAX_APARELHOS = 10


class AvisadorNuvem(AvisoPush):
    """Reaproveita do AvisoPush do PC o passe do Google e a chamada HTTP; os aparelhos vêm do ClientePostgrest,
    sempre filtrados pelo dono do pedido."""

    def __init__(self, conta: ContaServico, cliente, transporte: Optional[Transporte] = None, **kw):
        super().__init__(conta, supabase=None, dono="", transporte=transporte, **kw)
        self.cliente = cliente
        self._trava = threading.Lock()  # o passe do Google é um só para todos os donos
        self._ja_avisados: deque[tuple[str, int]] = deque(maxlen=2000)

    # ------------------------------------------------------------ aparelhos
    def _aparelhos(self, dono: str) -> list[str]:
        try:
            linhas = self.cliente.selecionar("dispositivos", {"dono": dono}, ordem="atualizado_em.desc",
                                             limite=MAX_APARELHOS)
        except Exception as e:  # noqa: BLE001 - NuvemErro (já sem a chave) ou rede
            raise AvisoErro(f"não consegui ler os celulares no Supabase ({str(e)[:120]})") from None
        return [str(x["token"]) for x in linhas if isinstance(x, dict) and x.get("token")]

    def _apagar(self, dono: str, token: str) -> None:
        try:
            self.cliente.apagar("dispositivos", {"dono": dono, "token": token})
        except Exception:  # noqa: BLE001 - fica para a próxima vez
            log.warning("aviso no celular: não consegui tirar um aparelho que saiu")

    # ------------------------------------------------------------ envio
    def avisar(self, dono: str, titulo: str, texto: str, dados: Optional[Mapping[str, str]] = None) -> int:
        """Um aviso para cada aparelho do `dono`. Devolve quantos o Firebase aceitou. Erro vira AvisoErro."""
        tokens = self._aparelhos(dono)
        if not tokens:
            return 0
        url = FCM.format(projeto=urllib.parse.quote(self.conta.projeto, safe=""))
        aceitos, falhas = 0, []
        for token in tokens:
            with self._trava:
                passe = self._passe_google()
            msg = {"message": {
                "token": token,
                "notification": {"title": titulo, "body": texto},
                "data": {"abrir": "conversa", **{k: str(v) for k, v in (dados or {}).items()}},
                "android": {"priority": "high", "notification": {"tag": ETIQUETA}},
            }}
            status, resposta = self._chamar("POST", url, {"Authorization": f"Bearer {passe}",
                                                          "Content-Type": "application/json; UTF-8"},
                                            json.dumps(msg, ensure_ascii=False).encode("utf-8"))
            if status == 200:
                aceitos += 1
                continue
            try:
                erro = json.loads(resposta.decode("utf-8")).get("error") or {}
            except (ValueError, AttributeError):
                erro = {}
            codigo = str(erro.get("status", "")) if isinstance(erro, dict) else ""
            detalhes = json.dumps(erro.get("details", []) if isinstance(erro, dict) else [])
            if status == 404 or "UNREGISTERED" in detalhes or codigo == "NOT_FOUND":
                self._apagar(dono, token)  # app desinstalado ou endereço vencido
                continue
            if status == 401:
                with self._trava:
                    self._passe = ""
            falhas.append(f"{status}{' ' + codigo if codigo else ''}")
        if falhas and not aceitos:
            raise AvisoErro(f"o Firebase recusou o aviso ({', '.join(falhas[:3])})")
        return aceitos

    def pedido_mudou(self, req: TaskRequest) -> None:
        """Ouvinte do orquestrador (`ao_mudar`). Só pedidos do app; nunca levanta erro; um aviso por mudança."""
        if req.from_ != ORIGEM_APP or not req.context.dono:
            return
        marca = (req.request_id, len(req.history))
        if marca in self._ja_avisados:
            return
        self._ja_avisados.append(marca)
        if req.status is Status.AWAITING_APPROVAL:
            titulo, texto = TITULO_OK, CORPO_OK
        elif req.status in (Status.COMPLETED, Status.FAILED):
            titulo, texto = TITULO_RESPOSTA, CORPO_RESPOSTA
        else:
            return
        try:
            self.avisar(req.context.dono, titulo, texto, {"request_id": req.request_id})
        except AvisoErro as e:
            log.warning("aviso no celular: %s", e)
        except Exception as e:  # noqa: BLE001 - o aviso nunca derruba o motor
            log.warning("aviso no celular: erro inesperado (%s)", type(e).__name__)


def montar_avisador(env: Mapping[str, str], cliente, transporte: Optional[Transporte] = None
                    ) -> Optional[AvisadorNuvem]:
    """O avisador, ou None (desligado) com uma linha no log dizendo por quê. Nunca mostra o conteúdo do JSON."""
    bruto = (env.get(ENV_CONTA_B64) or "").strip()
    if not bruto:
        log.info("aviso no celular: desligado (falta %s no ambiente)", ENV_CONTA_B64)
        return None
    try:
        texto = base64.b64decode(bruto, validate=True).decode("utf-8")
    except (binascii.Error, ValueError):
        log.warning("aviso no celular: desligado (%s não é um base64 válido)", ENV_CONTA_B64)
        return None
    try:
        conta = ler_conta_de_texto(texto, origem=ENV_CONTA_B64)
    except AvisoErro as e:
        log.warning("aviso no celular: desligado (%s)", e)
        return None
    log.info("aviso no celular: ligado (projeto %s)", conta.projeto)
    return AvisadorNuvem(conta, cliente, transporte=transporte)


def ligar_avisos(motor, avisador: Optional[AvisadorNuvem]) -> None:
    if avisador is not None:
        motor.orquestrador.ao_mudar.append(avisador.pedido_mudou)


# ---------------------------------------------------------------- rotas /v1/dispositivos
def rotas_dispositivos(ctx) -> APIRouter:
    from app.api.nuvem import dono_logado
    r = APIRouter(prefix="/v1")

    @r.put("/dispositivos", status_code=204)
    def cadastrar(corpo: Dispositivo, dono: str = Depends(dono_logado)):
        ctx.conferir_limite(dono)
        agora = datetime.now(timezone.utc).isoformat()
        ctx.armazem.cliente.inserir("dispositivos", {"dono": dono, "token": corpo.token, "atualizado_em": agora},
                                    on_conflict="dono,token", mesclar=True)
        return Response(status_code=204)

    @r.delete("/dispositivos", status_code=204)
    def descadastrar(corpo: Dispositivo, dono: str = Depends(dono_logado)):
        ctx.conferir_limite(dono)
        ctx.armazem.cliente.apagar("dispositivos", {"dono": dono, "token": corpo.token})
        return Response(status_code=204)

    return r


__all__ = ["AvisadorNuvem", "montar_avisador", "ligar_avisos", "rotas_dispositivos", "ENV_CONTA_B64",
           "TITULO_OK", "TITULO_RESPOSTA"]
