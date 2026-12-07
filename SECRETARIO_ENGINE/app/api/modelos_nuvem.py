"""F3: modelos da API v1 da nuvem (o contrato com o app; documento em docs/api/CONTRATO.md).

Todo modelo de ENTRADA tem `extra="forbid"`: campo a mais (ex.: `dono`) é recusado com 400. O dono vem só do login.
`exemplo(M)` devolve o JSON de exemplo de cada modelo (o mesmo do CONTRATO.md; a API simulada da F4 usa).
"""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Saida(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- entradas
class NovaMensagem(_Entrada):
    texto: str = Field(min_length=1, max_length=4000)


class Decisao(_Entrada):
    motivo: Optional[str] = Field(default=None, max_length=300)


class Dispositivo(_Entrada):
    token: str = Field(min_length=20, max_length=4096)


class NovoPC(_Entrada):
    nome: str = Field(min_length=1, max_length=60)


class PermissaoPC(_Entrada):
    permitido: bool


class ResultadoPC(_Entrada):
    ok: bool
    resumo: str = Field(min_length=1, max_length=500)
    detalhes: dict[str, Any] = Field(default_factory=dict)


class ConfigAdmin(_Entrada):
    maos_locais_todos: bool


# ---------------------------------------------------------------- saídas
class Vivo(_Saida):
    ok: bool
    versao: str


class Eu(_Saida):
    usuario_id: str
    espaco_pessoal: str
    admin: bool


class PedidoCriado(_Saida):
    request_id: str


class PedidoResumo(_Saida):
    request_id: str
    tipo: str
    status: str
    criado_em: str
    atualizado_em: str
    precisa_ok: bool
    motivo_ok: Optional[str] = None


class Passo(_Saida):
    em: str
    de: str
    para: str
    motivo: str


class PlanoMaestro(_Saida):
    """F6: o plano do Maestro, em linguagem simples (o detalhe técnico fica no servidor)."""
    resumo: str
    passos: list[str] = Field(default_factory=list)


class CotaPlano(_Saida):
    """F2/F6: quanto o plano deve usar da cota do mês, só em porcentagem."""
    custo_pct: int
    cabe: bool
    opcoes: list[str] = Field(default_factory=list)


class Entrega(_Saida):
    """F6: arquivo entregue pelo Maestro, com link temporário (10 minutos) do Storage do Supabase."""
    nome: str
    link: str


class PedidoDetalhe(_Saida):
    request_id: str
    tipo: str
    status: str
    criado_em: str
    atualizado_em: str
    precisa_ok: bool
    motivo_ok: Optional[str] = None
    resultado: Optional[str] = None   # em texto simples
    erro: Optional[str] = None
    historico: list[Passo] = Field(default_factory=list)
    plano: Optional[PlanoMaestro] = None   # só nos pedidos do Maestro
    cota: Optional[CotaPlano] = None


class Atividade(_Saida):
    id: int
    op_id: str
    tipo: str
    situacao: str
    resumo: str
    em: str


class AtividadeDetalhe(Atividade):
    detalhes: Optional[dict[str, Any]] = None


class PC(_Saida):
    pc_id: str
    nome: str
    permitido: bool
    habilitado: bool   # permitido E (admin OU chave geral ligada): só então recebe trabalho


class TrabalhoPC(_Saida):
    id: int
    request_id: Optional[str] = None
    tipo: str
    payload: dict[str, Any]


class Erro(_Saida):
    erro: str
    codigo: str


EXEMPLOS: dict[type, dict[str, Any]] = {
    NovaMensagem: {"texto": "me lembra de pagar a luz amanhã às 9h"},
    Decisao: {"motivo": "agora não"},
    Dispositivo: {"token": "fcm-token-de-exemplo-0123456789"},
    NovoPC: {"nome": "PC da sala"},
    PermissaoPC: {"permitido": True},
    ResultadoPC: {"ok": True, "resumo": "Abri o programa.", "detalhes": {"programa": "planilha"}},
    ConfigAdmin: {"maos_locais_todos": False},
    Vivo: {"ok": True, "versao": "3.x"},
    Eu: {"usuario_id": "0b6f3c1e-1111-4a2b-9c3d-00000000000a", "espaco_pessoal":
         "7c1e9a2b-2222-4a2b-9c3d-0000000000e1", "admin": False},
    PedidoCriado: {"request_id": "REQ-20261204-0001"},
    PedidoResumo: {"request_id": "REQ-20261204-0001", "tipo": "conversa", "status": "completed",
                   "criado_em": "2026-12-04T10:00:00-03:00", "atualizado_em": "2026-12-04T10:00:05-03:00",
                   "precisa_ok": False, "motivo_ok": None},
    Atividade: {"id": 42, "op_id": "REQ-20261204-0001", "tipo": "conversa", "situacao": "ok",
                "resumo": "Concluído: conversa", "em": "2026-12-04T13:00:05+00:00"},
    PC: {"pc_id": "3f1e9a2b-3333-4a2b-9c3d-0000000000c1", "nome": "PC da sala", "permitido": True,
         "habilitado": True},
    TrabalhoPC: {"id": 7, "request_id": "REQ-20261204-0003", "tipo": "abrir_app", "payload": {"app": "planilha"}},
    Erro: {"erro": "Esse pedido não existe.", "codigo": "nao_existe"},
}


def exemplo(modelo: type) -> dict[str, Any]:
    return dict(EXEMPLOS[modelo])
