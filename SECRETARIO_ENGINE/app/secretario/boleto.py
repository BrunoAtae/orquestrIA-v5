"""F5: ler a linha digitável de boleto POR SCRIPT, conferindo os dígitos verificadores. Nunca chuta valor.

Fontes das regras (FEBRABAN):
- Boleto bancário (47 dígitos): "Especificações Técnicas para Confecção de Boleto de Pagamento" da FEBRABAN
  (campos 1 a 3 com DV módulo 10; DV geral do código de barras módulo 11 com pesos 2 a 9; fator de vencimento com
  base 07/10/1997 e nova base 22/02/2025, quando o fator chegou a 9999 e voltou a 1000).
- Arrecadação (48 dígitos, começa com 8: água, luz, telefone, tributos): "Layout Padrão de Arrecadação/Recebimento
  com Utilização do Código de Barras" da FEBRABAN (o 3º dígito diz o módulo: 6/7 = módulo 10, 8/9 = módulo 11;
  no módulo 11, resto 0 ou 1 dá DV 0 e resto 10 dá DV 1; 6/8 = valor em reais, 7/9 = valor de referência).
- PENDÊNCIA: conferir com uma linha real do dono (tests/test_secretario_boleto.py::test_linha_real_do_dono).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, Optional

BASE_ANTIGA = date(1997, 10, 7)      # fator 1000 = 03/07/2000
BASE_NOVA = date(2025, 2, 22)        # fator 1000 de novo (o 9999 foi 21/02/2025)
NAO_CONFEREM = "Os números não conferem. Confira a linha digitável."


class BoletoErro(ValueError):
    """Frase em português para o usuário."""


@dataclass(frozen=True)
class Boleto:
    tipo: Literal["bancario", "arrecadacao"]
    centavos: Optional[int]          # None quando o boleto não traz valor em reais
    vencimento: Optional[date]       # None quando não há (fator 0000, ou arrecadação: o Secretário pergunta)
    codigo_barras: str               # 44 dígitos


def modulo10(numero: str) -> int:
    soma, peso = 0, 2
    for c in reversed(numero):
        produto = int(c) * peso
        soma += sum(divmod(produto, 10))
        peso = 3 - peso              # 2, 1, 2, 1…
    return (10 - soma % 10) % 10


def _soma11(numero: str) -> int:
    return sum(int(c) * (2 + i % 8) for i, c in enumerate(reversed(numero)))   # pesos 2..9, da direita


def modulo11_bancario(numero: str) -> int:
    dv = 11 - _soma11(numero) % 11
    return 1 if dv in (0, 10, 11) else dv


def modulo11_arrecadacao(numero: str) -> int:
    resto = _soma11(numero) % 11
    if resto in (0, 1):
        return 0
    if resto == 10:
        return 1
    return 11 - resto


def _vencimento(fator: int, hoje: date) -> Optional[date]:
    if fator == 0:
        return None
    candidatos = [BASE_ANTIGA + timedelta(days=fator)]
    if fator >= 1000:
        candidatos.append(BASE_NOVA + timedelta(days=fator - 1000))
    return min(candidatos, key=lambda d: abs((d - hoje).days))


def _bancario(n: str, hoje: date) -> Boleto:
    campos = [(n[0:9], n[9]), (n[10:20], n[20]), (n[21:31], n[31])]
    if any(modulo10(corpo) != int(dv) for corpo, dv in campos):
        raise BoletoErro(NAO_CONFEREM)
    barras = n[0:4] + n[32] + n[33:47] + n[4:9] + n[10:20] + n[21:31]
    if modulo11_bancario(barras[:4] + barras[5:]) != int(barras[4]):
        raise BoletoErro(NAO_CONFEREM)
    centavos = int(barras[9:19])
    return Boleto("bancario", centavos or None, _vencimento(int(barras[5:9]), hoje), barras)


def _arrecadacao(n: str) -> Boleto:
    ident = n[2]
    if ident not in "6789":
        raise BoletoErro(NAO_CONFEREM)
    dv = modulo10 if ident in "67" else modulo11_arrecadacao
    blocos = [(n[i:i + 11], n[i + 11]) for i in range(0, 48, 12)]
    if any(dv(corpo) != int(d) for corpo, d in blocos):
        raise BoletoErro(NAO_CONFEREM)
    barras = "".join(corpo for corpo, _ in blocos)
    if dv(barras[:3] + barras[4:]) != int(barras[3]):
        raise BoletoErro(NAO_CONFEREM)
    centavos = int(barras[4:15]) if ident in "68" else 0   # 7/9: "valor de referência", não é dinheiro
    return Boleto("arrecadacao", centavos or None, None, barras)


def ler_linha(texto: str, hoje: date) -> Boleto:
    n = re.sub(r"\D", "", texto or "")
    if len(n) == 47:
        return _bancario(n, hoje)
    if len(n) == 48 and n[0] == "8":
        return _arrecadacao(n)
    raise BoletoErro("A linha precisa ter 47 ou 48 números (a de 48, de contas de consumo, começa com 8).")


__all__ = ["Boleto", "BoletoErro", "ler_linha", "NAO_CONFEREM"]
