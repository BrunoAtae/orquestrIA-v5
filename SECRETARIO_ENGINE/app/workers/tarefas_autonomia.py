"""Executores da escada de autonomia (Fase 8). Rodam no laço principal (o único que grava autonomia.json)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.autonomia import NIVEIS, Escada
from app.core.contracts import Evidence, TaskRequest
from app.workers.executor import Contexto


class _PayloadChave(BaseModel):
    model_config = ConfigDict(extra="ignore")
    chave: str = Field(min_length=1, max_length=300)


class TarefaSubir:
    """Só chega aqui depois da SUA aprovação (o tipo é P2)."""

    def __init__(self, escada: Escada):
        self.escada = escada

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = _PayloadChave.model_validate(req.payload)
        if not self.escada.promovivel(p.chave):
            raise ValueError(f"'{p.chave}' não pode ter autonomia (trava fixa).")
        n = self.escada.nivel(p.chave)
        if n < 1:
            n = self.escada.subir(p.chave, ctx.relogio(), por="dono")
        return {"message": f"Autonomia de {p.chave}: nível {n} ({NIVEIS[n]}). Para voltar: /autonomia baixar {p.chave}",
                "chave": p.chave, "nivel": n}

    def verificar(self, req, resultado, ctx) -> Evidence:
        ok = self.escada.nivel(resultado["chave"]) == resultado["nivel"] >= 1
        return Evidence(verified=ok, verification_method="leitura_autonomia_json")


class TarefaBaixar:
    def __init__(self, escada: Escada):
        self.escada = escada

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = _PayloadChave.model_validate(req.payload)
        self.escada.baixar(p.chave, ctx.relogio(), "pedido do dono")
        return {"message": f"Autonomia de {p.chave}: voltou para 'pergunta sempre'.", "chave": p.chave}

    def verificar(self, req, resultado, ctx) -> Evidence:
        return Evidence(verified=self.escada.nivel(resultado["chave"]) == 0, verification_method="leitura_autonomia_json")
