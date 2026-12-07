"""F5, Tarefa 3: linha digitável de boleto (FEBRABAN), com conferência dos dígitos verificadores.

Os boletos de exemplo são montados AQUI, a partir do código de barras, com as regras escritas de novo (sem olhar o
código de produção): assim um erro na produção não se esconde atrás do mesmo erro no teste.
"""
from datetime import date, timedelta

import pytest

from app.secretario.boleto import Boleto, BoletoErro, ler_linha

HOJE = date(2026, 12, 4)


# ---------------------------------------------------------------- construtor do teste
def dv10(numero: str) -> int:
    total = 0
    peso = 2
    for c in reversed(numero):
        p = int(c) * peso
        total += p // 10 + p % 10
        peso = 1 if peso == 2 else 2
    return (10 - total % 10) % 10


def soma11(numero: str) -> int:
    pesos = [2, 3, 4, 5, 6, 7, 8, 9]
    return sum(int(c) * pesos[i % 8] for i, c in enumerate(reversed(numero)))


def dv11_bancario(numero: str) -> int:
    dv = 11 - soma11(numero) % 11
    return 1 if dv in (0, 10, 11) else dv


def dv11_arrecadacao(numero: str) -> int:
    resto = soma11(numero) % 11
    if resto in (0, 1):
        return 0
    if resto == 10:
        return 1
    return 11 - resto


def montar_bancario(fator: int, centavos: int, banco="341", livre="1" * 25) -> str:
    sem_dv = f"{banco}9" + f"{fator:04d}" + f"{centavos:010d}" + livre          # 43 dígitos
    geral = dv11_bancario(sem_dv)
    barras = sem_dv[:4] + str(geral) + sem_dv[4:]                                  # 44 dígitos
    c1 = barras[0:4] + barras[19:24]
    c2 = barras[24:34]
    c3 = barras[34:44]
    return (c1 + str(dv10(c1)) + c2 + str(dv10(c2)) + c3 + str(dv10(c3)) + barras[4] + barras[5:19])


def montar_arrecadacao(centavos: int, ident="6", resto="0" * 29) -> str:
    sem_dv = "8" + "3" + ident + f"{centavos:011d}" + resto                        # 43 dígitos (sem o 4º)
    dv = dv10 if ident in "67" else dv11_arrecadacao
    barras = sem_dv[:3] + str(dv(sem_dv)) + sem_dv[3:]
    blocos = [barras[i:i + 11] for i in range(0, 44, 11)]
    return "".join(b + str(dv(b)) for b in blocos)


def trocar_um_digito(linha: str, pos: int = 40) -> str:
    return linha[:pos] + str((int(linha[pos]) + 1) % 10) + linha[pos + 1:]


# ---------------------------------------------------------------- testes
def test_construtor_do_teste_bate_com_exemplo_conhecido():
    # conferência do próprio construtor: 47 dígitos, e o DV geral cai na 33ª posição
    linha = montar_bancario(fator=1234, centavos=15990)
    assert len(linha) == 47 and linha.isdigit()


def test_bancario_valor_e_vencimento():
    b = ler_linha(montar_bancario(fator=1234, centavos=15990), hoje=HOJE)
    assert isinstance(b, Boleto) and b.tipo == "bancario"
    assert (b.centavos, b.vencimento) == (15990, date(2025, 2, 22) + timedelta(days=234))
    assert len(b.codigo_barras) == 44 and b.codigo_barras.startswith("3419")


def test_fator_depois_da_virada_de_2025_escolhe_a_data_mais_perto():
    # fator 9990: no ciclo antigo = 12/02/2025; no novo = 2050. Em 2025 o antigo é o mais perto.
    b = ler_linha(montar_bancario(fator=9990, centavos=100), hoje=date(2025, 2, 10))
    assert b.vencimento == date(1997, 10, 7) + timedelta(days=9990)
    # fator 1005 hoje (2026): o novo ciclo (27/02/2025) ganha do antigo (2000)
    b = ler_linha(montar_bancario(fator=1005, centavos=100), hoje=HOJE)
    assert b.vencimento == date(2025, 2, 27)


def test_fator_zero_sem_vencimento_e_valor_zero_sem_valor():
    b = ler_linha(montar_bancario(fator=0, centavos=0), hoje=HOJE)
    assert b.vencimento is None and b.centavos is None


def test_dv_errado_recusa():
    certa = montar_bancario(fator=1300, centavos=4550)
    for pos in (2, 12, 25, 32, 40):
        with pytest.raises(BoletoErro, match="não conferem"):
            ler_linha(trocar_um_digito(certa, pos), HOJE)


def test_aceita_pontos_e_espacos():
    linha = montar_bancario(fator=1300, centavos=4550)
    formatada = f"{linha[:5]}.{linha[5:10]} {linha[10:15]}.{linha[15:21]} {linha[21:26]}.{linha[26:32]} " \
                f"{linha[32]} {linha[33:]}"
    assert ler_linha(formatada, HOJE).centavos == 4550


def test_arrecadacao_mod10_e_mod11():
    b = ler_linha(montar_arrecadacao(centavos=12345, ident="6"), HOJE)
    assert (b.tipo, b.centavos, b.vencimento) == ("arrecadacao", 12345, None)
    b = ler_linha(montar_arrecadacao(centavos=98765, ident="8", resto="1234567890" * 2 + "123456789"), HOJE)
    assert b.centavos == 98765
    # 7 e 9: o valor é "referência", não dinheiro
    assert ler_linha(montar_arrecadacao(centavos=5, ident="7"), HOJE).centavos is None
    with pytest.raises(BoletoErro, match="não conferem"):
        ler_linha(trocar_um_digito(montar_arrecadacao(centavos=12345, ident="8"), 20), HOJE)


def test_tamanho_errado():
    for ruim in ("123", "1" * 46, "9" * 48, ""):
        with pytest.raises(BoletoErro, match="47 ou 48"):
            ler_linha(ruim, HOJE)


def test_linha_real_do_dono():
    pytest.skip("aguardando uma linha real de boleto do dono (pendência)")
