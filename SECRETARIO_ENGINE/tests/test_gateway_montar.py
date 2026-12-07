"""F2, Tarefa 7: montagem pelo gateway.toml e pelo ambiente."""
import json
import logging
import shutil
from pathlib import Path

import pytest

from app.gateway.contrato import GatewayErro, PedidoIA
from app.gateway.livro import LivroMemoria
from app.gateway.montar import montar_gateway

PASTA_GW = Path(__file__).resolve().parents[1] / "app" / "gateway"
ADMIN, OUTRO = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"
CHAVE = "sk-falsa-QUE-NAO-PODE-VAZAR"
PRECOS = {"fonte": "teste", "conferido_em": "2026-12-04", "modelos": {
    m: {"entrada_micro_usd_por_milhao": 1_000_000, "saida_micro_usd_por_milhao": 1_000_000}
    for m in ("haiku", "sonnet", "opus")}}


def preparar(tmp_path, **troca):
    """Copia o exemplo do repositório e preenche os números (o que o dono faz com a saída do script)."""
    texto = (PASTA_GW / "gateway.exemplo.toml").read_text(encoding="utf-8")
    numeros = {"por_minuto = 0": "por_minuto = 10", "teto_dia = 0": "teto_dia = 200",
               "limite_micro_usd = 0": "limite_micro_usd = 5000000", "mensal_micro_usd = 0": "mensal_micro_usd = 1000000",
               'haiku = "PREENCHER"': 'haiku = "id-haiku"', 'sonnet = "PREENCHER"': 'sonnet = "id-sonnet"',
               'opus = "PREENCHER"': 'opus = "id-opus"'}
    for a, b in {**numeros, **troca}.items():
        texto = texto.replace(a, b)
    (tmp_path / "gateway.toml").write_text(texto, encoding="utf-8")
    (tmp_path / "precos.json").write_text(json.dumps(PRECOS), encoding="utf-8")
    return tmp_path / "gateway.toml"


class Transporte:
    def __init__(self):
        self.pedidos = []

    def __call__(self, metodo, url, cab, corpo):
        self.pedidos.append(corpo)
        return 200, json.dumps({"content": [{"type": "text", "text": "resposta com SEGREDO"}],
                                "usage": {"input_tokens": 10, "output_tokens": 2}}).encode()


def pedido(dono, texto="oi"):
    return PedidoIA.model_validate({"papel": "secretario", "dono": dono, "espaco": E, "op_id": "REQ-1", "texto": texto})


def test_monta_com_o_exemplo_e_precos_de_teste(tmp_path, relogio):
    gw = montar_gateway(preparar(tmp_path), {}, LivroMemoria(relogio), cli=None, avisar_dono=print, relogio=relogio)
    assert gw.modelos_por_papel["maestro_revisor"] == "sonnet"
    with pytest.raises(GatewayErro) as e:  # API desligada no exemplo e sem admin: ninguém é atendido
        gw.chamar(pedido(OUTRO))
    assert e.value.codigo == "sem_ia"


def test_exemplo_sem_numeros_recusa_montar(tmp_path, relogio):
    shutil.copy(PASTA_GW / "gateway.exemplo.toml", tmp_path / "gateway.toml")
    (tmp_path / "precos.json").write_text(json.dumps(PRECOS), encoding="utf-8")
    with pytest.raises(ValueError, match="calcular_cota"):
        montar_gateway(tmp_path / "gateway.toml", {}, LivroMemoria(relogio), None, print, relogio)


def test_sem_admin_id_claude_code_fica_desligado(tmp_path, relogio):
    gw = montar_gateway(preparar(tmp_path), {"ORQUESTRIA_ADMIN_ID": "nao-e-uuid"}, LivroMemoria(relogio),
                        cli=object(), avisar_dono=print, relogio=relogio)
    assert [t.nome for t in gw.tomadas] == ["api_anthropic"] and gw.admin_id is None


def test_com_admin_id_so_o_admin_tem_claude_code(tmp_path, relogio):
    gw = montar_gateway(preparar(tmp_path), {"ORQUESTRIA_ADMIN_ID": ADMIN.upper()}, LivroMemoria(relogio),
                        cli=object(), avisar_dono=print, relogio=relogio, pasta_temporaria=tmp_path / "tmp")
    assert [t.nome for t in gw.tomadas] == ["claude_code", "api_anthropic"] and gw.admin_id == ADMIN


def test_api_ligada_sem_chave_nao_quebra_mas_fica_indisponivel(tmp_path, relogio):
    gw = montar_gateway(preparar(tmp_path, **{"api_ligada = false": "api_ligada = true"}), {},
                        LivroMemoria(relogio), None, print, relogio)
    with pytest.raises(GatewayErro) as e:
        gw.chamar(pedido(OUTRO))
    assert e.value.codigo == "sem_ia"


def test_api_ligada_precisa_dos_ids_dos_modelos(tmp_path, relogio):
    cfg = preparar(tmp_path, **{"api_ligada = false": "api_ligada = true"})
    texto = cfg.read_text(encoding="utf-8")
    cfg.write_text(texto.replace('haiku = "id-haiku"', 'haiku = ""'), encoding="utf-8")
    with pytest.raises(ValueError, match="modelos_api"):
        montar_gateway(cfg, {}, LivroMemoria(relogio), None, print, relogio)


def test_nada_de_texto_nem_chave_no_registro(tmp_path, relogio, caplog):
    caplog.set_level(logging.DEBUG)
    livro, transporte = LivroMemoria(relogio), Transporte()
    gw = montar_gateway(preparar(tmp_path, **{"api_ligada = false": "api_ligada = true"}),
                        {"ANTHROPIC_API_KEY": CHAVE}, livro, None, print, relogio, transporte_api=transporte)
    r = gw.chamar(pedido(OUTRO, texto="meu SEGREDO de família"))
    assert r.tomada == "api_anthropic" and len(transporte.pedidos) == 1
    gravado = json.dumps(livro.linhas, default=str) + caplog.text
    assert "SEGREDO" not in gravado and CHAVE not in gravado


def test_precos_com_caminho_relativo_ao_arquivo(tmp_path, relogio):
    sub = tmp_path / "conf"
    sub.mkdir()
    cfg = preparar(sub)
    gw = montar_gateway(cfg, {}, LivroMemoria(relogio), None, print, relogio)
    assert gw.precos.fonte == "teste"
