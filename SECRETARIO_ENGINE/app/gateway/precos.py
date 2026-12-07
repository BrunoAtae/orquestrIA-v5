"""Tabela de preços (F2, Tarefa 2). NENHUM preço fica escrito no código (regra 4: números só por script).

O dono copia os preços da página oficial da Anthropic no dia para um JSON com a forma de `precos.exemplo.json`.
Dinheiro em micro-dólares INTEIROS (1 dólar = 1.000.000), igual à coluna `custo_micro_usd` da F1.

O nome do modelo aqui é o nome "lógico" que o Gateway usa (ex.: "haiku"). A tomada da API traduz para o id
oficial do modelo pela tabela `modelos_api` do `gateway.toml`.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from app.gateway.contrato import GatewayErro

MILHAO = 1_000_000


@dataclass(frozen=True)
class PrecoModelo:
    entrada_micro_usd_por_milhao: int  # quanto custa 1 milhão de tokens de entrada, em micro-dólares
    saida_micro_usd_por_milhao: int


def _inteiro(nome: str, v: Any, permitir_zero: bool) -> int:
    if not isinstance(v, int) or isinstance(v, bool):
        raise ValueError(f"{nome}: precisa ser número inteiro de micro-dólares")
    if v < 0 or (v == 0 and not permitir_zero):
        raise ValueError(f"{nome}: preço {v} não vale. Copie o preço da página oficial no dia")
    return v


class TabelaPrecos:
    def __init__(self, precos: dict[str, PrecoModelo], conferido_em: date, fonte: str):
        self.precos = dict(precos)
        self.conferido_em = conferido_em
        self.fonte = fonte

    @classmethod
    def de_dict(cls, d: dict, permitir_zero: bool = False) -> "TabelaPrecos":
        if not isinstance(d, dict):
            raise ValueError("tabela de preços: precisa ser um objeto JSON")
        fonte = d.get("fonte")
        if not isinstance(fonte, str) or not fonte.strip():
            raise ValueError("tabela de preços: falta a 'fonte' (link da página oficial de preços)")
        try:
            conferido = date.fromisoformat(str(d.get("conferido_em")))
        except ValueError:
            raise ValueError("tabela de preços: 'conferido_em' precisa ser AAAA-MM-DD") from None
        modelos = d.get("modelos")
        if not isinstance(modelos, dict) or not modelos:
            raise ValueError("tabela de preços: falta 'modelos'")
        precos = {}
        for nome, p in modelos.items():
            if not isinstance(p, dict):
                raise ValueError(f"tabela de preços: '{nome}' precisa ser um objeto")
            precos[str(nome)] = PrecoModelo(
                _inteiro(f"{nome}.entrada_micro_usd_por_milhao", p.get("entrada_micro_usd_por_milhao"), permitir_zero),
                _inteiro(f"{nome}.saida_micro_usd_por_milhao", p.get("saida_micro_usd_por_milhao"), permitir_zero))
        return cls(precos, conferido, fonte.strip())

    @classmethod
    def de_arquivo(cls, caminho: Path | str, permitir_zero: bool = False) -> "TabelaPrecos":
        try:
            dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ValueError(f"não consegui ler a tabela de preços ({Path(caminho).name}): {e}") from None
        return cls.de_dict(dados, permitir_zero=permitir_zero)

    def tem(self, modelo: str) -> bool:
        return modelo in self.precos

    def custo_micro_usd(self, modelo: str, tokens_entrada: int, tokens_saida: int) -> int:
        """Conta inteira, arredondada para CIMA (nunca registra menos do que custou)."""
        p = self.precos.get(modelo)
        if p is None:
            raise GatewayErro("sem_preco")
        if tokens_entrada < 0 or tokens_saida < 0:
            raise ValueError("tokens negativos")
        bruto = tokens_entrada * p.entrada_micro_usd_por_milhao + tokens_saida * p.saida_micro_usd_por_milhao
        return -(-bruto // MILHAO)


def dolares(micro_usd: int) -> str:
    """Texto "12.34" a partir do inteiro, sem float (para o alerta e o script)."""
    sinal = "-" if micro_usd < 0 else ""
    v = abs(micro_usd)
    return f"{sinal}{v // MILHAO}.{(v % MILHAO) // 10_000:02d}"


__all__ = ["TabelaPrecos", "PrecoModelo", "MILHAO", "dolares"]
