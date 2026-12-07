"""Orquestrador: leva cada pedido pelo caminho do FLUXO.md, um passo de cada vez, gravando cada passo.

RECEIVED -> CLASSIFIED (o controlador dá as permissões do tipo)
CLASSIFIED -> P0: executa já | P1: QUEUED | P2: PLANNED -> AWAITING_APPROVAL
AWAITING_APPROVAL -> aprovado: QUEUED | negado/expirado/alterado: FAILED | pendente: espera
INTERRUPTED -> a recuperação decide (retomar ou pedir ajuda)
QUEUED -> o executor pega pela fila (prioridade, depois o mais antigo)

Na Fase 2 a classificação é direta (o tipo já vem no pedido). A tradução de texto livre em tipo
chega com o roteador (router.py) na Fase 3.
Origem: ciclo do pedido do nucleo.py da v2.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable, Optional

from app.core.contracts import NAO_TERMINAIS, TERMINAIS, ErrorInfo, Status, TaskRequest
from app.core.permissions import (MOTIVO_P2_AUTO, ORIGENS_DO_DONO, Aprovacoes, Nivel, PermissaoErro, Situacao,
                                  conceder, nivel)
from app.core.state_manager import Estado
from app.workers import queue
from app.workers.executor import Executor
from app.workers.recovery import Recuperacao

log = logging.getLogger("secretario.orquestrador")

_DO_EXECUTOR = {Status.QUEUED, Status.RUNNING, Status.VERIFYING}
MOTIVO_AUTONOMO = "P2 com autonomia nível 1: faz e avisa (você aprovou antes a subida)"
PREFIXO_FREIO = "P2 com freio: "
# Pedido do app (cartão arrastado, P-56 Fase 1): a pessoa está olhando a tela AGORA. Se o motor só o pega depois do
# prazo (estava desligado, travado ou ocupado com outra coisa longa), ele falha sem mexer em nada, para o cartão não
# se mover sozinho horas depois. Quem descarta é o próprio motor: ninguém de fora muda o pedido.
PRAZO_POR_ORIGEM_S = {"app": 60}


class Orquestrador:
    def __init__(self, estado: Estado, aprovacoes: Aprovacoes, executor: Executor,
                 recuperacao: Recuperacao, relogio: Callable[[], datetime], escada=None,
                 p2_autoaprovado: bool = False, freio: Optional[Callable[[TaskRequest], Optional[str]]] = None,
                 registros=None):
        self.registros = registros  # F1: Central de Atividades (só pedidos com dono; None = não anota)
        # F3: quem quer saber quando um pedido com dono termina ou passa a esperar o OK (ex.: aviso push).
        self.ao_mudar: list[Callable[[TaskRequest], None]] = []
        self.p2_autoaprovado = p2_autoaprovado  # motor.py passa o valor da config (padrão lá: True)
        self.freio = freio  # casos que pedem OK mesmo com o P2 automático (permissions.motivo_do_freio)
        self.estado = estado
        self.aprovacoes = aprovacoes
        self.executor = executor
        self.recuperacao = recuperacao
        self.relogio = relogio
        self.escada = escada  # Fase 8 (app/core/autonomia.py); None = níveis fixos

    # ---------------------------------------------------------------- escada de autonomia (Fase 8)
    def _autonomo(self, req: TaskRequest) -> bool:
        if self.escada is None:
            return False
        from app.core.autonomia import chave_de
        return self.escada.nivel(chave_de(req)) >= 1

    def _registrar_decisao(self, req: TaskRequest, aprovado: bool) -> None:
        """Conta aprovações seguidas e, no limiar, CRIA um pedido P2 para subir (nunca sobe sozinho)."""
        if self.escada is None:
            return
        from app.core.autonomia import NIVEIS, chave_de
        from app.core.contracts import TaskType
        agora_ = self.relogio()
        try:
            if req.task_type is TaskType.AUTONOMIA_SUBIR:
                if not aprovado:
                    self.escada.adiar(str(req.payload.get("chave", "")), agora_)
                return
            chave = chave_de(req)
            if not aprovado:
                self.escada.recusado(chave, agora_)
                return
            if self.escada.aprovado(chave, agora_):
                novo = self.estado.criar(
                    TaskType.AUTONOMIA_SUBIR,
                    {"chave": chave, "texto": f"Você aprovou {self.escada.limiar} vezes seguidas '{chave}' sem recusar. "
                                              f"Posso passar a fazer isso sem perguntar ({NIVEIS[1]})? "
                                              "Dá para voltar a qualquer momento com /autonomia baixar."},
                    origem="autonomia", quando=agora_, chave_idempotencia=f"autonomia:{chave}:{req.request_id}")
                self.escada.marcar_pedido(chave, novo.request_id)
        except Exception:  # noqa: BLE001 - a escada nunca atrapalha o pedido em si
            log.exception("escada de autonomia: falha ao registrar %s", req.request_id)

    def _ir(self, req: TaskRequest, para: Status, motivo: str = "", **campos) -> TaskRequest:
        return self.estado.salvar(req.transitar(para, self.relogio(), motivo, **campos))

    def _falhar(self, req: TaskRequest, code: str, mensagem: str) -> TaskRequest:
        return self._ir(req, Status.FAILED, code, error=ErrorInfo(code=code, message=mensagem))

    def _venceu(self, req: TaskRequest) -> bool:
        prazo = PRAZO_POR_ORIGEM_S.get(req.from_)
        return prazo is not None and (self.relogio() - req.created_at).total_seconds() > prazo

    def _falhar_tarde(self, req: TaskRequest) -> TaskRequest:
        return self._falhar(req, "chegou_tarde", "O pedido chegou tarde ao motor (ele estava desligado ou ocupado). "
                                                 "Nada foi mexido: faça de novo.")

    def passo(self, req: TaskRequest) -> Optional[TaskRequest]:
        """Um passo. None = nada a fazer agora (terminal, aguardando decisão ou é a vez do executor)."""
        st = req.status
        if st in TERMINAIS or st in _DO_EXECUTOR:
            return None
        if st is Status.RECEIVED:
            if self._venceu(req):
                return self._falhar_tarde(req)
            try:
                permissoes = conceder(req.task_type)
            except PermissaoErro as e:
                return self._falhar(req, "sem_regra_de_permissao", str(e))
            return self._ir(req, Status.CLASSIFIED, f"nível {nivel(req.task_type)}", permissions=permissoes)
        if st is Status.CLASSIFIED:
            n = nivel(req.task_type)
            if n is Nivel.P0:
                return self.executor.rodar(req)
            if n is Nivel.P1:
                return self._ir(req, Status.QUEUED, "P1: na fila")
            if self.p2_autoaprovado:
                motivo = self.freio(req) if self.freio is not None else None
                if motivo is None:
                    return self._ir(req, Status.QUEUED, MOTIVO_P2_AUTO)
                if self._autonomo(req) and req.from_ in ORIGENS_DO_DONO:  # você já liberou este caso antes
                    return self._ir(req, Status.QUEUED, MOTIVO_AUTONOMO)
                return self._ir(req, Status.PLANNED, f"{PREFIXO_FREIO}{motivo}"[:500])
            if self._autonomo(req):
                return self._ir(req, Status.QUEUED, MOTIVO_AUTONOMO)
            return self._ir(req, Status.PLANNED, "P2: precisa de aprovação")
        if st is Status.PLANNED:
            ultimo = req.history[-1].motivo if req.history else ""
            texto = (f"Preciso do seu OK: {ultimo.removeprefix(PREFIXO_FREIO)}." if ultimo.startswith(PREFIXO_FREIO)
                     else "Ação restrita (P2): precisa do seu OK.")
            self.aprovacoes.solicitar(req, texto, self.relogio(), tipo="p2")
            return self._ir(req, Status.AWAITING_APPROVAL, "aguardando aprovação")
        if st is Status.AWAITING_APPROVAL:
            return self._aprovacao(req)
        if st is Status.INTERRUPTED:
            return self.recuperacao.decidir(req)
        return None

    def _aprovacao(self, req: TaskRequest) -> Optional[TaskRequest]:
        situacao, pedido = self.aprovacoes.situacao(req, self.relogio())
        if situacao is Situacao.PENDENTE:
            return None
        if situacao is Situacao.APROVADO:
            ajuda = bool(pedido and pedido.get("tipo") == "ajuda")
            if ajuda:  # o usuário autorizou refazer o passo incerto
                self.estado.diario(req.request_id, self.relogio).descartar_incertos()
            depois = self._ir(req, Status.QUEUED, "aprovado")
            if not ajuda:
                self._registrar_decisao(req, True)
            return depois
        motivos = {Situacao.NEGADO: ("aprovacao_negada", "O usuário não aprovou."),
                   Situacao.EXPIRADO: ("aprovacao_expirada", "A aprovação venceu sem resposta."),
                   Situacao.ALTERADO: ("conteudo_alterado", "O conteúdo mudou depois do pedido de aprovação.")}
        code, msg = motivos[situacao]
        depois = self._falhar(req, code, msg)
        if situacao is Situacao.NEGADO or req.task_type.value == "autonomia_subir":
            self._registrar_decisao(req, False)  # recusa zera a contagem; subida vencida = adiada
        return depois

    # ---------------------------------------------------------------- Central de Atividades (F1)
    def _anotar(self, req: TaskRequest) -> None:
        """Pedido com dono que concluiu, falhou ou passou a esperar o OK vira uma linha na Central.
        Os passos internos (classificado, na fila…) não: só o que interessa a quem pediu. Nunca derruba o motor."""
        if not req.context.dono or not req.context.espaco:
            return
        if req.status in (Status.COMPLETED, Status.FAILED, Status.AWAITING_APPROVAL):
            for ouvinte in list(self.ao_mudar):
                try:
                    ouvinte(req)
                except Exception:  # noqa: BLE001 - um aviso com erro nunca atrapalha o pedido
                    log.exception("aviso de mudança do pedido %s falhou", req.request_id)
        if self.registros is None:
            return
        tipo = req.task_type.value
        if req.status is Status.COMPLETED:
            situacao, resumo = "ok", f"Concluído: {tipo}"
        elif req.status is Status.FAILED:
            motivo = req.error.message if req.error else "sem motivo"
            situacao, resumo = "falhou", f"Não deu certo ({tipo}): {motivo}"
        elif req.status is Status.AWAITING_APPROVAL:
            situacao, resumo = "andamento", f"Esperando o seu OK: {tipo}"
        else:
            return
        detalhes = {"status": req.status.value, "tentativas": req.attempts}
        if req.error is not None:
            detalhes["erro"] = req.error.code
        try:
            self.registros.operacao(req.request_id, req.context.dono, req.context.espaco, tipo, situacao, resumo,
                                    detalhes)
        except Exception:  # noqa: BLE001 - registro nunca atrapalha o pedido em si
            log.exception("Central de Atividades: falha ao anotar %s", req.request_id)

    def avancar(self, req: TaskRequest) -> TaskRequest:
        while True:
            depois = self.passo(req)
            if depois is None:
                return req
            if depois.status is not req.status:
                self._anotar(depois)
            req = depois

    def ciclo(self) -> bool:
        """Avança todos os pedidos e roda o próximo da fila. True = fez algo."""
        trabalhou = False
        for req in self.estado.listar(NAO_TERMINAIS):  # F1: o filtro vai para o banco (terminados já eram pulados)
            if req.status in TERMINAIS or req.status in _DO_EXECUTOR:
                continue
            if self.avancar(req) is not req:
                trabalhou = True
        prox = queue.proximo(self.estado)
        if prox is not None and prox.status is Status.QUEUED and self._venceu(prox):
            self._anotar(self._falhar_tarde(prox))  # ficou na fila atrás de algo longo: não roda tarde
            return True
        if prox is not None:
            feito = self.executor.rodar(prox)
            self._anotar(feito)
            trabalhou = True
            if (self.escada is not None and feito.status is Status.FAILED
                    and any(h.motivo == MOTIVO_AUTONOMO for h in feito.history)):
                from app.core.autonomia import chave_de
                self.escada.baixar(chave_de(feito), self.relogio(), f"execução autônoma falhou ({feito.request_id})")
        return trabalhou

    def tem_trabalho_automatico(self) -> bool:
        """Há algo que o motor ainda pode andar sozinho (sem esperar o usuário)?"""
        for req in self.estado.listar(NAO_TERMINAIS):
            if req.status in TERMINAIS or req.status is Status.AWAITING_APPROVAL:
                continue
            return True
        return False
