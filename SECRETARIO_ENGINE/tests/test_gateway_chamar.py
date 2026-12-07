"""F2, Tarefa 6: Gateway.chamar (escolha da tomada, trava, cota, custo com papel, JSON)."""
import json

import pytest

from app.gateway.contrato import GatewayErro, PedidoIA
from app.gateway.cota import CotaMaestro, EstimativaMaestro
from app.gateway.gateway import Gateway, conferir_json
from app.gateway.livro import LivroMemoria
from app.gateway.precos import TabelaPrecos
from app.gateway.tomadas import TomadaFalsa
from app.gateway.trava import AlertaDono, TravaAbuso

ADMIN, OUTRO = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"
PRECOS = TabelaPrecos.de_dict({"fonte": "teste", "conferido_em": "2026-12-04", "modelos": {
    m: {"entrada_micro_usd_por_milhao": 1_000_000, "saida_micro_usd_por_milhao": 2_000_000}
    for m in ("haiku", "sonnet", "opus")}})
MODELOS = {"secretario": "haiku", "maestro_planejador": "opus", "maestro_executor": "haiku",
           "maestro_revisor": "sonnet"}


class TomadaNomeada(TomadaFalsa):
    def __init__(self, nome, disponivel=True, **kw):
        super().__init__(**kw)
        self.nome = nome
        self._disp = disponivel

    def disponivel(self):
        return self._disp


def montar(relogio, tomadas, cota=10_000, por_minuto=100, teto_dia=1000, limite_alerta=10**9, avisos=None):
    livro = LivroMemoria(relogio)
    gw = Gateway(tomadas, PRECOS, livro, TravaAbuso(livro, relogio, por_minuto, teto_dia),
                 AlertaDono(livro, relogio, limite_alerta, (avisos if avisos is not None else []).append),
                 CotaMaestro(livro, PRECOS, relogio, lambda d: cota), ADMIN, MODELOS, relogio)
    return gw, livro


def pedido(dono=ADMIN, papel="secretario", **kw):
    return PedidoIA.model_validate({"papel": papel, "dono": dono, "espaco": E, "op_id": "REQ-20261204-0001",
                                    "texto": "SEGREDO do usuário", **kw})


def test_admin_usa_claude_code(relogio):
    cc, api = TomadaNomeada("claude_code"), TomadaNomeada("api_anthropic")
    gw, _ = montar(relogio, [cc, api])
    r = gw.chamar(pedido())
    assert r.tomada == "claude_code" and len(cc.pedidos) == 1 and api.pedidos == []


def test_usuario_comum_nunca_usa_claude_code(relogio):
    cc, api = TomadaNomeada("claude_code"), TomadaNomeada("api_anthropic", disponivel=False)
    gw, livro = montar(relogio, [cc, api])
    with pytest.raises(GatewayErro) as e:
        gw.chamar(pedido(dono=OUTRO))
    assert e.value.codigo == "sem_ia" and cc.pedidos == [] and livro.linhas == []


def test_usuario_comum_vai_para_a_api_quando_ligada(relogio):
    cc, api = TomadaNomeada("claude_code"), TomadaNomeada("api_anthropic")
    gw, _ = montar(relogio, [cc, api])
    assert gw.chamar(pedido(dono=OUTRO)).tomada == "api_anthropic" and cc.pedidos == []


def test_sem_admin_configurado_ninguem_usa_claude_code(relogio):
    cc = TomadaNomeada("claude_code")
    livro = LivroMemoria(relogio)
    gw = Gateway([cc], PRECOS, livro, TravaAbuso(livro, relogio, 10, 10), None,
                 CotaMaestro(livro, PRECOS, relogio, lambda d: 1), None, MODELOS, relogio)
    with pytest.raises(GatewayErro):
        gw.chamar(pedido())
    assert cc.pedidos == []


def test_admin_cai_na_api_se_a_claude_code_estiver_fora(relogio):
    gw, _ = montar(relogio, [TomadaNomeada("claude_code", disponivel=False), TomadaNomeada("api_anthropic")])
    assert gw.chamar(pedido()).tomada == "api_anthropic"


def test_custo_registrado_com_papel(relogio):
    gw, livro = montar(relogio, [TomadaNomeada("claude_code", tokens=(100, 50))])
    r = gw.chamar(pedido(papel="maestro_revisor"))
    assert (r.modelo, r.custo_micro_usd) == ("sonnet", 200)  # 100*1 + 50*2
    linha = livro.linhas[0]
    assert (linha["papel"], linha["provedor"], linha["modelo"], linha["custo_micro_usd"]) == (
        "maestro_revisor", "claude_code", "sonnet", 200)


def test_modelo_pedido_sem_preco_nao_chama(relogio):
    cc = TomadaNomeada("claude_code")
    gw, livro = montar(relogio, [cc])
    with pytest.raises(GatewayErro) as e:
        gw.chamar(pedido(modelo="inventado"))
    assert e.value.codigo == "sem_preco" and cc.pedidos == [] and livro.linhas == []


def test_trava_barra_o_secretario_antes_de_chamar(relogio):
    cc = TomadaNomeada("claude_code")
    gw, _ = montar(relogio, [cc], por_minuto=2)
    gw.chamar(pedido())
    gw.chamar(pedido())
    with pytest.raises(GatewayErro) as e:
        gw.chamar(pedido())
    assert e.value.codigo == "devagar" and len(cc.pedidos) == 2


def test_trava_nao_vale_para_o_maestro(relogio):
    gw, _ = montar(relogio, [TomadaNomeada("claude_code")], por_minuto=1)
    for _ in range(3):
        gw.chamar(pedido(papel="maestro_executor"))


def test_maestro_sem_cota_nao_chama(relogio):
    cc = TomadaNomeada("claude_code", tokens=(100, 0))
    gw, _ = montar(relogio, [cc], cota=150)
    gw.chamar(pedido(papel="maestro_executor"))
    gw.chamar(pedido(papel="maestro_executor"))  # 200 ≥ 150: a próxima não sai
    with pytest.raises(GatewayErro) as e:
        gw.chamar(pedido(papel="maestro_planejador"))
    assert e.value.codigo == "cota_maestro" and len(cc.pedidos) == 2
    gw.chamar(pedido(papel="secretario"))  # o Secretário não tem cota


def test_alerta_avisa_o_dono(relogio):
    avisos = []
    gw, _ = montar(relogio, [TomadaNomeada("claude_code", tokens=(100, 0))], limite_alerta=150, avisos=avisos)
    gw.chamar(pedido())
    assert avisos == []
    gw.chamar(pedido())
    gw.chamar(pedido())
    assert len(avisos) == 1


def test_falha_da_tomada_anotada_sem_custo(relogio):
    gw, livro = montar(relogio, [TomadaNomeada("claude_code", respostas=[GatewayErro("provedor_fora")])])
    with pytest.raises(GatewayErro):
        gw.chamar(pedido())
    assert livro.linhas[0]["custo_micro_usd"] == 0 and livro.linhas[0]["tokens_entrada"] == 0


def test_erro_inesperado_da_tomada_vira_provedor_fora(relogio):
    gw, _ = montar(relogio, [TomadaNomeada("claude_code", respostas=[RuntimeError("bug interno")])])
    with pytest.raises(GatewayErro) as e:
        gw.chamar(pedido())
    assert e.value.codigo == "provedor_fora" and "bug" not in e.value.frase


ESQUEMA = {"type": "object", "required": ["tipo"], "properties": {"tipo": {"type": "string", "enum": ["a", "b"]},
                                                                  "n": {"type": "integer"}}}


def test_json_valido_passa(relogio):
    gw, _ = montar(relogio, [TomadaNomeada("claude_code", respostas=['{"tipo": "a", "n": 2}'])])
    assert json.loads(gw.chamar(pedido(json_schema=ESQUEMA)).texto)["tipo"] == "a"


def test_json_invalido_vira_resposta_invalida_e_registra_custo(relogio):
    for ruim in ("não é json", '{"n": 1}', '{"tipo": "c"}', '{"tipo": "a", "n": "dois"}'):
        gw, livro = montar(relogio, [TomadaNomeada("claude_code", respostas=[ruim], tokens=(10, 10))])
        with pytest.raises(GatewayErro) as e:
            gw.chamar(pedido(json_schema=ESQUEMA))
        assert e.value.codigo == "resposta_invalida" and livro.linhas[0]["custo_micro_usd"] == 30


def test_estimar_preenche_o_modelo_do_papel(relogio):
    gw, _ = montar(relogio, [TomadaNomeada("claude_code")], cota=1000)
    est = EstimativaMaestro(itens=[{"papel": "maestro_planejador", "tokens_entrada": 100, "tokens_saida": 0}])
    assert gw.estimar_maestro(OUTRO, est).custo_pct == 10  # opus: 100 micro de 1000
    assert gw.situacao_cota(OUTRO).restante_pct == 100


def test_gateway_recusa_montar_sem_modelo_ou_sem_preco(relogio):
    livro = LivroMemoria(relogio)
    base = dict(tomadas=[], precos=PRECOS, livro=livro, trava=TravaAbuso(livro, relogio, 1, 1), alerta=None,
                cota=CotaMaestro(livro, PRECOS, relogio, lambda d: 1), admin_id=None, relogio=relogio)
    with pytest.raises(ValueError, match="maestro_revisor"):
        Gateway(modelos_por_papel={k: v for k, v in MODELOS.items() if k != "maestro_revisor"}, **base)
    with pytest.raises(ValueError, match="sem preço"):
        Gateway(modelos_por_papel={**MODELOS, "secretario": "inventado"}, **base)


def test_conferir_json_aninhado():
    conferir_json({"itens": [{"x": 1}]}, {"type": "object", "properties": {"itens": {
        "type": "array", "items": {"type": "object", "required": ["x"]}}}})
    with pytest.raises(ValueError):
        conferir_json({"itens": [{}]}, {"type": "object", "properties": {"itens": {
            "type": "array", "items": {"type": "object", "required": ["x"]}}}})
    with pytest.raises(ValueError):
        conferir_json(True, {"type": "integer"})
