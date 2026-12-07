"""F5: grava e lê as tabelas do Secretário (012_secretario.sql) pelo ClientePostgrest. SEMPRE filtrando pelo dono.

O mesmo pedido gravado de novo não duplica: cada linha leva `request_id` + `ordem` (chave única no banco), e a
inserção ignora o que já existe. Depois de gravar, lê de volta pelo `request_id` (a prova).
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

TABELAS = frozenset({"lembretes", "contas", "aniversarios", "compras", "notas"})


class Repositorio:
    def __init__(self, cliente):
        self.cliente = cliente

    @staticmethod
    def _tabela(tabela: str) -> str:
        if tabela not in TABELAS:
            raise ValueError(f"tabela fora do Secretário: {tabela}")
        return tabela

    def gravar(self, tabela: str, dono: str, espaco: str, request_id: str, linhas: list[dict[str, Any]]) -> list[dict]:
        completas = [{**linha, "dono": dono, "espaco": espaco, "request_id": request_id, "ordem": i}
                     for i, linha in enumerate(linhas)]
        if completas:
            self.cliente.inserir(self._tabela(tabela), completas, conflito_ignorar=True)
        return self.do_pedido(tabela, dono, request_id)

    def do_pedido(self, tabela: str, dono: str, request_id: str) -> list[dict]:
        return self.cliente.selecionar(self._tabela(tabela), {"dono": dono, "request_id": request_id},
                                       ordem="ordem.asc")

    def listar(self, tabela: str, dono: str, filtros: Optional[Mapping[str, Any]] = None, ordem: str = "id.asc",
               limite: Optional[int] = None) -> list[dict]:
        return self.cliente.selecionar(self._tabela(tabela), {**(filtros or {}), "dono": dono}, ordem=ordem,
                                       limite=limite)

    def mudar(self, tabela: str, dono: str, filtros: Mapping[str, Any], campos: dict[str, Any]) -> list[dict]:
        if not filtros:
            raise ValueError("mudar sem filtro")
        return self.cliente.atualizar(self._tabela(tabela), {**filtros, "dono": dono}, campos)


__all__ = ["Repositorio", "TABELAS"]
