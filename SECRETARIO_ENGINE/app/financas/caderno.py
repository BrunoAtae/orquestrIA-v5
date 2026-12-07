"""Caderno de finanças pessoais (P-56, Fase 3, 02/12/2026): os lançamentos vindos da notificação do banco ou à mão.

Fica em `07_SISTEMA_DADOS/financas.json` (estado escrito só pelo Python). Valores em centavos (número inteiro:
sem erro de arredondamento). Cada lançamento guarda o pedido que o criou e uma `marca` da notificação: a mesma
notificação chegando duas vezes (o Android repete) não vira dois gastos. Totais do mês saem daqui (script).
O texto cru da notificação nunca entra aqui.
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from app.financas.notificacao import ENTRADA, SAIDA
from app.utils.arquivos import gravar_atomico, ler_json, para_json

ORIGENS = ("notificacao", "manual")


@dataclass(frozen=True)
class Registro:
    id: int
    quando: str       # ISO com fuso
    mes: str          # AAAA-MM
    sentido: str      # saida | entrada
    tipo: str
    centavos: int
    loja: str
    banco: str
    categoria: str
    origem: str       # notificacao | manual
    marca: str        # identifica a notificação (repetida não duplica); '' no manual
    req: str


@dataclass(frozen=True)
class ResumoMes:
    mes: str
    saidas: int
    entradas: int
    por_categoria: tuple[tuple[str, int, int], ...]  # (categoria, centavos, quantos), maior gasto primeiro
    lancamentos: tuple[Registro, ...]                # mais novo primeiro

    @property
    def saldo(self) -> int:
        return self.entradas - self.saidas


class CadernoFinancas:
    def __init__(self, pasta_estado: Path | str):
        self.arquivo = Path(pasta_estado) / "financas.json"
        self._trava = threading.Lock()

    def _ler(self) -> dict:
        if not self.arquivo.exists():
            return {"proximo_id": 1, "lancamentos": []}
        dados = ler_json(self.arquivo)
        dados.setdefault("proximo_id", 1)
        dados.setdefault("lancamentos", [])
        return dados

    def registros(self) -> list[Registro]:
        return [Registro(**r) for r in self._ler()["lancamentos"]]

    def do_pedido(self, request_id: str) -> Optional[Registro]:
        return next((r for r in self.registros() if r.req == request_id), None)

    def da_marca(self, marca: str) -> Optional[Registro]:
        if not marca:
            return None
        return next((r for r in self.registros() if r.marca == marca), None)

    def lancar(self, *, quando: str, sentido: str, tipo: str, centavos: int, loja: str, banco: str, categoria: str,
               origem: str, marca: str, request_id: str) -> tuple[Registro, bool]:
        """Grava e devolve (registro, novo?). Mesmo pedido ou mesma notificação = devolve o que já existe."""
        if sentido not in (SAIDA, ENTRADA):
            raise ValueError("sentido inválido")
        if origem not in ORIGENS:
            raise ValueError("origem inválida")
        if not 0 < centavos <= 100_000_000_00:
            raise ValueError("valor fora do limite")
        with self._trava:
            dados = self._ler()
            for r in dados["lancamentos"]:
                if r["req"] == request_id or (marca and r["marca"] == marca):
                    return Registro(**r), False
            novo = Registro(id=dados["proximo_id"], quando=quando, mes=quando[:7], sentido=sentido, tipo=tipo,
                            centavos=centavos, loja=" ".join(loja.split())[:60], banco=banco[:30],
                            categoria=categoria[:40], origem=origem, marca=marca, req=request_id)
            dados["lancamentos"].append(asdict(novo))
            dados["proximo_id"] += 1
            gravar_atomico(self.arquivo, para_json(dados))
            return novo, True

    def resumo(self, mes: str) -> ResumoMes:
        rs = sorted((r for r in self.registros() if r.mes == mes), key=lambda r: (r.quando, r.id), reverse=True)
        saidas = sum(r.centavos for r in rs if r.sentido == SAIDA)
        entradas = sum(r.centavos for r in rs if r.sentido == ENTRADA)
        cats: dict[str, list[int]] = {}
        for r in rs:
            if r.sentido == SAIDA:
                c = cats.setdefault(r.categoria, [0, 0])
                c[0] += r.centavos
                c[1] += 1
        por_cat = tuple(sorted(((k, v[0], v[1]) for k, v in cats.items()), key=lambda x: (-x[1], x[0])))
        return ResumoMes(mes=mes, saidas=saidas, entradas=entradas, por_categoria=por_cat, lancamentos=tuple(rs))


__all__ = ["CadernoFinancas", "Registro", "ResumoMes", "ORIGENS"]
