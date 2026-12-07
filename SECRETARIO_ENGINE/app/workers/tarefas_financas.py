"""Tarefa das finanças pessoais (P-56, Fase 3). Mexe só em `07_SISTEMA_DADOS/financas.json` (só acrescenta).

| Tipo | Nível | Prova |
|---|---|---|
| financas_lancar | P1 | o lançamento deste pedido (ou da mesma notificação) está no arquivo, com o valor pedido |
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.financas.caderno import CadernoFinancas
from app.financas.notificacao import reais
from app.workers.executor import Contexto


class PayloadFinancas(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentido: Literal["saida", "entrada"]
    tipo: Literal["compra", "pix", "transferencia", "estorno", "deposito", "saque", "pagamento", "manual"]
    centavos: int = Field(gt=0, le=100_000_000_00)
    loja: str = Field(default="", max_length=60)
    banco: str = Field(default="", max_length=30)
    categoria: str = Field(min_length=1, max_length=40)
    origem: Literal["notificacao", "manual"]
    marca: str = Field(default="", pattern=r"^[0-9a-f]{0,32}$")
    quando: str = Field(default="", max_length=40)


class TarefaFinancasLancar:
    def __init__(self, caderno: CadernoFinancas):
        self.caderno = caderno

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadFinancas.model_validate(req.payload)
        quando = p.quando or ctx.relogio().isoformat(timespec="seconds")
        r, novo = self.caderno.lancar(quando=quando, sentido=p.sentido, tipo=p.tipo, centavos=p.centavos,
                                      loja=p.loja, banco=p.banco, categoria=p.categoria, origem=p.origem,
                                      marca=p.marca, request_id=req.request_id)
        sinal = "−" if r.sentido == "saida" else "+"
        onde = f" · {r.loja}" if r.loja else ""
        msg = f"{'Anotado' if novo else 'Já estava anotado'}: {sinal}{reais(r.centavos)}{onde} ({r.categoria})"
        resumo = self.caderno.resumo(r.mes)
        msg += f"\nGastos de {r.mes[5:7]}/{r.mes[:4]} até agora: {reais(resumo.saidas)}"
        return {"message": msg, "id": r.id, "centavos": r.centavos, "novo": novo}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        r = next((x for x in self.caderno.registros() if x.id == resultado["id"]), None)
        ok = r is not None and r.centavos == resultado["centavos"]
        return Evidence(verified=ok, verification_method="releitura_financas_json",
                        details={"arquivo": "07_SISTEMA_DADOS/financas.json", "id": resultado["id"]})


__all__ = ["TarefaFinancasLancar", "PayloadFinancas"]
