"""F5, Tarefa 5: Nível 2, frase confusa pelo Haiku via Gateway (aqui, um Gateway de mentira)."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.contracts import Status, TaskType
from app.core.registros import RegistrosMemoria
from app.secretario.gateway_ia import GatewayErro
from app.secretario.interpretar_ia import InterpretacaoErro, interpretar
from tests.nuvem_api import HA, A, E, nuvem  # noqa: F401 - fixture

SP = ZoneInfo("America/Sao_Paulo")
AGORA = datetime(2026, 12, 4, 10, 0, tzinfo=SP)


class GatewayFalso:
    def __init__(self, resposta="", erro=None):
        self.resposta, self.erro = resposta, erro
        self.chamadas = []

    def pedir(self, **kw):
        self.chamadas.append(kw)
        if self.erro:
            raise self.erro
        return self.resposta if isinstance(self.resposta, str) else json.dumps(self.resposta)


def test_haiku_devolve_intencao_valida():
    gw = GatewayFalso({"tipo": "sec_compras_adicionar", "payload": {"itens": ["leite", "ovos"]}})
    i = interpretar("ah, e põe aí aquele leite e uns ovos", A, E, AGORA, gw)
    assert i.tipo is TaskType.SEC_COMPRAS_ADICIONAR and i.payload == {"itens": ["leite", "ovos"]}
    chamada = gw.chamadas[0]
    assert chamada["papel"] == "secretario" and chamada["dono"] == A and chamada["espaco"] == E
    assert "ah, e põe aí" in chamada["texto"] and "JSON" in chamada["sistema"]


def test_tipo_fora_da_lista_e_recusado():
    for tipo in ("enviar_email", "conversa_nuvem", "test_approval", "sec_inventado"):
        gw = GatewayFalso({"tipo": tipo, "payload": {}})
        assert interpretar("manda um email pro chefe", A, E, AGORA, gw) is None


def test_json_quebrado_vira_nao_entendi():
    for ruim in ("não é json", '{"tipo": "sec_nota_anotar"', '{"tipo": "sec_nota_anotar", "payload": {"x": 1}}',
                 '{"tipo": "sec_nota_anotar", "payload": {}, "dono": "outro"}', "[]"):
        assert interpretar("qualquer coisa", A, E, AGORA, GatewayFalso(ruim)) is None


def test_resposta_sem_tipo_vira_pergunta():
    i = interpretar("e aquilo?", A, E, AGORA, GatewayFalso({"tipo": None, "resposta": "Aquilo o quê?"}))
    assert i.tipo is None and i.pergunta == "Aquilo o quê?"


def test_json_em_bloco_de_codigo_e_aceito():
    gw = GatewayFalso('```json\n{"tipo": "sec_nota_anotar", "payload": {"assunto": "a", "texto": "b"}}\n```')
    assert interpretar("x", A, E, AGORA, gw).tipo is TaskType.SEC_NOTA_ANOTAR


def test_valor_da_conta_so_vale_se_estiver_escrito():
    pedido = {"tipo": "sec_conta_criar", "payload": {"descricao": "luz", "centavos": 15990,
                                                    "vencimento": "2026-12-10", "linha_digitavel": None}}
    i = interpretar("a luz deu 159,90 e vence dia 10", A, E, AGORA, GatewayFalso(pedido))
    assert i.tipo is TaskType.SEC_CONTA_CRIAR
    i = interpretar("a luz veio cara e vence dia 10", A, E, AGORA, GatewayFalso(pedido))   # valor inventado
    assert i.tipo is None and "valor" in i.pergunta.lower()


def test_gateway_recusou_vira_falha_clara():
    reg = RegistrosMemoria()
    with pytest.raises(InterpretacaoErro, match="Não consegui entender agora"):
        interpretar("frase difícil", A, E, AGORA, GatewayFalso(erro=GatewayErro("trava anti-abuso")),
                    registros=reg, op_id="REQ-20261204-0001")
    linha = reg.atividades(A)[0]
    assert linha["situacao"] == "falhou" and linha["op_id"] == "REQ-20261204-0001"
    assert "frase difícil" not in json.dumps(linha, ensure_ascii=False)   # o texto do usuário não vai pro registro


def test_nao_chama_ia_quando_regras_entendem(nuvem):  # noqa: F811
    from app.secretario.conversa import ResponderSecretario
    gw = GatewayFalso({"tipo": "sec_nota_anotar", "payload": {"assunto": "x", "texto": "x"}})
    mod = next(m for m in nuvem.motor.modulos if m.nome == "secretario_nuvem")
    mod.conversa.responder = ResponderSecretario(mod.servicos, gateway=gw)
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "comprar leite"}, headers=HA)
    nuvem.girar()
    assert gw.chamadas == []
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "hmm aquilo lá sabe"}, headers=HA)
    nuvem.girar()
    assert len(gw.chamadas) == 1
    assert nuvem.falso.tabela("notas")[0]["assunto"] == "x"


def test_conversa_com_gateway_fora_responde_e_nao_cai(nuvem):  # noqa: F811
    from app.secretario.conversa import ResponderSecretario
    mod = next(m for m in nuvem.motor.modulos if m.nome == "secretario_nuvem")
    mod.conversa.responder = ResponderSecretario(mod.servicos, gateway=GatewayFalso(erro=GatewayErro("fora")))
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "hmm aquilo lá sabe"}, headers=HA)
    nuvem.girar()
    req = nuvem.arm.estado.carregar(r.json()["request_id"])
    assert req.status is Status.COMPLETED and "tente em alguns minutos" in req.result["resposta"]
    assert any(x["situacao"] == "falhou" for x in nuvem.falso.tabela("registro_operacao"))
