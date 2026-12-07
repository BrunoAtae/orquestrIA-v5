"""Contrato do plano da equipe (F6, Tarefa 1; plano em planning/frentes/F6_MAESTRO.md).

A IA propõe o plano; o Python valida (regra 1): lista FECHADA de tipos de parte, limites de partes e de agentes,
nomes de arquivo seguros (mesma regra `_relativo_seguro` do /claude) e dependências só para partes anteriores.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.workers.tarefa_claude import _relativo_seguro

TipoParte = Literal["texto", "calculo", "site", "pc"]
LIMITE_PARTES = 8                  # proposta do plano; o dono pode mudar
LIMITE_AGENTES_POR_TRABALHO = 4    # executores ao mesmo tempo
NOMES_RESERVADOS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def nome_seguro(nome: str) -> str:
    rel = _relativo_seguro(nome)
    for parte in rel.split("/"):
        base = parte.split(".")[0].lower()
        if base in NOMES_RESERVADOS or parte.startswith(".") or any(c in parte for c in '<>:"|?*'):
            raise ValueError(f"nome de arquivo não permitido: {nome!r}")
    if len(rel) > 120:
        raise ValueError("nome de arquivo grande demais")
    return rel


class Parte(BaseModel):
    model_config = ConfigDict(extra="forbid")
    indice: int = Field(ge=0)
    tipo: TipoParte
    briefing: str = Field(min_length=5, max_length=6000)
    criterio: str = Field(min_length=3, max_length=600)
    arquivos_esperados: list[str] = Field(min_length=1, max_length=10)
    depende_de: list[int] = Field(default_factory=list)
    arquivo_dados: Optional[str] = Field(default=None, max_length=120)  # parte `calculo`: o CSV de entrada

    @field_validator("arquivos_esperados")
    @classmethod
    def _seguros(cls, v: list[str]) -> list[str]:
        nomes = [nome_seguro(n) for n in v]
        if len(set(nomes)) != len(nomes):
            raise ValueError("arquivo repetido na mesma parte")
        return nomes

    @field_validator("arquivo_dados")
    @classmethod
    def _dados_seguro(cls, v: Optional[str]) -> Optional[str]:
        return nome_seguro(v) if v else None


class PlanoEquipe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resumo: str = Field(min_length=3, max_length=1500)
    partes: list[Parte] = Field(min_length=1, max_length=LIMITE_PARTES)
    versao_simples: Optional[list[Parte]] = Field(default=None, max_length=2)
    pendencias: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def _ordem(self) -> "PlanoEquipe":
        for lista in (self.partes, self.versao_simples or []):
            for i, p in enumerate(lista):
                if p.indice != i:
                    raise ValueError("as partes precisam vir numeradas 0, 1, 2… em ordem")
                if any(d >= i or d < 0 for d in p.depende_de):
                    raise ValueError(f"parte {i} depende de uma parte que ainda não existe")
                if p.tipo == "calculo" and not p.arquivo_dados:
                    raise ValueError(f"parte {i} é cálculo e não diz qual arquivo de dados usar")
            todos = [a for p in lista for a in p.arquivos_esperados]
            if len(set(todos)) != len(todos):
                raise ValueError("duas partes não podem escrever o mesmo arquivo")
        return self

    def simples(self) -> Optional["PlanoEquipe"]:
        if not self.versao_simples:
            return None
        return PlanoEquipe(resumo=f"Versão mais simples: {self.resumo}"[:1500], partes=self.versao_simples,
                           pendencias=self.pendencias)


def hash_plano(plano: PlanoEquipe) -> str:
    """sha256 do JSON ordenado, sem os campos que estão no valor padrão (estável para as receitas)."""
    dados = plano.model_dump(mode="json", exclude_defaults=True)
    return hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


_PARTE_SCHEMA = {"type": "object", "required": ["indice", "tipo", "briefing", "criterio", "arquivos_esperados"],
                 "properties": {"indice": {"type": "integer"},
                                "tipo": {"type": "string", "enum": ["texto", "calculo", "site", "pc"]},
                                "briefing": {"type": "string"}, "criterio": {"type": "string"},
                                "arquivos_esperados": {"type": "array", "items": {"type": "string"}},
                                "depende_de": {"type": "array", "items": {"type": "integer"}},
                                "arquivo_dados": {"type": "string"}}}
SCHEMA_PLANO_EQUIPE = {"type": "object", "required": ["resumo", "partes"],
                       "properties": {"resumo": {"type": "string"},
                                      "partes": {"type": "array", "items": _PARTE_SCHEMA},
                                      "versao_simples": {"type": "array", "items": _PARTE_SCHEMA},
                                      "pendencias": {"type": "array", "items": {"type": "string"}}}}

__all__ = ["TipoParte", "Parte", "PlanoEquipe", "hash_plano", "nome_seguro", "SCHEMA_PLANO_EQUIPE", "LIMITE_PARTES",
           "LIMITE_AGENTES_POR_TRABALHO"]
