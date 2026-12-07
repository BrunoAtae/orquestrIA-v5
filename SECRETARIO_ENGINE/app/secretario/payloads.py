"""F5: a forma de cada pedido do Secretário (lista FECHADA). Quem monta o pedido (regras, Haiku, app) passa por aqui.

`validar(tipo, payload)` devolve o payload limpo ou levanta ValueError com frase curta. Campo a mais é recusado
(`extra="forbid"`): o dono nunca vem no payload, vem do pedido.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app.core.contracts import TaskType


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Repeticao(_P):
    hora: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    dias: list[int] = Field(min_length=1, max_length=7)

    @field_validator("dias")
    @classmethod
    def _dias(cls, v: list[int]) -> list[int]:
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("dias vão de 0 (segunda) a 6 (domingo)")
        return sorted(set(v))


class LembreteCriar(_P):
    texto: str = Field(min_length=1, max_length=300)
    quando: str
    tipo: Literal["lembrete", "remedio"] = "lembrete"
    repeticao: Optional[Repeticao] = None

    @field_validator("quando")
    @classmethod
    def _quando(cls, v: str) -> str:
        d = datetime.fromisoformat(v)
        if d.tzinfo is None:
            raise ValueError("a hora do lembrete precisa de fuso")
        return d.isoformat()


class LembreteParar(_P):
    texto: Optional[str] = Field(default=None, min_length=1, max_length=300)
    id: Optional[int] = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _um(self):
        if (self.texto is None) == (self.id is None):
            raise ValueError("diga qual lembrete (texto ou id)")
        return self


class AniversarioCriar(_P):
    nome: str = Field(min_length=1, max_length=80)
    dia: int = Field(ge=1, le=31)
    mes: int = Field(ge=1, le=12)
    ano: Optional[int] = Field(default=None, ge=1900, le=2200)

    @model_validator(mode="after")
    def _data_existe(self):
        date(2000 if self.ano is None else self.ano, self.mes, self.dia)  # 29/02 vale sem ano (2000 é bissexto)
        return self


class ContaCriar(_P):
    descricao: str = Field(min_length=1, max_length=120)
    centavos: int = Field(gt=0, le=10**13)
    vencimento: date
    linha_digitavel: Optional[str] = Field(default=None, pattern=r"^\d{47,48}$")


class ContaPaga(_P):
    descricao: Optional[str] = Field(default=None, min_length=1, max_length=120)
    id: Optional[int] = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _um(self):
        if (self.descricao is None) == (self.id is None):
            raise ValueError("diga qual conta (descrição ou id)")
        return self


class ComprasAdicionar(_P):
    itens: list[str] = Field(min_length=1, max_length=30)

    @field_validator("itens")
    @classmethod
    def _itens(cls, v: list[str]) -> list[str]:
        limpos = [x.strip() for x in v if x.strip()]
        if not limpos or any(len(x) > 120 for x in limpos):
            raise ValueError("cada item tem de 1 a 120 letras")
        return limpos


class ComprasComprei(_P):
    itens: Optional[list[str]] = Field(default=None, min_length=1, max_length=30)
    id: Optional[int] = Field(default=None, ge=1)

    @model_validator(mode="after")
    def _um(self):
        if (self.itens is None) == (self.id is None):
            raise ValueError("diga o que comprou (itens ou id)")
        return self


class NotaAnotar(_P):
    assunto: str = Field(min_length=1, max_length=80)
    texto: str = Field(min_length=1, max_length=4000)


class Ver(_P):
    o_que: Literal["hoje", "contas", "compras", "lembretes", "aniversarios", "notas"]


class FotoLer(_P):
    """A transcrição já feita (a imagem NÃO vem aqui)."""
    finalidade: Literal["receita", "boleto"]
    mensagem: str = Field(min_length=1, max_length=4000)
    itens: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    boleto: Optional[dict[str, Any]] = None


class FotoConfirmar(_P):
    leitura: str = Field(pattern=r"^REQ-\d{8}-\d{4,}$")
    horarios_extras: dict[str, list[str]] = Field(default_factory=dict)   # {"<nº do item, de 0>": ["HH:MM"]}
    descricao: Optional[str] = Field(default=None, min_length=1, max_length=120)   # boleto: "luz", "água"…
    vencimento: Optional[date] = None                                          # boleto sem vencimento

    @field_validator("horarios_extras")
    @classmethod
    def _horas(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        import re
        for k, horas in v.items():
            if not k.isdigit() or len(horas) > 12 or any(not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h)
                                                          for h in horas):
                raise ValueError("horários no formato HH:MM, por número de item")
        return v


# Fotos: fora da lista que o Haiku pode pedir (`MODELOS`). Só o app (e o "sim" do usuário) cria estes.
MODELOS_FOTO: dict[TaskType, type[_P]] = {
    TaskType.SEC_FOTO_LER: FotoLer,
    TaskType.SEC_FOTO_CONFIRMAR: FotoConfirmar,
}

MODELOS: dict[TaskType, type[_P]] = {
    TaskType.SEC_LEMBRETE_CRIAR: LembreteCriar,
    TaskType.SEC_LEMBRETE_PARAR: LembreteParar,
    TaskType.SEC_ANIVERSARIO_CRIAR: AniversarioCriar,
    TaskType.SEC_CONTA_CRIAR: ContaCriar,
    TaskType.SEC_CONTA_PAGA: ContaPaga,
    TaskType.SEC_COMPRAS_ADICIONAR: ComprasAdicionar,
    TaskType.SEC_COMPRAS_COMPREI: ComprasComprei,
    TaskType.SEC_NOTA_ANOTAR: NotaAnotar,
    TaskType.SEC_VER: Ver,
}


def validar(tipo: TaskType | str, payload: dict[str, Any]) -> dict[str, Any]:
    try:
        modelo = {**MODELOS, **MODELOS_FOTO}[TaskType(tipo)]
    except (KeyError, ValueError):
        raise ValueError(f"tipo fora da lista do Secretário: {tipo}") from None
    try:
        return modelo.model_validate(payload).model_dump(mode="json", exclude_none=False)
    except (ValidationError, ValueError) as e:
        primeiro = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
        raise ValueError(f"pedido do Secretário com campo errado: {primeiro}"[:300]) from None


__all__ = ["MODELOS", "MODELOS_FOTO", "validar"]
