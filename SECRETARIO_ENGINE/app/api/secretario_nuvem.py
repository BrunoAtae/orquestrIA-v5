"""F5: rotas do Secretário na API da nuvem (contrato: docs/api/CONTRATO.md, seção "Secretário (F5)").

- GET lê só as linhas do dono do login (nunca dono/espaço na resposta).
- Todo POST vira PEDIDO para o motor (nível, prova e Central, como a conversa). O app nunca grava direto.
- Item de outra pessoa responde igual a "não existe" (404).
- Exceções: `POST /v1/contas/linha` é só prévia (não grava); `PUT /v1/preferencias/avisos` grava direto (é ajuste
  do próprio usuário, como os aparelhos) e fica na auditoria.
- `POST /v1/fotos?finalidade=receita|boleto`: o corpo é a própria imagem (Content-Type image/jpeg, png, webp ou
  application/pdf). A imagem é lida na hora (Haiku via Gateway), NÃO é guardada, e vira o pedido `sec_foto_ler`.
"""
from __future__ import annotations

from datetime import time
from typing import Any, Literal, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.nuvem import ORIGEM, ApiErro, Ctx, dono_logado
from app.api.modelos_nuvem import PedidoCriado
from app.core.contracts import TaskType
from app.secretario.boleto import BoletoErro, ler_linha
from app.secretario.fotos import MAX_BYTES, FotoErro, ler_foto, payload_da_leitura
from app.secretario.payloads import validar
from app.secretario.tarefas_nuvem import fuso_do

TIPOS_AVISO = ("lembrete", "remedio", "conta", "aniversario")
PADRAO_PREFS = {"fuso": "America/Sao_Paulo", "silencio_inicio": "22:00", "silencio_fim": "06:00", "desligados": []}

# o que cada lista mostra (nada de dono/espaço)
CAMPOS = {
    "lembretes": ("id", "texto", "tipo", "quando", "repeticao", "ativo", "request_id"),
    "contas": ("id", "descricao", "centavos", "vencimento", "linha_digitavel", "paga", "request_id"),
    "compras": ("id", "texto", "secao", "situacao", "request_id"),
    "aniversarios": ("id", "nome", "dia", "mes", "ano", "request_id"),
    "notas": ("id", "assunto", "texto", "criado_em", "request_id"),
}


class _E(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Linha(_E):
    linha: str = Field(min_length=1, max_length=80)


class PrefsAvisos(_E):
    fuso: str = Field(min_length=1, max_length=60)
    silencio_inicio: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    silencio_fim: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    desligados: list[Literal["lembrete", "remedio", "conta", "aniversario"]] = Field(default_factory=list,
                                                                                    max_length=4)

    @field_validator("fuso")
    @classmethod
    def _fuso(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("fuso desconhecido") from None
        return v


class FotoLida(_E):
    request_id: str
    mensagem: str


def _hhmm(v: Any) -> str:
    return time.fromisoformat(str(v)).strftime("%H:%M")


def rotas_secretario(ctx: Ctx) -> APIRouter:
    r = APIRouter(prefix="/v1")
    cliente = lambda: ctx.armazem.cliente  # noqa: E731 - o armazém dos testes troca o cliente

    def _criar(tipo: TaskType, payload: dict, dono: str, chave: Optional[str]) -> PedidoCriado:
        try:
            limpo = validar(tipo, payload)
        except ValueError as e:
            raise ApiErro(400, "entrada_invalida", str(e)) from None
        ctx.conferir_limite(dono)
        idem = f"app_nuvem:{chave.strip()}" if chave and chave.strip() else None
        req = ctx.armazem.estado.criar(tipo, limpo, ORIGEM, ctx.relogio(), chave_idempotencia=idem, dono=dono,
                                       espaco=ctx.espaco_pessoal(dono))
        return PedidoCriado(request_id=req.request_id)

    def _listar(tabela: str, dono: str, filtros: dict, ordem: str) -> list[dict]:
        linhas = cliente().selecionar(tabela, {**filtros, "dono": dono}, ordem=ordem, limite=500)
        return [{k: x.get(k) for k in CAMPOS[tabela]} for x in linhas]

    def _meu_item(tabela: str, dono: str, id_: int, filtros: dict) -> None:
        if not cliente().selecionar(tabela, {**filtros, "id": id_, "dono": dono}, limite=1):
            raise ApiErro(404, "nao_existe", "Esse item não existe.")

    def _corpo(corpo: Optional[dict]) -> dict:
        if not isinstance(corpo, dict):
            raise ApiErro(400, "entrada_invalida", "O pedido veio com campos errados ou a mais.")
        return corpo

    Chave = Header(default=None, max_length=120, alias="Idempotency-Key")

    # ------------------------------------------------------------ listas
    @r.get("/lembretes")
    def lembretes(dono: str = Depends(dono_logado)):
        return _listar("lembretes", dono, {"ativo": True}, "quando.asc")

    @r.get("/contas")
    def contas(dono: str = Depends(dono_logado), pagas: bool = False):
        return _listar("contas", dono, {} if pagas else {"paga": False}, "vencimento.asc")

    @r.get("/compras")
    def compras(dono: str = Depends(dono_logado)):
        return _listar("compras", dono, {"situacao": "lista"}, "id.asc")

    @r.get("/aniversarios")
    def aniversarios(dono: str = Depends(dono_logado)):
        return _listar("aniversarios", dono, {}, "mes.asc")

    @r.get("/notas")
    def notas(dono: str = Depends(dono_logado)):
        return _listar("notas", dono, {}, "id.desc")

    # ------------------------------------------------------------ criar (vira pedido)
    for caminho, tipo in (("/lembretes", TaskType.SEC_LEMBRETE_CRIAR), ("/contas", TaskType.SEC_CONTA_CRIAR),
                          ("/compras", TaskType.SEC_COMPRAS_ADICIONAR), ("/aniversarios", TaskType.SEC_ANIVERSARIO_CRIAR),
                          ("/notas", TaskType.SEC_NOTA_ANOTAR), ("/fotos/confirmar", TaskType.SEC_FOTO_CONFIRMAR)):
        def criar(corpo: Optional[dict] = None, dono: str = Depends(dono_logado), chave: Optional[str] = Chave,
                  _tipo: TaskType = tipo):
            return _criar(_tipo, _corpo(corpo), dono, chave)
        r.add_api_route(caminho, criar, methods=["POST"], status_code=202, response_model=PedidoCriado)

    # ------------------------------------------------------------ ações num item (vira pedido)
    for caminho, tabela, filtros, tipo in (
            ("/lembretes/{id_}/parar", "lembretes", {"ativo": True}, TaskType.SEC_LEMBRETE_PARAR),
            ("/contas/{id_}/paga", "contas", {"paga": False}, TaskType.SEC_CONTA_PAGA),
            ("/compras/{id_}/comprei", "compras", {"situacao": "lista"}, TaskType.SEC_COMPRAS_COMPREI)):
        def agir(id_: int, dono: str = Depends(dono_logado), chave: Optional[str] = Chave, _tabela: str = tabela,
                 _filtros: dict = filtros, _tipo: TaskType = tipo):
            _meu_item(_tabela, dono, id_, _filtros)
            return _criar(_tipo, {"id": id_}, dono, chave)
        r.add_api_route(caminho, agir, methods=["POST"], status_code=202, response_model=PedidoCriado)

    # ------------------------------------------------------------ prévia da linha digitável (não grava)
    @r.post("/contas/linha")
    def previa(corpo: Linha, dono: str = Depends(dono_logado)):
        hoje = ctx.relogio().astimezone(fuso_do(cliente(), dono)).date()
        try:
            b = ler_linha(corpo.linha, hoje)
        except BoletoErro as e:
            raise ApiErro(400, "linha_invalida", str(e)) from None
        return {"linha_digitavel": "".join(c for c in corpo.linha if c.isdigit()), "centavos": b.centavos,
                "vencimento": b.vencimento.isoformat() if b.vencimento else None, "tipo": b.tipo}

    # ------------------------------------------------------------ preferências dos avisos (grava direto)
    @r.get("/preferencias/avisos")
    def prefs(dono: str = Depends(dono_logado)):
        linhas = cliente().selecionar("preferencias_avisos", {"dono": dono}, limite=1)
        if not linhas:
            return dict(PADRAO_PREFS)
        x = linhas[0]
        return {"fuso": x["fuso"], "silencio_inicio": _hhmm(x["silencio_inicio"]),
                "silencio_fim": _hhmm(x["silencio_fim"]), "desligados": list(x.get("desligados") or [])}

    @r.put("/preferencias/avisos")
    def mudar_prefs(corpo: PrefsAvisos, dono: str = Depends(dono_logado)):
        ctx.conferir_limite(dono)
        novo = corpo.model_dump()
        cliente().inserir("preferencias_avisos", {"dono": dono, **novo}, on_conflict="dono", mesclar=True)
        ctx.armazem.registros.auditoria(dono, ctx.espaco_pessoal(dono), f"usuario:{dono}", "preferencias_avisos",
                                        "avisos", novo)
        return novo

    # ------------------------------------------------------------ foto (receita ou boleto)
    @r.post("/fotos", status_code=202, response_model=FotoLida)
    async def foto(request: Request, finalidade: str, dono: str = Depends(dono_logado),
                   content_type: str = Header(default="", alias="Content-Type"),
                   content_length: Optional[int] = Header(default=None, alias="Content-Length")):
        if content_length is not None and content_length > MAX_BYTES:
            raise ApiErro(413, "foto_grande", "A foto passa de 5 MB. Tire outra mais leve.")
        partes, total = [], 0
        async for parte in request.stream():   # em partes: passou de 5 MB, para de ler (não enche a memória)
            total += len(parte)
            if total > MAX_BYTES:
                raise ApiErro(413, "foto_grande", "A foto passa de 5 MB. Tire outra mais leve.")
            partes.append(parte)
        imagem = b"".join(partes)
        gateway = _gateway(request)
        if gateway is None:
            raise ApiErro(503, "ia_indisponivel", "A leitura de fotos ainda não está ligada no servidor.")
        ctx.conferir_limite(dono)
        espaco = ctx.espaco_pessoal(dono)
        hoje = ctx.relogio().astimezone(fuso_do(cliente(), dono)).date()
        try:
            t = ler_foto(imagem, content_type.split(";")[0].strip().lower(), finalidade, dono, espaco, gateway, hoje)
        except FotoErro as e:
            raise ApiErro(400, "foto_invalida", str(e)) from None
        req = ctx.armazem.estado.criar(TaskType.SEC_FOTO_LER, validar(TaskType.SEC_FOTO_LER, payload_da_leitura(t)),
                                       ORIGEM, ctx.relogio(), dono=dono, espaco=espaco)
        return FotoLida(request_id=req.request_id, mensagem=t.mensagem)

    return r


def _gateway(request: Request):
    motor = getattr(request.app.state, "motor", None)
    for m in getattr(motor, "modulos", None) or []:
        if getattr(m, "nome", "") == "secretario_nuvem":
            return getattr(m.servicos, "gateway", None)
    return None


__all__ = ["rotas_secretario", "PADRAO_PREFS"]
