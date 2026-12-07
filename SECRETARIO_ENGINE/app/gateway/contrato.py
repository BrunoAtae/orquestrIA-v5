"""Contrato do Gateway (F2, Tarefa 1): os tipos que a F5, a F6 e a F7 usam para falar com a IA.

Plano: `planning/frentes/F2_GATEWAY.md`. Regras de fundo: `planning/06_GATEWAY_E_CUSTO.md`.
- `secretario` não gasta cota (só a trava invisível anti-abuso); os três `maestro_*` gastam a cota mensal.
- Toda frase de erro já sai em português, sem segredo, pronta para o usuário.
"""
from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

Papel = Literal["secretario", "maestro_planejador", "maestro_executor", "maestro_revisor"]
PAPEIS: frozenset[str] = frozenset({"secretario", "maestro_planejador", "maestro_executor", "maestro_revisor"})
PAPEIS_MAESTRO: frozenset[str] = frozenset({"maestro_planejador", "maestro_executor", "maestro_revisor"})
PAPEIS_SEM_COTA: frozenset[str] = frozenset({"secretario"})

TipoMime = Literal["image/jpeg", "image/png", "image/webp", "application/pdf"]
LIMITE_IMAGEM = 5 * 1024 * 1024  # 5 MB, o mesmo limite da F5 (foto de receita e de boleto)
LIMITE_IMAGENS_POR_PEDIDO = 5
LIMITE_TEXTO = 200_000

NomeTomada = Literal["claude_code", "api_anthropic", "falsa"]

_RE_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def eh_uuid(valor: object) -> bool:
    return isinstance(valor, str) and bool(_RE_UUID.match(valor))


class Imagem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tipo_mime: TipoMime
    dados: bytes

    @field_validator("dados")
    @classmethod
    def _tamanho(cls, v: bytes) -> bytes:
        if not v:
            raise ValueError("imagem vazia")
        if len(v) > LIMITE_IMAGEM:
            raise ValueError("imagem maior que 5 MB")
        return v


class PedidoIA(BaseModel):
    """O que quem chama manda. Nunca leva chave, senha nem token."""
    model_config = ConfigDict(extra="forbid")
    papel: Papel
    dono: str
    espaco: str
    op_id: str = Field(min_length=1, max_length=120)
    texto: str = Field(min_length=1, max_length=LIMITE_TEXTO)
    sistema: Optional[str] = Field(default=None, max_length=50_000)
    imagens: list[Imagem] = Field(default_factory=list, max_length=LIMITE_IMAGENS_POR_PEDIDO)
    json_schema: Optional[dict] = None
    modelo: Optional[str] = Field(default=None, min_length=1, max_length=80)  # vazio = o padrão do papel
    max_tokens_saida: Optional[int] = Field(default=None, ge=1, le=64_000)

    @field_validator("dono", "espaco")
    @classmethod
    def _uuid(cls, v: str) -> str:
        if not eh_uuid(v):
            raise ValueError("precisa ser um uuid")
        return v.lower()


class RespostaIA(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str
    modelo: str
    tomada: NomeTomada
    tokens_entrada: int = Field(ge=0)
    tokens_saida: int = Field(ge=0)
    custo_micro_usd: int = Field(ge=0)


CodigoErro = Literal["devagar", "limite_do_dia", "cota_maestro", "sem_ia", "sem_preco", "provedor_fora",
                     "resposta_invalida", "entrada_invalida"]

FRASES: dict[str, str] = {
    # A trava anti-abuso é invisível: as duas frases são iguais e nunca mostram número (Etapa 6).
    "devagar": "Não consegui entender agora; tente em alguns minutos.",
    "limite_do_dia": "Não consegui entender agora; tente em alguns minutos.",
    "cota_maestro": "Sua cota do mês acabou. Posso fazer uma versão mais simples ou esperar o próximo mês.",
    "sem_ia": "A IA ainda não está liberada para a sua conta.",
    "sem_preco": "Este modelo de IA ainda não tem preço cadastrado. Avise o administrador.",
    "provedor_fora": "A IA não respondeu agora; tente de novo em alguns minutos.",
    "resposta_invalida": "A IA respondeu num formato que eu não entendi; tente de novo.",
    "entrada_invalida": "O pedido para a IA veio com dados inválidos.",
}


class GatewayErro(Exception):
    """Erro do Gateway. `frase` vai direto para o usuário (português, sem segredo, sem número da trava)."""

    def __init__(self, codigo: CodigoErro, frase: Optional[str] = None):
        if codigo not in FRASES:
            raise ValueError(f"código de erro desconhecido: {codigo}")
        self.codigo = codigo
        self.frase = frase or FRASES[codigo]
        super().__init__(self.frase)


__all__ = ["Papel", "PAPEIS", "PAPEIS_MAESTRO", "PAPEIS_SEM_COTA", "TipoMime", "Imagem", "PedidoIA", "RespostaIA",
           "NomeTomada", "GatewayErro", "CodigoErro", "FRASES", "LIMITE_IMAGEM", "eh_uuid"]
