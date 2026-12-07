"""F6 na API v1: as entregas do Maestro (`GET /v1/pedidos/{request_id}/entregas`).

Cada arquivo entregue vira um link temporário (10 minutos) do Storage do Supabase. Só o dono do pedido vê:
o pedido é carregado com o dono do login, e o caminho do arquivo é conferido de novo pelo armazém de entregas.
"""
from __future__ import annotations

from pathlib import PurePosixPath

from fastapi import APIRouter, Depends

from app.api.modelos_nuvem import Entrega
from app.core.contracts import TaskType
from app.core.state_manager import EstadoErro
from app.maestro.entregas import EntregaErro

VALIDADE_S = 600


def rotas_maestro(entregas_de):
    """`entregas_de()`: devolve o ArmazemEntregas da equipe do Maestro (EntregasSupabase na nuvem)."""
    from app.api.nuvem import ApiErro, dono_logado

    def fabrica(ctx) -> APIRouter:
        r = APIRouter(prefix="/v1")

        @r.get("/pedidos/{request_id}/entregas", response_model=list[Entrega])
        def listar(request_id: str, dono: str = Depends(dono_logado)):
            try:
                req = ctx.armazem.estado.carregar(request_id, dono=dono)
            except EstadoErro as e:
                if "Banco indisponível" in str(e):
                    raise
                raise ApiErro(404, "nao_existe", "Esse pedido não existe.") from None
            if req.task_type is not TaskType.MAESTRO_EXECUTAR or not req.result:
                return []
            saida = []
            for caminho in req.result.get("entregas") or []:
                try:
                    link = entregas_de().link_temporario(dono, str(caminho), VALIDADE_S)
                except EntregaErro as e:
                    raise ApiErro(502, "entrega_indisponivel", str(e)[:200]) from None
                saida.append(Entrega(nome=PurePosixPath(str(caminho)).name, link=link))
            return saida

        return r

    return fabrica


__all__ = ["rotas_maestro"]
