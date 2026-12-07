"""Executor: roda um pedido e prova o resultado.

P1/P2: QUEUED -> RUNNING -> VERIFYING -> COMPLETED (ou FAILED).  P0: -> RUNNING -> COMPLETED.
Sem evidência verificada, não conclui. Exceção vira FAILED com o erro (sem segredo).
Passo com efeito incerto (caiu no meio e não dá para conferir) vira INTERRUPTED: a recuperação pede ajuda.
Origem: rodador.py e rotinas/base.py da v2 (ideia de executor por tipo).
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

from pydantic import ValidationError

from app.core.contracts import ErrorInfo, Evidence, Status, TaskRequest, TaskType
from app.core.idempotency import DiarioDeEfeitos, EfeitoIncerto
from app.core.permissions import Nivel, nivel
from app.core.state_manager import Estado
from app.utils.logger import mascarar
from app.workers.recovery import MOTIVO_PARADA  # parada na mão: não conta como queda

log = logging.getLogger("secretario.executor")


class ParadaPedida(Exception):
    """O programa está encerrando (Ctrl+C, desligar); o passo não terminou. Vira INTERRUPTED."""


class Contexto:
    """O que um executor de tarefa pode usar."""

    def __init__(self, estado: Estado, pasta_trabalho: Path, relogio: Callable[[], datetime],
                 diario: DiarioDeEfeitos, deve_parar: Callable[[], bool]):
        self.estado = estado
        self.pasta_trabalho = pasta_trabalho
        self.relogio = relogio
        self.diario = diario
        self.deve_parar = deve_parar


class Tarefa(Protocol):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]: ...
    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence: ...


def motivo_legivel(e: ValidationError) -> str:
    """Erro de validação em português simples (sem o texto técnico do pydantic)."""
    msgs = []
    for err in e.errors()[:3]:
        m = str(err.get("msg", "")).removeprefix("Value error, ").strip()
        if err.get("type") == "missing":
            m = f"faltou o campo {'.'.join(str(x) for x in err.get('loc', ()))}"
        msgs.append(m)
    texto = "; ".join(x for x in msgs if x) or "o pedido veio incompleto"
    return texto[:1].upper() + texto[1:]


class Executor:
    def __init__(self, estado: Estado, pasta_trabalho: Path | str, relogio: Callable[[], datetime],
                 tarefas: dict[TaskType, Tarefa], deve_parar: Callable[[], bool] = lambda: False):
        self.estado = estado
        self.pasta_trabalho = Path(pasta_trabalho)
        self.relogio = relogio
        self.tarefas = tarefas
        self.deve_parar = deve_parar

    def _ir(self, req: TaskRequest, para: Status, motivo: str = "", **campos: Any) -> TaskRequest:
        return self.estado.salvar(req.transitar(para, self.relogio(), motivo, **campos))

    def _falhar(self, req: TaskRequest, code: str, mensagem: str) -> TaskRequest:
        erro = ErrorInfo(code=code, message=mascarar(mensagem)[:2000])
        return self._ir(req, Status.FAILED, code, error=erro)

    def rodar(self, req: TaskRequest) -> TaskRequest:
        """Recebe um pedido em QUEUED (ou CLASSIFIED, se P0) e o leva até um estado final ou INTERRUPTED."""
        req = self._ir(req, Status.RUNNING, f"tentativa {req.attempts + 1}")
        tarefa = self.tarefas.get(req.task_type)
        if tarefa is None:
            return self._falhar(req, "sem_executor",
                                f"Essa função não está ligada neste PC ({req.task_type.value}): nenhum módulo a atende.")
        diario = self.estado.diario(req.request_id, self.relogio)
        ctx = Contexto(self.estado, self.pasta_trabalho, self.relogio, diario, self.deve_parar)
        try:
            resultado = tarefa.executar(req, ctx)
        except EfeitoIncerto as e:
            return self._ir(req, Status.INTERRUPTED, str(e)[:500])
        except ParadaPedida as e:
            return self._ir(req, Status.INTERRUPTED, f"{MOTIVO_PARADA}: {e}"[:500])
        except KeyboardInterrupt:  # Ctrl+C no meio da tarefa: anota a parada e deixa o motor desligar
            self._ir(req, Status.INTERRUPTED, f"{MOTIVO_PARADA} (Ctrl+C)")
            raise
        except ValidationError as e:
            return self._falhar(req, "payload_invalido", motivo_legivel(e))
        except Exception as e:  # noqa: BLE001 - qualquer erro vira FAILED com o motivo
            log.exception("erro executando %s", req.request_id)
            codigo = getattr(e, "codigo", None)  # erros das integrações trazem um código próprio
            return self._falhar(req, codigo if isinstance(codigo, str) and codigo else type(e).__name__,
                                str(e) or type(e).__name__)

        if nivel(req.task_type) is not Nivel.P0:
            req = self._ir(req, Status.VERIFYING, "conferindo o resultado")
        try:
            prova = tarefa.verificar(req, resultado, ctx)
        except Exception as e:  # noqa: BLE001
            return self._falhar(req, "verificacao_erro", f"A verificação quebrou: {e}")
        if not prova.verified:
            return self._falhar(req, "verificacao_falhou",
                                f"O resultado não passou na verificação ({prova.verification_method}): "
                                f"{prova.details}")
        return self._ir(req, Status.COMPLETED, "verificado", result=resultado, evidence=prova)
