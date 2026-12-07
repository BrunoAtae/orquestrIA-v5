"""Módulo: finanças pessoais (P-56, Fase 3, 02/12/2026). Gastos pela notificação do banco (celular) ou à mão.

- `/gasto 35,90 padaria` lança um gasto à mão (categoria pela regra fixa; P1).
- `/gastos` mostra o mês: total gasto, entradas, por categoria e os últimos lançamentos (só lê, na hora).
  `/gastos 2026-11` (ou `/gastos 11/2026`) mostra outro mês.
- O celular manda a notificação do banco pela porta do motor (`POST /financas/notificacao`); a porta lê o valor
  e a loja (`app/financas/notificacao.py`), descarta o texto e cria o mesmo pedido.
Números saem do script (`app/financas/caderno.py`), nunca da IA.
"""
from __future__ import annotations

import re
from typing import Optional

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.financas.caderno import CadernoFinancas
from app.financas.notificacao import SAIDA, categoria_de, limpar_loja, reais
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_financas import TarefaFinancasLancar

AJUDA_GASTO = "/gasto 35,90 padaria — anota um gasto à mão"
AJUDA_GASTOS = "/gastos — quanto você gastou no mês, por categoria (/gastos 2026-11 para outro mês)"
_RE_VALOR = re.compile(r"^\s*(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?(?![\d.,])\s*(.*)$", re.S)
_RE_MES = re.compile(r"^\s*(?:(\d{4})-(\d{1,2})|(\d{1,2})/(\d{4}))\s*$")


def centavos_manual(texto: str) -> Optional[tuple[int, str]]:
    """'35,90 padaria' -> (3590, 'padaria'); '1.200 aluguel' -> (120000, 'aluguel'). None = não começa com valor."""
    m = _RE_VALOR.match(texto)
    if not m:
        return None
    inteiro = int(m.group(1).replace(".", ""))
    cent = int((m.group(2) or "0").ljust(2, "0"))
    return inteiro * 100 + cent, m.group(3).strip()


def ler_mes(texto: str) -> Optional[str]:
    m = _RE_MES.match(texto)
    if not m:
        return None
    ano, mes = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
    return f"{ano}-{int(mes):02d}" if 1 <= int(mes) <= 12 else None


class ModuloFinancas(Modulo):
    nome = "financas"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.FINANCAS_LANCAR, "anotar gasto", simples=True),)

    def __init__(self, caderno: CadernoFinancas, servicos: Servicos):
        self.caderno = caderno
        self.agora = servicos.relogio
        self.lancar = TarefaFinancasLancar(caderno)
        self.comandos = (Comando("gasto", self._gasto, ajuda=AJUDA_GASTO),
                         Comando("gastos", self._gastos, ajuda=AJUDA_GASTOS))

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloFinancas":
        return cls(CadernoFinancas(servicos.cfg.pasta_estado), servicos)

    def tarefas(self):
        return {TaskType.FINANCAS_LANCAR: self.lancar}

    def _gasto(self, resto: str) -> Decisao:
        if not resto.strip():
            return Responder("Diga o valor e onde. Exemplo: /gasto 35,90 padaria")
        lido = centavos_manual(resto)
        if lido is None or lido[0] <= 0:
            return Responder("Não entendi o valor. Exemplo: /gasto 35,90 padaria")
        centavos, loja = lido
        loja = limpar_loja(loja)
        return NovoPedido(TaskType.FINANCAS_LANCAR, {
            "sentido": SAIDA, "tipo": "manual", "centavos": centavos, "loja": loja, "banco": "",
            "categoria": categoria_de(loja, SAIDA, "manual"), "origem": "manual"})

    def _gastos(self, resto: str) -> Decisao:
        mes = self.agora().strftime("%Y-%m")
        if resto.strip():
            mes = ler_mes(resto)
            if mes is None:
                return Responder("Mês no formato 2026-11 ou 11/2026. Exemplo: /gastos 2026-11")
        return Responder(self.resumo(mes))

    def resumo(self, mes: str) -> str:
        r = self.caderno.resumo(mes)
        titulo = f"Finanças de {mes[5:7]}/{mes[:4]}"
        if not r.lancamentos:
            return f"{titulo}: nada anotado ainda. Para anotar à mão: /gasto 35,90 padaria"
        linhas = [titulo, f"Gastos: {reais(r.saidas)}", f"Entradas: {reais(r.entradas)}",
                  f"Saldo: {reais(r.saldo)}", ""]
        if r.por_categoria:
            linhas.append("Por categoria:")
            linhas += [f"• {c}: {reais(v)} ({n})" for c, v, n in r.por_categoria]
            linhas.append("")
        linhas.append("Últimos:")
        for x in r.lancamentos[:10]:
            sinal = "−" if x.sentido == SAIDA else "+"
            onde = f" {x.loja}" if x.loja else ""
            linhas.append(f"{x.quando[8:10]}/{x.quando[5:7]} {sinal}{reais(x.centavos)}{onde}")
        linhas.append("\nOs totais vêm só do que foi anotado: confira uma vez por mês com o extrato.")
        return "\n".join(linhas)


__all__ = ["ModuloFinancas", "centavos_manual", "ler_mes"]
