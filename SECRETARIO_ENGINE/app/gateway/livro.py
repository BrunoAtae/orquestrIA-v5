"""Livro de custo (F2, Tarefa 3): onde o Gateway anota cada chamada e de onde soma o consumo.

- Gravar usa a MESMA assinatura do `Registros.custo` da F1 (planning/frentes/F1_CORPO.md, Tarefa 6), com o `papel`
  opcional no fim (pedido 1 à F1: sem ele não dá para separar o Maestro, que tem cota, do Secretário, que não tem).
- Somar (`consumo_micro_usd`, `chamadas`) é o pedido 2 à F1: o protocolo `Registros` dela ainda não soma.
- Até a junção da Leva 1, o Gateway usa o `LivroMemoria`. Na junção, só o `LivroSobreRegistros` muda.
Nunca guarda texto de pedido nem de resposta: só números, modelo, tomada e papel.
"""
from __future__ import annotations

import inspect
import threading
from collections.abc import Collection
from datetime import datetime
from typing import Any, Callable, Optional, Protocol, runtime_checkable

PEDIDO_A_F1 = ("O Registros da F1 ainda não soma o consumo. Pedido 2 do F2_GATEWAY.md: "
               "Registros.consumo_micro_usd(dono, desde, papeis) e Registros.chamadas(dono, desde, papeis).")


@runtime_checkable
class LivroDeCusto(Protocol):
    def custo(self, op_id: str, dono: str, espaco: str, provedor: str, modelo: str, tokens_entrada: int,
              tokens_saida: int, custo_micro_usd: int, *, papel: Optional[str] = None) -> None: ...

    def consumo_micro_usd(self, dono: Optional[str], desde: datetime,
                          papeis: Optional[Collection[str]] = None) -> int: ...

    def chamadas(self, dono: str, desde: datetime, papeis: Collection[str]) -> int: ...


class LivroMemoria:
    """Em memória: para os testes (desta e das outras frentes) e para o modo PC."""

    def __init__(self, relogio: Callable[[], datetime]):
        self.relogio = relogio
        self.linhas: list[dict[str, Any]] = []
        self._trava = threading.Lock()

    def custo(self, op_id: str, dono: str, espaco: str, provedor: str, modelo: str, tokens_entrada: int,
              tokens_saida: int, custo_micro_usd: int, *, papel: Optional[str] = None) -> None:
        for nome, v in (("tokens_entrada", tokens_entrada), ("tokens_saida", tokens_saida),
                        ("custo_micro_usd", custo_micro_usd)):
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise ValueError(f"{nome} precisa ser inteiro >= 0")
        with self._trava:
            self.linhas.append({"op_id": op_id, "dono": dono, "espaco": espaco, "provedor": provedor,
                                "modelo": modelo, "tokens_entrada": tokens_entrada, "tokens_saida": tokens_saida,
                                "custo_micro_usd": custo_micro_usd, "papel": papel, "em": self.relogio()})

    def _filtrar(self, dono: Optional[str], desde: datetime, papeis: Optional[Collection[str]]):
        with self._trava:
            linhas = list(self.linhas)
        return [x for x in linhas if x["em"] >= desde and (dono is None or x["dono"] == dono)
                and (papeis is None or x["papel"] in papeis)]

    def consumo_micro_usd(self, dono: Optional[str], desde: datetime,
                          papeis: Optional[Collection[str]] = None) -> int:
        return sum(x["custo_micro_usd"] for x in self._filtrar(dono, desde, papeis))

    def chamadas(self, dono: str, desde: datetime, papeis: Collection[str]) -> int:
        return len(self._filtrar(dono, desde, papeis))


class LivroSobreRegistros:
    """Adaptador para o `Registros` da F1. Grava pelo `registros.custo(...)` (passa `papel` só se a F1 aceitar)
    e soma pelas funções que a F1 entregar. Sem elas, recusa montar: melhor parar do que somar errado."""

    def __init__(self, registros: Any,
                 consumo: Optional[Callable[[Optional[str], datetime, Optional[Collection[str]]], int]] = None,
                 chamadas: Optional[Callable[[str, datetime, Collection[str]], int]] = None):
        consumo = consumo or getattr(registros, "consumo_micro_usd", None)
        chamadas = chamadas or getattr(registros, "chamadas", None)
        if consumo is None or chamadas is None:
            raise NotImplementedError(PEDIDO_A_F1)
        self.registros = registros
        self._consumo = consumo
        self._chamadas = chamadas
        try:
            self._aceita_papel = "papel" in inspect.signature(registros.custo).parameters
        except (TypeError, ValueError):
            self._aceita_papel = False

    def custo(self, op_id: str, dono: str, espaco: str, provedor: str, modelo: str, tokens_entrada: int,
              tokens_saida: int, custo_micro_usd: int, *, papel: Optional[str] = None) -> None:
        if self._aceita_papel:
            self.registros.custo(op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida,
                                 custo_micro_usd, papel=papel)
        else:  # alternativa combinada no plano: o papel vai no op_id
            self.registros.custo(f"{op_id}#{papel}" if papel else op_id, dono, espaco, provedor, modelo,
                                 tokens_entrada, tokens_saida, custo_micro_usd)

    def consumo_micro_usd(self, dono: Optional[str], desde: datetime,
                          papeis: Optional[Collection[str]] = None) -> int:
        return int(self._consumo(dono, desde, papeis))

    def chamadas(self, dono: str, desde: datetime, papeis: Collection[str]) -> int:
        return int(self._chamadas(dono, desde, papeis))


def inicio_do_dia(agora: datetime) -> datetime:
    return agora.replace(hour=0, minute=0, second=0, microsecond=0)


def inicio_do_mes(agora: datetime) -> datetime:
    return inicio_do_dia(agora).replace(day=1)


__all__ = ["LivroDeCusto", "LivroMemoria", "LivroSobreRegistros", "inicio_do_dia", "inicio_do_mes", "PEDIDO_A_F1"]
