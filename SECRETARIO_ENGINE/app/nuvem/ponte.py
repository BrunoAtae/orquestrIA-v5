"""Ponte com a nuvem (P-56, Fase 3, 02/12/2026): o PC busca o que o celular deixou no Supabase e publica o painel.

A cada rodada (padrão 30 s, num fio separado para não travar o motor):
1. Caixa de entrada: cada notificação de banco vira o mesmo pedido da porta (`financas_lancar`, origem "celular"),
   com o porteiro de sempre. Depois o item é marcado como processado e o texto é APAGADO da nuvem.
   Formato torto, app que não é banco ou texto que não é lançamento: descartado (e apagado), sem pedido.
2. Painel: quadro, humor, metas e finanças do mês, iguais aos da porta do app de PC. Só manda o que mudou.

3. Chat do app (03/12/2026): item `mensagem` ({"id", "texto"}) entra no MESMO chat do painel e do Telegram
   (`ChatPainel.receber`, canal "celular"); o texto é apagado da caixa logo depois. As últimas 25 trocas vão para
   o bloco `conversa` do painel (decisão do usuário), com os botões ✅/❌ quando um pedido precisa do OK.

4. Revisão de 03/12/2026: bloco `batimento` ({"agora"}) a cada minuto, para o app saber se o PC está vivo;
   pedido criado por botão do celular que FALHA ao executar vira aviso no chat; um bloco com defeito não
   impede os outros de serem publicados; com o chat desligado neste PC, o app vê um aviso em vez de silêncio.

A nuvem nunca chama o PC: é sempre o PC que busca e publica. Sem a URL, a chave ou o seu número de dono, não roda.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.contracts import TERMINAIS, Status, TaskType
from app.core.state_manager import EstadoErro
from app.financas.notificacao import NotificacaoBanco, payload_do_lancamento
from app.nuvem.supabase import NuvemErro, Supabase

log = logging.getLogger("secretario.nuvem")

ORIGEM = "celular"  # fora das origens do dono: um P2 vindo daqui sempre pede o seu ✅
BLOCOS = ("quadro", "humor", "metas", "financas", "conversa", "batimento")
BATIMENTO_S = 60  # de quanto em quanto tempo o PC diz "estou vivo" (o app avisa depois de 3 min sem notícia)
CHAT_DESLIGADO = {"pensando": False, "mensagens": [{
    "de": "maestro", "quando": "",
    "texto": "💬 O chat do app está desligado neste PC (painel_chat = false). Use o Telegram ou ligue o chat."}]}


NOMES_ACAO = {"mover": "mover o cartão", "humor": "registrar o humor", "meta_criar": "criar a meta",
              "meta_avancar": "avançar a meta", "meta_situacao": "mudar a meta"}


class AcaoCelular(BaseModel):
    """Um botão das telas do app (mover cartão, humor, metas). `corpo` é o MESMO da porta do PC e passa pelos
    mesmos modelos fechados e pelas mesmas regras (app/api/porta.py); só a origem muda ("celular")."""
    model_config = ConfigDict(extra="forbid")
    acao: Literal["mover", "humor", "meta_criar", "meta_avancar", "meta_situacao"]
    id: Optional[int] = Field(default=None, ge=1)
    corpo: dict[str, Any]


class MensagemCelular(BaseModel):
    """O que o app manda no chat. O `id` é do app (para mostrar "enviando…" até a resposta chegar)."""
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    texto: str = Field(min_length=1, max_length=2000)


def blocos_do_painel(cfg) -> dict[str, Any]:
    """O mesmo conteúdo que a porta mostra ao app de PC. Bloco de módulo desligado fica de fora."""
    from app.api import porta
    fazer = {"quadro": porta.tarefas, "humor": porta.humor, "metas": porta.metas, "financas": porta.financas}
    modulo_de = {"quadro": "lista", "humor": "humor", "metas": "metas", "financas": "financas"}
    saida: dict[str, Any] = {}
    for nome, f in fazer.items():
        if modulo_de[nome] in cfg.modulos_desligados:
            continue  # módulo desligado neste PC: o bloco não vai para a nuvem
        try:
            saida[nome] = f(cfg)
        except porta.MoverErro:
            continue  # módulo desligado neste PC
        except Exception:  # noqa: BLE001 - um bloco com defeito não impede os outros
            log.exception("nuvem: bloco %s não montou", nome)
            continue
    return saida


@dataclass
class Situacao:
    ultima: str = ""           # hora da última rodada que terminou
    erro: str = ""             # o último erro ('' = a última deu certo)
    recebidos: int = 0         # itens da caixa tratados desde que o motor ligou
    viraram_pedido: int = 0
    mensagens: int = 0         # mensagens do chat do app
    publicados: int = 0        # blocos do painel enviados desde que o motor ligou
    pedidos: list[str] = field(default_factory=list)


class PonteNuvem:
    def __init__(self, cfg, cliente: Supabase, dono: str, estado, relogio: Callable[[], Any],
                 montar_painel: Optional[Callable[[Any], dict[str, Any]]] = None):
        self.cfg, self.cliente, self.dono, self.estado, self.relogio = cfg, cliente, dono, estado, relogio
        self.montar_painel = montar_painel or blocos_do_painel
        self.chat = None  # ChatPainel, ligado pelo motor depois de montar (None = chat desligado neste PC)
        self.situacao = Situacao()
        self._publicado: dict[str, str] = {}  # bloco -> resumo do que já está na nuvem
        self._batida = 0.0  # time.monotonic() do último batimento publicado
        self._acoes: dict[str, str] = {}  # pedido criado por botão do celular -> o que era (até terminar)
        self._trava = threading.Lock()

    # ------------------------------------------------------------ caixa de entrada
    def _tratar(self, item: dict[str, Any]) -> str:
        """Um item da caixa -> o que aconteceu (vai para a coluna `resultado`, sem dado pessoal)."""
        if item.get("tipo") == "mensagem":
            return self._mensagem(item)
        if item.get("tipo") == "acao":
            return self._acao(item)
        if item.get("tipo") != "notificacao_banco":
            return "descartado: tipo desconhecido"
        if "financas" in self.cfg.modulos_desligados:
            return "descartado: finanças desligadas neste PC"
        try:
            n = NotificacaoBanco.model_validate(item.get("dados") or {})
        except ValidationError:
            return "descartado: formato inválido"
        payload = payload_do_lancamento(n, self.relogio().tzinfo)
        if payload is None:
            return "descartado: não é gasto nem entrada de banco"
        req = self.estado.criar(TaskType.FINANCAS_LANCAR, payload, origem=ORIGEM, quando=self.relogio(),
                                chave_idempotencia=f"nuvem-fin-{payload['marca']}")
        self.situacao.viraram_pedido += 1
        self.situacao.pedidos = (self.situacao.pedidos + [req.request_id])[-20:]
        return f"pedido {req.request_id}"

    def _mensagem(self, item: dict[str, Any]) -> str:
        if self.chat is None:
            return "descartado: chat desligado neste PC"
        try:
            m = MensagemCelular.model_validate(item.get("dados") or {})
        except ValidationError:
            return "descartado: formato inválido"
        self.chat.receber(f"nuvem-{m.id}", m.texto, canal=ORIGEM)  # repetida (mesmo id) não é respondida de novo
        self.situacao.mensagens += 1
        return "entregue ao chat"

    def _acao(self, item: dict[str, Any]) -> str:
        from app.api import porta as pt
        try:
            a = AcaoCelular.model_validate(item.get("dados") or {})
        except ValidationError:
            return "descartado: formato inválido"

        def fazer(cfg, tipo, payload, chave) -> dict[str, Any]:  # o pedido nasce aqui, com origem "celular"
            req = self.estado.criar(tipo, payload, origem=ORIGEM, quando=self.relogio(),
                                    chave_idempotencia=f"nuvem-{chave}")
            self.situacao.viraram_pedido += 1
            self.situacao.pedidos = (self.situacao.pedidos + [req.request_id])[-20:]
            self._acoes[req.request_id] = NOMES_ACAO[a.acao]
            return {"pedido": req.request_id}

        modelos = {"mover": pt.Mover, "humor": pt.NovoHumor, "meta_criar": pt.NovaMeta,
                   "meta_avancar": pt.AvancoMeta, "meta_situacao": pt.SituacaoMeta}
        if a.acao in ("mover", "meta_avancar", "meta_situacao") and a.id is None:
            return "descartado: formato inválido"
        try:
            corpo = modelos[a.acao].model_validate(a.corpo)
            fazer_acao = {
                "mover": lambda: pt.mover(self.cfg, a.id, corpo, fazer),
                "humor": lambda: pt.registrar_humor(self.cfg, corpo, fazer),
                "meta_criar": lambda: pt.criar_meta(self.cfg, corpo, fazer),
                "meta_avancar": lambda: pt.avancar_meta(self.cfg, a.id, corpo, fazer),
                "meta_situacao": lambda: pt.mudar_meta(self.cfg, a.id, corpo, fazer),
            }[a.acao]
            r = fazer_acao()
        except ValidationError:
            return "descartado: formato inválido"
        except pt.MoverErro as e:  # a tarefa sumiu, a meta foi encerrada...: você fica sabendo pelo chat
            if self.chat is not None:
                self.chat.avisar(f"⚠️ Não fiz o que você pediu no app: {e.mensagem}")
            return f"recusado: {e.mensagem[:200]}"
        return f"pedido {r['pedido']}"

    def receber(self) -> int:
        tratados = 0
        for item in self.cliente.pendentes(self.dono):
            try:
                resultado = self._tratar(item)
            except EstadoErro:
                continue  # pedido igual sendo criado agora: fica para a próxima rodada
            self.cliente.marcar(self.dono, item["id"], self.relogio().isoformat(timespec="seconds"), resultado)
            tratados += 1
            self.situacao.recebidos += 1
        return tratados

    # ------------------------------------------------------------ painel
    aviso = None  # AvisoPush (app/nuvem/aviso_push.py), ligado pelo módulo; None = sem aviso no celular

    def publicar(self) -> int:
        enviados = 0
        blocos = dict(self.montar_painel(self.cfg))
        blocos["conversa"] = self.chat.recentes() if self.chat is not None else CHAT_DESLIGADO
        if time.monotonic() - self._batida >= BATIMENTO_S:
            blocos["batimento"] = {"agora": self.relogio().isoformat(timespec="seconds")}
        for nome, dados in blocos.items():
            resumo = hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False,
                                               default=str).encode("utf-8")).hexdigest()
            if self._publicado.get(nome) == resumo:
                continue
            self.cliente.publicar(self.dono, nome, dados, self.relogio().isoformat(timespec="seconds"))
            self._publicado[nome] = resumo
            if nome == "batimento":
                self._batida = time.monotonic()
            if nome == "conversa" and self.aviso is not None and self.chat is not None:
                self.aviso.conversa_publicada(dados)  # fala nova do Secretário = aviso no celular (nunca levanta)
            enviados += 1
            self.situacao.publicados += 1
        return enviados

    # ------------------------------------------------------------ botões do celular até o fim
    def acompanhar(self) -> None:
        """Pedido de botão do celular que terminou sem dar certo vira aviso no chat (o app não espera por ele)."""
        for rid, oque in list(self._acoes.items()):
            try:
                req = self.estado.carregar(rid)
            except EstadoErro:
                continue
            if req.status not in TERMINAIS:
                continue
            del self._acoes[rid]
            if req.status is not Status.COMPLETED and self.chat is not None:
                motivo = req.error.message if req.error else "o motor não conseguiu"
                self.chat.avisar(f"⚠️ Não deu para {oque} (pedido {rid}): {motivo}")

    # ------------------------------------------------------------ rodada
    def sincronizar(self) -> None:
        """Uma rodada inteira. Erro fica guardado na situação (e no log), nunca derruba o motor."""
        if not self._trava.acquire(blocking=False):
            return  # a rodada anterior ainda não terminou
        try:
            self.receber()
            self.acompanhar()
            self.publicar()
            self.situacao.erro = ""
        except NuvemErro as e:
            self.situacao.erro = str(e)
            log.warning("nuvem: %s", e)
        except Exception as e:  # noqa: BLE001 - a ponte nunca derruba o motor
            self.situacao.erro = f"erro inesperado ({type(e).__name__})"
            log.exception("nuvem: erro inesperado")
        finally:
            self.situacao.ultima = self.relogio().isoformat(timespec="seconds")
            self._trava.release()


__all__ = ["PonteNuvem", "Situacao", "blocos_do_painel", "ORIGEM", "BLOCOS"]
