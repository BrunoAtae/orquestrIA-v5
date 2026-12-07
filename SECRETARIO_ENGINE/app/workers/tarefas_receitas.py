"""Tarefas do livro de receitas (Fase 6 do ROTEIRO_APP, 02/12/2026).

| Tipo | Nível | Prova |
|---|---|---|
| receita_aprovar | P2 (SEMPRE pede ✅, `motivo_do_freio`) | a receita está aprovada com o mesmo resumo dos passos que você viu |
| receita_mudar | P1 (arquivar; nada é apagado) | a receita está arquivada |
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.receitas.livro import LivroReceitas
from app.workers.executor import Contexto


class PayloadAprovar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(ge=1)
    hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    texto: str = Field(max_length=3000)  # o que você leu antes do ✅


class PayloadMudar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(ge=1)
    acao: Literal["arquivar"]


class TarefaReceitaAprovar:
    def __init__(self, livro: LivroReceitas):
        self.livro = livro

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadAprovar.model_validate(req.payload)
        r = self.livro.aprovar(p.id, p.hash, req.request_id, ctx.relogio())
        troca = f" Ela substitui a receita {r.substitui}." if r.substitui else ""
        return {"message": f"📒 Receita {r.id} aprovada.{troca} Num pedido parecido, eu ofereço reaproveitar.",
                "id": r.id, "hash": r.hash}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        r = self.livro.receita(resultado["id"])
        ok = r is not None and r.situacao == "aprovada" and r.hash == req.payload.get("hash")
        return Evidence(verified=ok, verification_method="releitura_receitas_json",
                        details={"arquivo": "07_SISTEMA_DADOS/receitas.json", "id": resultado["id"]})


class TarefaReceitaMudar:
    def __init__(self, livro: LivroReceitas):
        self.livro = livro

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadMudar.model_validate(req.payload)
        r = self.livro.arquivar(p.id)
        return {"message": f"📦 Receita {r.id} arquivada (não é oferecida; nada foi apagado).", "id": r.id}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        r = self.livro.receita(resultado["id"])
        return Evidence(verified=r is not None and r.situacao == "arquivada",
                        verification_method="releitura_receitas_json", details={"id": resultado["id"]})


__all__ = ["TarefaReceitaAprovar", "TarefaReceitaMudar", "PayloadAprovar", "PayloadMudar"]
