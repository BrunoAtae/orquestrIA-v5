"""F2, Tarefa 2: tabela de preços como parâmetro e custo em micro-dólares inteiros.
Os preços destes testes são inventados e redondos, de propósito: nenhum preço real fica no código."""
import json
from pathlib import Path

import pytest

from app.gateway.contrato import GatewayErro
from app.gateway.precos import TabelaPrecos, dolares

TABELA = {"fonte": "teste", "conferido_em": "2026-12-04",
          "modelos": {"barato": {"entrada_micro_usd_por_milhao": 1_000_000, "saida_micro_usd_por_milhao": 3_000_000},
                      "caro": {"entrada_micro_usd_por_milhao": 7, "saida_micro_usd_por_milhao": 11}}}


def test_custo_inteiro():
    t = TabelaPrecos.de_dict(TABELA)
    assert t.custo_micro_usd("barato", 1_000_000, 0) == 1_000_000  # 1 dólar
    assert t.custo_micro_usd("barato", 10, 20) == 70  # 10*1 + 20*3 micro-dólares
    assert isinstance(t.custo_micro_usd("barato", 10, 20), int)


def test_custo_inteiro_arredonda_para_cima():
    t = TabelaPrecos.de_dict(TABELA)
    assert t.custo_micro_usd("caro", 1, 0) == 1  # 7 / 1.000.000 → arredonda para 1, nunca 0
    assert t.custo_micro_usd("caro", 0, 0) == 0


def test_modelo_sem_preco_recusa():
    with pytest.raises(GatewayErro) as e:
        TabelaPrecos.de_dict(TABELA).custo_micro_usd("inventado", 1, 1)
    assert e.value.codigo == "sem_preco"


def test_tabela_com_zero_recusada_fora_dos_testes():
    zero = {**TABELA, "modelos": {"x": {"entrada_micro_usd_por_milhao": 0, "saida_micro_usd_por_milhao": 1}}}
    with pytest.raises(ValueError, match="página oficial"):
        TabelaPrecos.de_dict(zero)
    assert TabelaPrecos.de_dict(zero, permitir_zero=True).tem("x")


def test_tabela_sem_fonte_recusada():
    with pytest.raises(ValueError, match="fonte"):
        TabelaPrecos.de_dict({**TABELA, "fonte": " "})


@pytest.mark.parametrize("ruim", [1.5, "10", -1, True, None])
def test_preco_que_nao_e_inteiro_positivo_recusado(ruim):
    t = {**TABELA, "modelos": {"x": {"entrada_micro_usd_por_milhao": ruim, "saida_micro_usd_por_milhao": 1}}}
    with pytest.raises(ValueError):
        TabelaPrecos.de_dict(t)


def test_exemplo_do_repositorio_e_recusado_ate_o_dono_preencher():
    exemplo = Path(__file__).resolve().parents[1] / "app" / "gateway" / "precos.exemplo.json"
    with pytest.raises(ValueError):
        TabelaPrecos.de_arquivo(exemplo)
    assert set(TabelaPrecos.de_arquivo(exemplo, permitir_zero=True).precos) == {"haiku", "sonnet", "opus"}


def test_ler_de_arquivo(tmp_path):
    p = tmp_path / "precos.json"
    p.write_text(json.dumps(TABELA), encoding="utf-8")
    assert TabelaPrecos.de_arquivo(p).fonte == "teste"
    with pytest.raises(ValueError):
        TabelaPrecos.de_arquivo(tmp_path / "nao_existe.json")


def test_dolares_sem_float():
    assert dolares(12_345_678) == "12.34" and dolares(5) == "0.00" and dolares(1_000_000) == "1.00"
