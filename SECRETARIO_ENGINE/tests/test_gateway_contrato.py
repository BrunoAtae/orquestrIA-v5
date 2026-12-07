"""F2, Tarefa 1: contrato do Gateway."""
import pytest
from pydantic import ValidationError

from app.gateway.contrato import FRASES, GatewayErro, Imagem, PedidoIA, RespostaIA

A = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"
PEDIDO_OK = {"papel": "secretario", "dono": A, "espaco": E, "op_id": "REQ-20261204-0001", "texto": "oi"}


def test_pedido_valido():
    p = PedidoIA.model_validate(PEDIDO_OK)
    assert p.papel == "secretario" and p.imagens == [] and p.modelo is None


def test_pedido_recusa_campo_extra():
    with pytest.raises(ValidationError):
        PedidoIA.model_validate({**PEDIDO_OK, "chave_api": "x"})


def test_imagem_acima_de_5mb_recusada():
    with pytest.raises(ValidationError):
        Imagem(tipo_mime="image/png", dados=b"x" * (5 * 1024 * 1024 + 1))
    assert Imagem(tipo_mime="image/png", dados=b"x" * 10).tipo_mime == "image/png"


def test_imagem_de_tipo_estranho_recusada():
    with pytest.raises(ValidationError):
        Imagem(tipo_mime="image/gif", dados=b"x")


def test_papel_fora_da_lista_recusado():
    with pytest.raises(ValidationError):
        PedidoIA.model_validate({**PEDIDO_OK, "papel": "qualquer"})


@pytest.mark.parametrize("campo", ["dono", "espaco"])
def test_dono_e_espaco_precisam_ser_uuid(campo):
    with pytest.raises(ValidationError):
        PedidoIA.model_validate({**PEDIDO_OK, campo: "fulano"})


def test_texto_vazio_recusado():
    with pytest.raises(ValidationError):
        PedidoIA.model_validate({**PEDIDO_OK, "texto": ""})


def test_erro_tem_frase_em_portugues():
    e = GatewayErro("devagar")
    assert e.frase == "Não consegui entender agora; tente em alguns minutos." and str(e) == e.frase
    assert GatewayErro("limite_do_dia").frase == e.frase  # a trava é invisível: mesma frase, sem número
    assert "cota" in GatewayErro("cota_maestro").frase and "versão mais simples" in GatewayErro("cota_maestro").frase
    assert all(f and "Traceback" not in f for f in FRASES.values())


def test_codigo_de_erro_desconhecido():
    with pytest.raises(ValueError):
        GatewayErro("inventado")


def test_resposta_nao_aceita_custo_negativo():
    with pytest.raises(ValidationError):
        RespostaIA(texto="x", modelo="haiku", tomada="falsa", tokens_entrada=1, tokens_saida=1, custo_micro_usd=-1)
