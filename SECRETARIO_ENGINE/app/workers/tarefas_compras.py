"""Tarefas da lista de compras. Todas mexem só em `07_SISTEMA_DADOS/compras.json`.

| Tipo | Nível | Prova |
|---|---|---|
| compras_adicionar | P1 | os itens novos deste pedido estão no arquivo (o que já estava na lista não duplica) |
| compras_comprei | P1 | os itens estão 'feita' (no carrinho), marcados por este pedido |
| compras_tirar | P1 | os itens estão 'cancelada' (fora da lista, ainda no arquivo), marcados por este pedido |

Item não achado ou ambíguo: o pedido falha SEM mexer em nada e a mensagem diz o que está na lista.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.contracts import Evidence, TaskRequest
from app.lista.compras import texto_compras
from app.lista.lista_dia import ABERTA, CANCELADA, FEITA, ListaDia, ListaErro, normalizar
from app.workers.executor import Contexto


class PayloadComprasAdicionar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    itens: list[str] = Field(min_length=1, max_length=30)

    @field_validator("itens")
    @classmethod
    def _textos(cls, v: list[str]) -> list[str]:
        limpos = [" ".join(t.split())[:120] for t in v if t and t.strip()]
        if not limpos:
            raise ValueError("nenhum item com texto")
        return limpos


class PayloadComprasBuscas(BaseModel):
    model_config = ConfigDict(extra="forbid")
    buscas: list[str] = Field(default_factory=list, max_length=30)
    ids: list[int] = Field(default_factory=list, max_length=30)  # botão 🧺 do Telegram (P-55 etapa 5)
    tudo: bool = False

    @model_validator(mode="after")
    def _algo(self):
        if not self.tudo and not self.ids and not [b for b in self.buscas if b.strip()]:
            raise ValueError("diga quais itens")
        return self


class _Base:
    def __init__(self, compras: ListaDia, hoje: Callable[[], date]):
        self.compras, self.hoje = compras, hoje

    def _ja(self, request_id: str, status: str) -> list:
        return [i for i in self.compras.itens() if i.ultimo_req == request_id and i.status == status]

    def _alvos(self, buscas: list[str], ids: list[int] = ()) -> list[int]:
        alvos: dict[int, object] = {}
        for n in ids:  # pelo número (botão): já comprado ou tirado explica e não mexe em nada
            item = self.compras.item(n)
            if item is None or item.status != ABERTA:
                nome = f"\"{item.texto}\"" if item is not None else "Esse item"
                raise ListaErro(f"{nome} já não está na lista de compras (já foi comprado ou tirado).")
            alvos[item.id] = item
        for b in buscas:  # resolve TODAS antes de mexer: uma ambígua = nada muda
            item = self.compras.achar_um(b)
            alvos[item.id] = item
        return list(alvos)


class TarefaComprasAdicionar(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadComprasAdicionar.model_validate(req.payload)
        novos = self.compras.do_pedido(req.request_id)
        repetidos: list[str] = []
        if not novos:
            na_lista = {normalizar(i.texto) for i in self.compras.abertos()}
            faltam = []
            for t in p.itens:
                if normalizar(t) in na_lista:
                    repetidos.append(t)
                else:
                    na_lista.add(normalizar(t))
                    faltam.append(t)
            if faltam:
                novos = self.compras.adicionar(faltam, self.hoje(), req.request_id, ctx.relogio())
        partes = []
        if novos:
            partes.append("🛒 Pus na lista de compras: " + ", ".join(i.texto for i in novos))
        if repetidos:
            partes.append("Já estava na lista: " + ", ".join(repetidos))
        return {"message": ". ".join(partes) + f". Agora são {len(self.compras.abertos())} itens.",
                "ids": [i.id for i in novos], "repetidos": repetidos}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        achados = self.compras.do_pedido(req.request_id)
        ok = (len(achados) == len(resultado["ids"]) and all(i.status == ABERTA for i in achados)
              and (achados or resultado.get("repetidos")))
        return Evidence(verified=bool(ok), verification_method="leitura_lista_compras",
                        details={"ids": [i.id for i in achados]})


class TarefaComprasComprei(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadComprasBuscas.model_validate(req.payload)
        feitos = self._ja(req.request_id, FEITA)
        if not feitos:
            ids = [i.id for i in self.compras.abertos()] if p.tudo else self._alvos(p.buscas, p.ids)
            if not ids:
                return {"message": "A lista de compras já estava vazia. 🙂", "ids": []}
            feitos = [self.compras.concluir(i, req.request_id, ctx.relogio()) for i in ids]
        restam = len(self.compras.abertos())
        fim = "Lista de compras zerada! 🎉" if restam == 0 else f"Faltam {restam} na lista de compras."
        return {"message": "🧺 No carrinho: " + ", ".join(i.texto for i in feitos) + f". {fim}",
                "ids": [i.id for i in feitos]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        itens = [self.compras.item(i) for i in resultado["ids"]]
        ok = all(i is not None and i.status == FEITA and i.ultimo_req == req.request_id for i in itens)
        return Evidence(verified=ok, verification_method="leitura_lista_compras", details={"ids": resultado["ids"]})


class TarefaComprasTirar(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadComprasBuscas.model_validate(req.payload)
        if p.tudo:
            raise ListaErro("Para não apagar sem querer, diga quais itens tirar da lista de compras.")
        tirados = self._ja(req.request_id, CANCELADA)
        if not tirados:
            tirados = [self.compras.apagar(i, req.request_id) for i in self._alvos(p.buscas, p.ids)]
        return {"message": "Tirei da lista de compras: " + ", ".join(i.texto for i in tirados)
                           + f". Faltam {len(self.compras.abertos())}.", "ids": [i.id for i in tirados]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        itens = [self.compras.item(i) for i in resultado["ids"]]
        ok = bool(itens) and all(i is not None and i.status == CANCELADA and i.ultimo_req == req.request_id
                                 for i in itens)
        return Evidence(verified=ok, verification_method="leitura_lista_compras", details={"ids": resultado["ids"]})


def tarefas_compras(compras: ListaDia, hoje: Callable[[], date]) -> dict:
    from app.core.contracts import TaskType as T
    return {T.COMPRAS_ADICIONAR: TarefaComprasAdicionar(compras, hoje),
            T.COMPRAS_COMPREI: TarefaComprasComprei(compras, hoje),
            T.COMPRAS_TIRAR: TarefaComprasTirar(compras, hoje)}


__all__ = ["tarefas_compras", "texto_compras"]
