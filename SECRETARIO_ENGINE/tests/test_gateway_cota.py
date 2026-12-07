"""F2, Tarefa 5: cota mensal do Maestro e estimativa em porcentagem. Preços inventados e redondos."""
import pytest
from pydantic import ValidationError

from app.gateway.contrato import GatewayErro
from app.gateway.cota import CotaMaestro, EstimativaMaestro
from app.gateway.livro import LivroMemoria
from app.gateway.precos import TabelaPrecos

A, B = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"
# 1 token = 1 micro-dólar na entrada e na saída: fica fácil conferir de cabeça nos testes
PRECOS = TabelaPrecos.de_dict({"fonte": "teste", "conferido_em": "2026-12-04", "modelos": {
    "opus": {"entrada_micro_usd_por_milhao": 1_000_000, "saida_micro_usd_por_milhao": 1_000_000}}})
COTA = 1000


def _cota(relogio, livro, **kw):
    return CotaMaestro(livro, PRECOS, relogio, lambda dono: COTA, **kw)


def _est(tokens):
    return EstimativaMaestro(itens=[{"papel": "maestro_executor", "modelo": "opus", "tokens_entrada": tokens,
                                     "tokens_saida": 0}])


def _gastar(livro, dono, valor, papel="maestro_executor"):
    livro.custo("REQ-1", dono, E, "falsa", "opus", valor, 0, valor, papel=papel)


def test_estimativa_em_porcentagem_inteira_para_cima(relogio):
    cota = _cota(relogio, LivroMemoria(relogio))
    r = cota.estimar(A, _est(151))  # 15,1% → 16%
    assert (r.custo_pct, r.cabe, r.restante_pct_depois) == (16, True, 84)
    assert cota.estimar(A, _est(150)).custo_pct == 15


def test_nao_cabe_quando_passa(relogio):
    livro = LivroMemoria(relogio)
    cota = _cota(relogio, livro)
    _gastar(livro, A, 900)
    r = cota.estimar(A, _est(150))
    assert r.cabe is False and r.custo_pct == 15 and r.restante_pct_depois == 0
    assert cota.estimar(A, _est(100)).cabe is True  # exatamente no limite cabe
    assert cota.estimar(B, _est(150)).cabe is True  # o gasto de A não é de B


def test_maestro_sem_cota_nao_chama(relogio):
    livro = LivroMemoria(relogio)
    cota = _cota(relogio, livro)
    cota.conferir_antes_de_chamar(A)
    _gastar(livro, A, 1000)
    with pytest.raises(GatewayErro) as e:
        cota.conferir_antes_de_chamar(A)
    assert e.value.codigo == "cota_maestro" and "versão mais simples" in e.value.frase
    assert cota.situacao(A).model_dump() == {"usado_pct": 100, "restante_pct": 0}


def test_secretario_nao_gasta_cota_do_maestro(relogio):
    livro = LivroMemoria(relogio)
    cota = _cota(relogio, livro)
    _gastar(livro, A, 5000, papel="secretario")
    cota.conferir_antes_de_chamar(A)
    assert cota.situacao(A).usado_pct == 0


def test_todos_os_papeis_do_maestro_contam(relogio):
    livro = LivroMemoria(relogio)
    for papel in ("maestro_planejador", "maestro_executor", "maestro_revisor"):
        _gastar(livro, A, 100, papel=papel)
    assert _cota(relogio, livro).situacao(A).usado_pct == 30


def test_cota_volta_no_mes_seguinte(relogio):
    livro = LivroMemoria(relogio)
    cota = _cota(relogio, livro)
    _gastar(livro, A, 1000)
    relogio.andar(days=10)  # 24/11 → 04/12
    cota.conferir_antes_de_chamar(A)
    assert cota.situacao(A).restante_pct == 100


def test_usuario_sem_cota_definida_nao_usa_o_maestro(relogio):
    cota = CotaMaestro(LivroMemoria(relogio), PRECOS, relogio, lambda dono: 0)
    with pytest.raises(GatewayErro):
        cota.conferir_antes_de_chamar(A)
    assert cota.estimar(A, _est(1)).cabe is False


def test_admin_sem_cota_so_quando_ligado(relogio):
    livro = LivroMemoria(relogio)
    _gastar(livro, A, 5000)
    _cota(relogio, livro, admin_id=A, admin_sem_cota=True).conferir_antes_de_chamar(A)
    with pytest.raises(GatewayErro):
        _cota(relogio, livro, admin_id=A, admin_sem_cota=False).conferir_antes_de_chamar(A)


def test_estimativa_so_aceita_papeis_do_maestro():
    with pytest.raises(ValidationError):
        EstimativaMaestro(itens=[{"papel": "secretario", "modelo": "opus", "tokens_entrada": 1, "tokens_saida": 1}])
