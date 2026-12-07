"""Tarefas das metas (P-56, Fase 2). Mexem só em `07_SISTEMA_DADOS/metas.json`; nada é apagado.

| Tipo | Nível | Prova |
|---|---|---|
| meta_criar | P1 | a meta criada por este pedido está no arquivo, com o nome pedido |
| meta_avancar | P1 | o avanço com o número deste pedido está na meta, com o valor pedido |
| meta_mudar | P1 | a meta está na situação pedida e a mudança tem o número deste pedido |

Nome, unidade e nota passam pelo filtro de segredo (o arquivo fica no Drive).
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.metas.caderno import (CONCLUIDA, MAX_NOTA, MAX_TITULO, MAX_UNIDADE, CadernoMetas, MetaErro, dec,
                               linha_meta, num_txt)
from app.workers.executor import Contexto
from app.workers.tarefas_jarvis import _RE_SEGREDO, SegredoRecusado

ARQUIVO = "07_SISTEMA_DADOS/metas.json"


class PayloadMetaCriar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str = Field(min_length=1, max_length=MAX_TITULO)
    alvo: Optional[float] = Field(default=None, gt=0, le=1_000_000_000)
    unidade: str = Field(default="", max_length=MAX_UNIDADE)
    prazo: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")


class PayloadMetaAvancar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(ge=1)
    valor: float = Field(ge=-1_000_000_000, le=1_000_000_000)
    nota: str = Field(default="", max_length=MAX_NOTA)


class PayloadMetaMudar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int = Field(ge=1)
    situacao: Literal["ativa", "concluida", "arquivada"]


def _sem_segredo(*textos: str) -> None:
    for t in textos:
        achado = _RE_SEGREDO.search(t or "")
        if achado:
            raise SegredoRecusado(f"O texto tem a palavra \"{achado.group(0)}\" e pode ser senha ou código: segredo "
                                  "não entra nas metas (elas ficam no Drive). Nada foi gravado.")


class _Base:
    def __init__(self, caderno: CadernoMetas, hoje: Callable[[], date]):
        self.caderno, self.hoje = caderno, hoje


class TarefaMetaCriar(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadMetaCriar.model_validate(req.payload)
        _sem_segredo(p.titulo, p.unidade)
        m = self.caderno.criar(p.titulo, p.alvo, p.unidade, p.prazo, req.request_id, ctx.relogio())
        dica = (f"Para somar: /meta {m.id} +1" if m.tem_alvo else f"Quando terminar: /meta {m.id} feita")
        return {"message": f"🎯 Meta criada: {linha_meta(m, self.hoje())}\n{dica}", "id": m.id, "titulo": m.titulo}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        m = self.caderno.criada_pelo_pedido(req.request_id)
        ok = m is not None and m.id == resultado["id"] and m.titulo == resultado["titulo"]
        return Evidence(verified=ok, verification_method="releitura_metas_json",
                        details={"arquivo": ARQUIVO, "id": resultado["id"]})


class TarefaMetaAvancar(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadMetaAvancar.model_validate(req.payload)
        _sem_segredo(p.nota)
        m = self.caderno.avancar(p.id, p.valor, p.nota, req.request_id, ctx.relogio())
        v = dec(p.valor)
        sinal = "+" if v > 0 else "−"
        extra = f"\n🎉 Meta atingida! Para encerrar: /meta {m.id} feita" if m.atingida else ""
        return {"message": f"Anotado {sinal}{num_txt(abs(v))} na meta {linha_meta(m, self.hoje())}{extra}",
                "id": m.id, "valor": float(v)}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        m = self.caderno.meta(resultado["id"])
        a = None if m is None else next((x for x in m.avancos if x.req == req.request_id), None)
        ok = a is not None and dec(a.valor) == dec(resultado["valor"])
        return Evidence(verified=ok, verification_method="releitura_metas_json",
                        details={"arquivo": ARQUIVO, "id": resultado["id"]})


class TarefaMetaMudar(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadMetaMudar.model_validate(req.payload)
        m = self.caderno.mudar(p.id, p.situacao, req.request_id, ctx.relogio())
        frase = {"ativa": "↩️ Meta reaberta", "concluida": "✅ Meta concluída",
                 "arquivada": "🗄️ Meta arquivada"}[p.situacao]
        volta = "" if p.situacao == "ativa" else f"\nPara desfazer: /meta {m.id} reabrir"
        parabens = " Parabéns!" if p.situacao == CONCLUIDA else ""
        return {"message": f"{frase}:{parabens} {linha_meta(m, self.hoje())}{volta}", "id": m.id,
                "situacao": p.situacao}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        m = self.caderno.meta(resultado["id"])
        ok = (m is not None and m.situacao == resultado["situacao"]
              and any(x.get("req") == req.request_id for x in m.mudancas))
        return Evidence(verified=ok, verification_method="releitura_metas_json",
                        details={"arquivo": ARQUIVO, "id": resultado["id"]})


__all__ = ["TarefaMetaCriar", "TarefaMetaAvancar", "TarefaMetaMudar", "PayloadMetaCriar", "PayloadMetaAvancar",
           "PayloadMetaMudar", "MetaErro"]
