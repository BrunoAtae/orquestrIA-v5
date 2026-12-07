"""F3: a API da nuvem (v1), que o app (F4) usa. Contrato: docs/api/CONTRATO.md.

- O login do Supabase é conferido em TODA rota `/v1/` (`ConferidorLogin`). O dono vem só do login: nunca do corpo.
- Tudo o que muda alguma coisa vira PEDIDO para o motor (permissão, prova, registro), como na porta local.
- Erros sempre `{"erro": "<frase>", "codigo": "<slug>"}`, sem rastro técnico.
- Pedido ou atividade de outra pessoa responde igual a "não existe" (404).

As rotas de outras frentes entram por `rotas_extras` (funções que recebem o `Ctx` e devolvem um APIRouter).
As que ainda não chegaram respondem 501 `ainda_nao`.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterable, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import VERSAO
from app.api.login_nuvem import LoginErro, token_do_cabecalho
from app.api.modelos_nuvem import (Atividade, AtividadeDetalhe, CotaPlano, Decisao, Eu, NovaMensagem, Passo,
                                   PedidoCriado, PedidoDetalhe, PedidoResumo, PlanoMaestro)
from app.core.contracts import Status, TaskRequest, TaskType
from app.core.permissions import PermissaoErro, rodada
from app.core.state_manager import EstadoErro
from app.nuvem.postgrest import NuvemErro

log = logging.getLogger("secretario.api_nuvem")

ORIGEM = "app_nuvem"   # fora de ORIGENS_DO_DONO de propósito: P2 vindo do app sempre pede OK na tela
LIMITE_POR_MINUTO = 30
RESERVADAS = ("rotinas", "integracoes")   # o Secretário (F5) já chegou: app/api/secretario_nuvem.py


class ApiErro(Exception):
    def __init__(self, status: int, codigo: str, frase: str):
        super().__init__(frase)
        self.status, self.codigo, self.frase = status, codigo, frase


def _erro(status: int, codigo: str, frase: str) -> JSONResponse:
    return JSONResponse({"erro": frase, "codigo": codigo}, status_code=status)


@dataclass
class Ctx:
    """O que as rotas usam. Uma instância por app."""
    armazem: Any
    login: Any
    cfg: Any
    admin_id: str
    relogio: Callable[[], datetime]
    monotonic: Callable[[], float] = time.monotonic
    _espacos: dict = field(default_factory=dict)
    _janela: dict = field(default_factory=dict)
    _trava: threading.Lock = field(default_factory=threading.Lock)
    extras: dict = field(default_factory=dict)   # o que as rotas de cada parte guardam (ex.: "maos")
    acordar: Callable[[], None] = lambda: None   # acorda o laço do motor na hora (o servidor liga no LacoNuvem)

    # ------------------------------------------------------------ quem é
    def dono(self, request: Request) -> str:
        try:
            return self.login.usuario(token_do_cabecalho(request.headers.get("authorization")))
        except LoginErro as e:
            status = 503 if e.codigo == "login_indisponivel" else 401
            raise ApiErro(status, e.codigo, str(e)) from None

    def espaco_pessoal(self, dono: str) -> str:
        with self._trava:
            if dono in self._espacos:
                return self._espacos[dono]
        cliente = self.armazem.cliente
        try:
            membros = cliente.selecionar("membros", {"usuario": dono, "papel": "dono"})
            ids = [m["espaco"] for m in membros]
            pessoais = cliente.selecionar("espacos", {"id": ("in", ids), "tipo": "pessoal"}, limite=1) if ids else []
        except NuvemErro:
            raise ApiErro(503, "banco_indisponivel", "O banco não respondeu. Tente de novo em instantes.") from None
        if not pessoais:
            raise ApiErro(503, "banco_indisponivel", "Sua conta ainda não tem espaço pessoal. "
                                                    "Avise o administrador (rodar o 010_corpo.sql).")
        with self._trava:
            self._espacos[dono] = pessoais[0]["id"]
        return pessoais[0]["id"]

    def admin(self, dono: str) -> bool:
        return bool(self.admin_id) and dono == self.admin_id

    # ------------------------------------------------------------ limite por minuto
    def conferir_limite(self, dono: str, limite: int = LIMITE_POR_MINUTO) -> None:
        agora = self.relogio().timestamp()
        with self._trava:
            fila = self._janela.setdefault(dono, deque())
            while fila and agora - fila[0] >= 60:
                fila.popleft()
            if len(fila) >= limite:
                raise ApiErro(429, "devagar", "Muitos pedidos em pouco tempo. Espere um minuto.")
            fila.append(agora)


def dono_logado(request: Request) -> str:
    return request.app.state.ctx.dono(request)


def ctx_de(request: Request) -> Ctx:
    return request.app.state.ctx


# ---------------------------------------------------------------- conversões
def resultado_texto(req: TaskRequest) -> Optional[str]:
    r = req.result or {}
    for chave in ("resposta", "message", "texto", "mensagem"):
        if isinstance(r.get(chave), str) and r[chave].strip():
            return r[chave][:4000]
    return None


def _motivo_ok(ctx: Ctx, req: TaskRequest) -> Optional[str]:
    if req.status is not Status.AWAITING_APPROVAL:
        return None
    try:
        pedido = ctx.armazem.aprovacoes.pedido_atual(req.request_id, rodada(req))
    except (EstadoErro, PermissaoErro):
        return None
    return str(pedido.get("motivo"))[:300] if pedido else None


def resumo_de(ctx: Ctx, req: TaskRequest) -> PedidoResumo:
    return PedidoResumo(request_id=req.request_id, tipo=req.task_type.value, status=req.status.value,
                        criado_em=req.created_at.isoformat(), atualizado_em=req.updated_at.isoformat(),
                        precisa_ok=req.status is Status.AWAITING_APPROVAL, motivo_ok=_motivo_ok(ctx, req))


def plano_e_cota(req: TaskRequest) -> tuple[Optional[PlanoMaestro], Optional[CotaPlano]]:
    """F6: o plano do Maestro e a % da cota. No plano pronto, vêm do resultado; no pedido de execução (o que espera
    o seu OK), vêm do próprio pedido. Formato estranho → nada (a tela mostra só o texto)."""
    try:
        if req.task_type is TaskType.MAESTRO_PLANEJAR and req.result:
            plano, cota = req.result.get("plano"), req.result.get("cota")
            return (PlanoMaestro.model_validate(plano) if plano else None,
                    CotaPlano.model_validate(cota) if cota else None)
        if req.task_type is TaskType.MAESTRO_EXECUTAR:
            p = req.payload or {}
            bruto = p.get("plano") or {}
            passos = [str(x.get("briefing", "")).splitlines()[0][:160] for x in bruto.get("partes", [])
                      if str(x.get("briefing", "")).strip()]
            plano = PlanoMaestro(resumo=str(bruto.get("resumo", ""))[:500], passos=passos) if bruto else None
            cota = CotaPlano(custo_pct=int(p["custo_pct"]), cabe=True) if "custo_pct" in p else None
            return plano, cota
    except Exception:  # noqa: BLE001
        log.warning("plano/cota com formato estranho em %s", req.request_id)
    return None, None


def detalhe_de(ctx: Ctx, req: TaskRequest) -> PedidoDetalhe:
    base = resumo_de(ctx, req).model_dump()
    plano, cota = plano_e_cota(req)
    return PedidoDetalhe(**base, resultado=resultado_texto(req), plano=plano, cota=cota,
                         erro=req.error.message if req.error else None,
                         historico=[Passo(em=h.at.isoformat(), de=h.de.value, para=h.para.value, motivo=h.motivo)
                                    for h in req.history])


def _atividade(linha: dict, com_detalhes: bool = False):
    dados = {k: linha[k] for k in ("id", "op_id", "tipo", "situacao", "resumo")}
    dados["em"] = str(linha.get("em", ""))
    if com_detalhes:
        return AtividadeDetalhe(**dados, detalhes=linha.get("detalhes"))
    return Atividade(**dados)


# ---------------------------------------------------------------- rotas principais
def rotas_principais(ctx: Ctx) -> APIRouter:
    r = APIRouter(prefix="/v1")

    @r.get("/eu", response_model=Eu)
    def eu(dono: str = Depends(dono_logado)):
        return Eu(usuario_id=dono, espaco_pessoal=ctx.espaco_pessoal(dono), admin=ctx.admin(dono))

    @r.post("/mensagens", status_code=202, response_model=PedidoCriado)
    def mensagens(corpo: NovaMensagem, dono: str = Depends(dono_logado),
                  idempotency_key: Optional[str] = Header(default=None, max_length=120)):
        espaco = ctx.espaco_pessoal(dono)
        ctx.conferir_limite(dono)
        chave = f"app_nuvem:{idempotency_key.strip()}" if idempotency_key and idempotency_key.strip() else None
        req = ctx.armazem.estado.criar(TaskType.CONVERSA_NUVEM, {"texto": corpo.texto}, ORIGEM, ctx.relogio(),
                                       chave_idempotencia=chave, dono=dono, espaco=espaco)
        ctx.acordar()  # o motor começa já, sem esperar a próxima volta
        return PedidoCriado(request_id=req.request_id)

    @r.get("/pedidos", response_model=list[PedidoResumo])
    def pedidos(dono: str = Depends(dono_logado), status: Optional[Status] = None, limite: int = 50):
        limite = max(1, min(int(limite), 100))
        lista = ctx.armazem.estado.listar({status} if status else None, dono=dono)
        lista.sort(key=lambda x: (x.created_at, x.request_id), reverse=True)
        return [resumo_de(ctx, x) for x in lista[:limite]]

    def _meu(rid: str, dono: str) -> TaskRequest:
        try:
            return ctx.armazem.estado.carregar(rid, dono=dono)
        except EstadoErro as e:
            if "Banco indisponível" in str(e):
                raise
            raise ApiErro(404, "nao_existe", "Esse pedido não existe.") from None

    @r.get("/pedidos/{request_id}", response_model=PedidoDetalhe)
    def pedido(request_id: str, dono: str = Depends(dono_logado)):
        return detalhe_de(ctx, _meu(request_id, dono))

    def _decidir(request_id: str, dono: str, aprovado: bool) -> PedidoResumo:
        req = _meu(request_id, dono)
        if req.status is not Status.AWAITING_APPROVAL:
            raise ApiErro(409, "ja_decidido", "Esse pedido não está esperando o seu OK.")
        try:
            ctx.armazem.aprovacoes.decidir(req, aprovado=aprovado, por=dono, agora=ctx.relogio())
        except PermissaoErro as e:
            raise ApiErro(409, "ja_decidido", str(e)[:300]) from None
        ctx.acordar()
        return resumo_de(ctx, req)

    @r.post("/pedidos/{request_id}/aprovar", response_model=PedidoResumo)
    def aprovar(request_id: str, corpo: Decisao, dono: str = Depends(dono_logado)):
        return _decidir(request_id, dono, True)

    @r.post("/pedidos/{request_id}/recusar", response_model=PedidoResumo)
    def recusar(request_id: str, corpo: Decisao, dono: str = Depends(dono_logado)):
        return _decidir(request_id, dono, False)

    @r.get("/atividades", response_model=list[Atividade])
    def atividades(dono: str = Depends(dono_logado), limite: int = 50, antes_de_id: Optional[int] = None):
        try:
            linhas = ctx.armazem.registros.atividades(dono, max(1, min(int(limite), 100)), antes_de_id)
        except NuvemErro:
            raise ApiErro(503, "banco_indisponivel", "O banco não respondeu. Tente de novo em instantes.") from None
        return [_atividade(x) for x in linhas]

    @r.get("/atividades/{id_}/detalhes", response_model=AtividadeDetalhe)
    def atividade(id_: int, dono: str = Depends(dono_logado)):
        try:
            linha = ctx.armazem.registros.atividade(dono, id_)
        except NuvemErro:
            raise ApiErro(503, "banco_indisponivel", "O banco não respondeu. Tente de novo em instantes.") from None
        if not linha:
            raise ApiErro(404, "nao_existe", "Essa atividade não existe.")
        return _atividade(linha, com_detalhes=True)

    return r


def _reservadas(app: FastAPI) -> None:
    for nome in RESERVADAS:
        for caminho in (f"/v1/{nome}", f"/v1/{nome}/{{resto:path}}"):
            @app.api_route(caminho, methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
            def ainda_nao(request: Request, _nome: str = nome):
                ctx_de(request).dono(request)  # mesmo reservada, sem login não responde nada
                return _erro(501, "ainda_nao", "Essa parte ainda não chegou ao servidor.")


# ---------------------------------------------------------------- montagem
ROTAS_PADRAO: list[Callable[[Ctx], APIRouter]] = [rotas_principais]


def criar_app_nuvem(armazem, login, cfg, *, admin_id: str = "", relogio: Optional[Callable[[], datetime]] = None,
                    rotas_extras: Iterable[Callable[[Ctx], APIRouter]] = ()) -> FastAPI:
    from app.utils.time import agora
    relogio = relogio or (lambda: agora(cfg.fuso))
    app = FastAPI(title="OrquestrIA nuvem", version=VERSAO, docs_url=None, redoc_url=None, openapi_url=None)
    ctx = Ctx(armazem=armazem, login=login, cfg=cfg, admin_id=(admin_id or "").strip().lower(), relogio=relogio)
    app.state.ctx = ctx

    @app.exception_handler(ApiErro)
    def _api_erro(_req, e: ApiErro):
        return _erro(e.status, e.codigo, e.frase)

    @app.exception_handler(RequestValidationError)
    def _invalida(_req, e: RequestValidationError):
        return _erro(400, "entrada_invalida", "O pedido veio com campos errados ou a mais.")

    @app.exception_handler(EstadoErro)
    def _estado(_req, e: EstadoErro):
        if "Banco indisponível" in str(e):
            return _erro(503, "banco_indisponivel", "O banco não respondeu. Tente de novo em instantes.")
        return _erro(409, "conflito", str(e)[:300])

    @app.exception_handler(NuvemErro)
    def _nuvem(_req, e: NuvemErro):
        return _erro(503, "banco_indisponivel", "O banco não respondeu. Tente de novo em instantes.")

    @app.exception_handler(Exception)
    def _qualquer(_req, e: Exception):
        log.exception("erro na API da nuvem")
        return _erro(500, "erro_interno", "Algo deu errado do nosso lado. Tente de novo.")

    @app.get("/vivo")
    def vivo():
        return {"ok": True, "versao": VERSAO}

    from app.api.avisos_nuvem import rotas_dispositivos  # aqui dentro: esses módulos importam este
    from app.api.maos_nuvem import rotas_maos
    from app.api.secretario_nuvem import rotas_secretario
    for fabrica in [*ROTAS_PADRAO, rotas_dispositivos, rotas_maos, rotas_secretario, *rotas_extras]:
        app.include_router(fabrica(ctx))
    _reservadas(app)
    return app
