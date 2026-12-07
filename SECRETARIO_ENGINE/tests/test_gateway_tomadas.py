"""F2, Tarefa 6: tomadas Claude Code, API Anthropic (desligada por padrão) e falsa. Nenhuma chamada real."""
import base64
import json

import pytest

from app.agents.claude_cli import ClaudeErro, Resposta
from app.gateway.contrato import GatewayErro, Imagem, PedidoIA
from app.gateway.tomadas import TomadaApiAnthropic, TomadaClaudeCode, TomadaFalsa

A = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"
CHAVE = "chave-falsa-de-teste-NAO-PODE-VAZAR"


def pedido(**kw):
    return PedidoIA.model_validate({"papel": "secretario", "dono": A, "espaco": E, "op_id": "REQ-20261204-0001",
                                    "texto": "leia isto", **kw})


class CliFalso:
    def __init__(self, erro=None, texto="feito"):
        self.chamadas = []
        self.erro = erro
        self.texto = texto
        self.vistos = []

    def executar(self, prompt, modelo, pasta, **kw):
        self.chamadas.append((prompt, modelo, pasta, kw))
        self.vistos = sorted(p.name for p in pasta.iterdir())
        if self.erro:
            raise self.erro
        return Resposta(texto=self.texto, session_id=None, num_turns=1, duration_ms=1, custo_usd=0.0, modelo=modelo,
                        bruto={"usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 7}})


# ---- Claude Code ------------------------------------------------------------------------------------------------------
def test_claude_code_sem_ferramentas_sem_sessao_e_conta_tokens(tmp_path):
    cli = CliFalso()
    r = TomadaClaudeCode(cli, tmp_path).chamar(pedido(sistema="seja breve"), "haiku", 100)
    prompt, modelo, pasta, kw = cli.chamadas[0]
    assert (r.texto, r.tokens_entrada, r.tokens_saida) == ("feito", 15, 7)  # entrada inclui o cache lido
    assert modelo == "haiku" and kw["ferramentas"] == () and kw["salvar_sessao"] is False
    assert kw["sistema"] == "seja breve"
    assert not pasta.exists()  # pasta temporária apagada


def test_imagem_some_da_pasta_temporaria_depois(tmp_path):
    cli = CliFalso(erro=ClaudeErro("tempo_esgotado", "demorou"))
    img = Imagem(tipo_mime="image/jpeg", dados=b"\xff\xd8foto")
    with pytest.raises(GatewayErro) as e:
        TomadaClaudeCode(cli, tmp_path).chamar(pedido(imagens=[img]), "haiku", 100)
    assert e.value.codigo == "provedor_fora"
    prompt, _, pasta, kw = cli.chamadas[0]
    assert cli.vistos == ["imagem_1.jpg"] and kw["ferramentas"] == ("Read",) and "imagem_1.jpg" in prompt
    assert not pasta.exists() and list(tmp_path.iterdir()) == []  # mesmo com erro no meio


def test_cota_do_claude_code_vira_provedor_fora(tmp_path):
    with pytest.raises(GatewayErro) as e:
        TomadaClaudeCode(CliFalso(erro=ClaudeErro("cota", "usage limit", cota=True)), tmp_path).chamar(
            pedido(), "haiku", 100)
    assert e.value.codigo == "provedor_fora"


def test_op_id_nao_vira_caminho(tmp_path):
    cli = CliFalso()
    TomadaClaudeCode(cli, tmp_path).chamar(pedido(op_id="../../fora"), "haiku", 100)
    assert cli.chamadas[0][2].parent == tmp_path


# ---- API Anthropic -------------------------------------------------------------------------------------------------
class TransporteFalso:
    def __init__(self, status=200, corpo=None, erro=None):
        self.pedidos = []
        self.status = status
        self.corpo = corpo if corpo is not None else {
            "content": [{"type": "text", "text": "olá"}], "usage": {"input_tokens": 20, "output_tokens": 3}}
        self.erro = erro

    def __call__(self, metodo, url, cab, corpo):
        self.pedidos.append((metodo, url, cab, json.loads(corpo)))
        if self.erro:
            raise self.erro
        return self.status, json.dumps(self.corpo).encode()


def _api(transporte, ligada=True, env=None):
    return TomadaApiAnthropic(env if env is not None else {"ANTHROPIC_API_KEY": CHAVE}, ligada=ligada,
                              modelos_api={"haiku": "id-oficial-do-haiku"}, transporte=transporte)


def test_api_desligada_nao_manda_nada():
    t = TransporteFalso()
    api = _api(t, ligada=False)
    assert api.disponivel() is False
    with pytest.raises(GatewayErro) as e:
        api.chamar(pedido(), "haiku", 100)
    assert e.value.codigo == "sem_ia" and t.pedidos == []


def test_api_ligada_sem_chave_fica_indisponivel():
    assert _api(TransporteFalso(), env={}).disponivel() is False
    assert _api(TransporteFalso(), env={"ANTHROPIC_API_KEY": "  "}).disponivel() is False


def test_api_monta_o_pedido_e_le_o_uso():
    t = TransporteFalso()
    r = _api(t).chamar(pedido(sistema="sis"), "haiku", 321)
    metodo, url, cab, corpo = t.pedidos[0]
    assert metodo == "POST" and url.endswith("/v1/messages") and cab["x-api-key"] == CHAVE
    assert corpo["model"] == "id-oficial-do-haiku" and corpo["max_tokens"] == 321 and corpo["system"] == "sis"
    assert corpo["messages"][0]["content"][-1] == {"type": "text", "text": "leia isto"}
    assert (r.texto, r.tokens_entrada, r.tokens_saida) == ("olá", 20, 3)


def test_imagem_vai_em_base64_na_api():
    t = TransporteFalso()
    _api(t).chamar(pedido(imagens=[Imagem(tipo_mime="image/png", dados=b"PNG"),
                                   Imagem(tipo_mime="application/pdf", dados=b"%PDF")]), "haiku", 100)
    blocos = t.pedidos[0][3]["messages"][0]["content"]
    assert blocos[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                     "data": base64.b64encode(b"PNG").decode()}}
    assert blocos[1]["type"] == "document" and blocos[1]["source"]["media_type"] == "application/pdf"


def test_json_schema_vai_como_instrucao():
    t = TransporteFalso()
    _api(t).chamar(pedido(json_schema={"type": "object", "required": ["x"]}), "haiku", 100)
    assert "JSON" in t.pedidos[0][3]["system"] and '"required"' in t.pedidos[0][3]["system"]


@pytest.mark.parametrize("status", [429, 500, 529, 400, 401])
def test_erro_http_vira_provedor_fora_sem_vazar(status):
    with pytest.raises(GatewayErro) as e:
        _api(TransporteFalso(status=status, corpo={"error": {"message": CHAVE}})).chamar(pedido(), "haiku", 100)
    assert e.value.codigo == "provedor_fora" and CHAVE not in str(e.value)


def test_rede_caida_vira_provedor_fora_sem_vazar():
    with pytest.raises(GatewayErro) as e:
        _api(TransporteFalso(erro=OSError(f"falhou com {CHAVE}"))).chamar(pedido(), "haiku", 100)
    assert e.value.codigo == "provedor_fora" and CHAVE not in str(e.value) and e.value.__cause__ is None


def test_modelo_fora_da_tabela_api():
    with pytest.raises(GatewayErro) as e:
        _api(TransporteFalso()).chamar(pedido(), "opus", 100)
    assert e.value.codigo == "sem_preco"


# ---- Falsa -----------------------------------------------------------------------------------------------------------
def test_tomada_falsa_responde_em_ordem_e_guarda():
    f = TomadaFalsa(["um", GatewayErro("provedor_fora"), lambda p, m: f"{m}:{p.texto}"])
    assert f.chamar(pedido(), "haiku", 1).texto == "um"
    with pytest.raises(GatewayErro):
        f.chamar(pedido(), "haiku", 1)
    assert f.chamar(pedido(), "haiku", 1).texto == "haiku:leia isto"
    assert f.chamar(pedido(), "haiku", 1).texto == "haiku:leia isto"  # repete a última
    assert len(f.pedidos) == 4
