"""Rodada que indexa as notas (F8, Tarefa 5). Quem chama `uma_volta()` é o laço do motor da nuvem (F3).

Lê da tabela `notas` (F5) as notas com id maior que a última marca e guarda cada uma na memória (por hash: repetir
não duplica). Depois confere, em lotes, se notas que já estão na memória ainda existem; as apagadas são esquecidas.
A marca fica na tabela `memoria_controle` (só o servidor). Registro na Central: só "guardei N notas", sem texto.

Pendência combinada: a tabela `notas` da F5 não tem `atualizado_em`. Nota EDITADA só é reindexada quando a F5
acrescentar essa coluna (pedido no resumo); nota nova e nota apagada funcionam já.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Callable, Optional

from app.memory.rag.banco import BancoErro, ClienteBanco
from app.memory.rag.indice import IndiceMemoria, MemoriaErro

log = logging.getLogger("secretario.memoria")
MARCA = "ultima_nota_indexada"
MARCA_CONFERENCIA = "ultima_nota_conferida"


class RodadaMemoria:
    def __init__(self, banco: ClienteBanco, indice: IndiceMemoria, registros: Any = None,
                 relogio: Optional[Callable[[], datetime]] = None, limite_por_volta: int = 50):
        self.banco = banco
        self.indice = indice
        self.registros = registros  # F1: Registros.operacao(...)
        self.relogio = relogio
        self.limite = limite_por_volta

    def _marca(self, chave: str) -> int:
        linhas = self.banco.selecionar("memoria_controle", {"chave": chave}, "valor", limite=1)
        try:
            return int(linhas[0]["valor"]) if linhas else 0
        except (TypeError, ValueError):
            return 0

    def _gravar_marca(self, chave: str, valor: int) -> None:
        self.banco.inserir("memoria_controle", [{"chave": chave, "valor": str(valor)}], upsert="chave")

    def _registrar(self, dono: str, espaco: str, situacao: str, resumo: str) -> None:
        if self.registros is None:
            return
        try:
            self.registros.operacao(f"memoria-{dono[:8]}", dono, espaco, "memoria", situacao, resumo[:300], None)
        except Exception:  # noqa: BLE001 - o registro nunca derruba a rodada
            log.exception("não consegui registrar a atividade da memória")

    def uma_volta(self) -> dict[str, int]:
        guardadas = esquecidas = falhas = 0
        por_dono: dict[tuple[str, str], int] = {}
        try:
            marca = self._marca(MARCA)
            notas = self.banco.selecionar("notas", {"id": ("gt", marca)}, "id,dono,espaco,assunto,texto",
                                          ordem="id.asc", limite=self.limite)
        except BancoErro as e:
            log.warning("rodada da memória: %s", e)
            return {"guardadas": 0, "esquecidas": 0, "falhas": 1}
        for n in notas:
            try:
                self.indice.guardar(n["dono"], n["espaco"], "nota", str(n["id"]), n.get("assunto") or "nota",
                                    n.get("texto") or "")
                guardadas += 1
                por_dono[(n["dono"], n["espaco"])] = por_dono.get((n["dono"], n["espaco"]), 0) + 1
            except (MemoriaErro, BancoErro) as e:
                falhas += 1
                self._registrar(n.get("dono", ""), n.get("espaco", ""), "falhou",
                                f"Não consegui guardar uma nota na memória: {e}")
            self._gravar_marca(MARCA, int(n["id"]))
        esquecidas = self._conferir_apagadas()
        for (dono, espaco), qtd in por_dono.items():
            self._registrar(dono, espaco, "ok", f"Guardei {qtd} nota(s) na sua memória.")
        return {"guardadas": guardadas, "esquecidas": esquecidas, "falhas": falhas}

    def _conferir_apagadas(self) -> int:
        """Confere um lote de notas já indexadas; a que sumiu da tabela `notas` é esquecida."""
        desde = self._marca(MARCA_CONFERENCIA)
        na_memoria = self.banco.selecionar(IndiceMemoria.TABELA, {"origem": "nota"}, "dono,espaco,origem_id",
                                           limite=self.limite * 20)
        ids = sorted({int(x["origem_id"]) for x in na_memoria if str(x["origem_id"]).isdigit()
                      and int(x["origem_id"]) > desde})[:self.limite]
        if not ids:
            self._gravar_marca(MARCA_CONFERENCIA, 0)  # deu a volta: recomeça do início na próxima
            return 0
        existem = {int(x["id"]) for x in self.banco.selecionar("notas", {"id": ("in", ids)}, "id", limite=len(ids))}
        esquecidas = 0
        donos = {str(x["origem_id"]): (x["dono"], x["espaco"]) for x in na_memoria}
        for i in ids:
            if i not in existem:
                dono, espaco = donos[str(i)]
                esquecidas += self.indice.esquecer(dono, espaco, "nota", str(i)) and 1
        self._gravar_marca(MARCA_CONFERENCIA, ids[-1])
        return esquecidas


__all__ = ["RodadaMemoria"]
