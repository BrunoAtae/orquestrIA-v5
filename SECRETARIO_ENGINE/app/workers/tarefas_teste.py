"""Tarefas de teste da Fase 2 (sem efeito fora da máquina).

- test_read (P0): conta os pedidos por estado.
- test_echo (P1) e test_approval (P2): acrescentam UMA linha "request_id|texto" num arquivo de trabalho
  em ~/.orquestria/trabalho/ e esperam `segundos` (para dar tempo de derrubar o programa no teste).
  A verificação lê o arquivo e exige exatamente uma linha deste pedido: duas linhas = efeito duplicado.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest, TaskType
from app.workers.executor import Contexto, ParadaPedida, Tarefa


class _PayloadEco(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str = Field(min_length=1, max_length=500)
    segundos: float = Field(default=0, ge=0, le=120)


class LeituraTeste:
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        return {"message": "contagem de pedidos", "contagem": ctx.estado.contagem()}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        ok = isinstance(resultado.get("contagem"), dict)
        return Evidence(verified=ok, verification_method="leitura_local")


class EcoTeste:
    def _arquivo(self, req: TaskRequest, ctx: Contexto) -> Path:
        return ctx.pasta_trabalho / f"{req.request_id}.txt"

    def _linhas(self, req: TaskRequest, ctx: Contexto) -> list[str]:
        arq = self._arquivo(req, ctx)
        if not arq.exists():
            return []
        return [l for l in arq.read_text(encoding="utf-8").splitlines() if l.startswith(req.request_id + "|")]

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = _PayloadEco.model_validate(req.payload)
        arq = self._arquivo(req, ctx)

        def escrever() -> dict[str, Any]:
            arq.parent.mkdir(parents=True, exist_ok=True)
            with open(arq, "a", encoding="utf-8") as f:
                f.write(f"{req.request_id}|{p.texto}\n")
            return {"arquivo": str(arq)}

        def ja_escrito():  # confere se a tentativa anterior chegou a escrever
            return {"arquivo": str(arq)} if self._linhas(req, ctx) else None

        ctx.diario.passo("escrever", escrever, verificar=ja_escrito)

        def esperar() -> dict[str, Any]:
            fim = time.monotonic() + p.segundos
            while time.monotonic() < fim:
                if ctx.deve_parar():
                    raise ParadaPedida("encerrando no meio da espera")
                time.sleep(min(0.1, max(0.0, fim - time.monotonic())))
            return {"esperou_s": p.segundos}

        ctx.diario.passo("esperar", esperar, verificar=lambda: None)  # esperar de novo é inofensivo
        return {"message": "eco gravado", "arquivo": str(arq), "texto": p.texto}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        p = _PayloadEco.model_validate(req.payload)
        linhas = self._linhas(req, ctx)
        ok = linhas == [f"{req.request_id}|{p.texto}"]
        return Evidence(verified=ok, verification_method="leitura_do_arquivo",
                        details={"arquivo": str(self._arquivo(req, ctx)), "linhas_deste_pedido": len(linhas)})


def tarefas_padrao() -> dict[TaskType, Tarefa]:
    eco = EcoTeste()
    return {TaskType.TEST_READ: LeituraTeste(), TaskType.TEST_ECHO: eco, TaskType.TEST_APPROVAL: eco}
