"""F2, Tarefa 8: script da cota. Números pequenos e redondos, inventados para o teste (nada de preço real)."""
import json
import tomllib
from pathlib import Path

import pytest

from app.gateway.calcular_cota import calcular, main
from app.gateway.precos import TabelaPrecos

PASTA_GW = Path(__file__).resolve().parents[1] / "app" / "gateway"
# 1 token = 1 micro-dólar, entrada e saída
PRECOS_DICT = {"fonte": "teste", "conferido_em": "2026-12-04", "modelos": {
    m: {"entrada_micro_usd_por_milhao": 1_000_000, "saida_micro_usd_por_milhao": 1_000_000}
    for m in ("haiku", "sonnet", "opus")}}
PARAM = {
    "precos": "precos.json", "contribuicao_mensal_reais": "10", "dolar_em_reais": "5", "fracao_para_ia": "0.5",
    "usuarios": 4, "folga_trava": 5, "folga_alerta": "2",
    "haiku": {"modelo": "haiku", "tokens_entrada": 900, "tokens_saida": 100, "chamadas_normais_por_dia": 10,
              "pico_normal_por_minuto": 2},
    "trabalhos_maestro": {"relatorio": {"estimado": False, "chamadas": [
        {"modelo": "opus", "tokens_entrada": 50_000, "tokens_saida": 10_000},
        {"modelo": "sonnet", "tokens_entrada": 30_000, "tokens_saida": 10_000}]}},
}


def test_conta_bate_com_calculo_manual():
    r = calcular(PARAM, TabelaPrecos.de_dict(PRECOS_DICT))
    # orçamento = 10 × 0,5 ÷ 5 = US$ 1 = 1.000.000; Haiku = 1.000 por chamada × 10 × 30 = 300.000
    assert r["contas"] == {"orcamento_ia_usuario_micro_usd": 1_000_000,
                           "secretario_normal_usuario_mes_micro_usd": 300_000, "custo_chamada_haiku_micro_usd": 1_000}
    assert r["cota"]["mensal_micro_usd"] == 700_000
    assert r["trava"] == {"por_minuto": 10, "teto_dia": 50}
    assert r["alerta"]["limite_micro_usd"] == 2_400_000  # 4 × 300.000 × 2
    t = r["trabalhos"]["relatorio"]  # 60.000 + 40.000 = 100.000 → 100.000/700.000 = 14,28% → 15%
    assert t == {"custo_micro_usd": 100_000, "custo_pct_da_cota": 15, "cabem_no_mes": 7, "estimado": False}


def test_recusa_preco_zero(tmp_path):
    zero = {**PRECOS_DICT, "modelos": {**PRECOS_DICT["modelos"], "haiku": {"entrada_micro_usd_por_milhao": 0,
                                                                            "saida_micro_usd_por_milhao": 0}}}
    (tmp_path / "precos.json").write_text(json.dumps(zero), encoding="utf-8")
    (tmp_path / "p.json").write_text(json.dumps(PARAM), encoding="utf-8")
    assert main(["--entrada", str(tmp_path / "p.json")]) == 2


@pytest.mark.parametrize("chave", ["contribuicao_mensal_reais", "dolar_em_reais", "usuarios", "haiku",
                                   "trabalhos_maestro", "folga_trava"])
def test_recusa_parametro_faltando(chave):
    with pytest.raises(ValueError):
        calcular({k: v for k, v in PARAM.items() if k != chave}, TabelaPrecos.de_dict(PRECOS_DICT))


def test_recusa_quando_nao_cobre_o_secretario():
    caro = {**PARAM, "haiku": {**PARAM["haiku"], "chamadas_normais_por_dia": 1000}}
    with pytest.raises(ValueError, match="não cobre"):
        calcular(caro, TabelaPrecos.de_dict(PRECOS_DICT))


def test_exemplo_do_repositorio_nao_calcula_sem_preencher(tmp_path):
    (tmp_path / "precos.json").write_text(json.dumps(PRECOS_DICT), encoding="utf-8")
    exemplo = json.loads((PASTA_GW / "parametros_cota.exemplo.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError):
        calcular(exemplo, TabelaPrecos.de_dict(PRECOS_DICT))


def test_saida_tem_todas_as_chaves_do_gateway_toml(tmp_path, capsys):
    (tmp_path / "precos.json").write_text(json.dumps(PRECOS_DICT), encoding="utf-8")
    (tmp_path / "p.json").write_text(json.dumps(PARAM), encoding="utf-8")
    assert main(["--entrada", str(tmp_path / "p.json"), "--saida", str(tmp_path / "r.json")]) == 0
    r = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    exemplo = tomllib.loads((PASTA_GW / "gateway.exemplo.toml").read_text(encoding="utf-8"))
    for secao in ("trava", "alerta", "cota"):
        numericas = {k for k, v in exemplo[secao].items() if isinstance(v, int) and not isinstance(v, bool)}
        assert numericas <= set(r[secao]), secao
    texto = capsys.readouterr().out
    assert "mensal_micro_usd = 700000" in texto and "15%" in texto and "medido" in texto
