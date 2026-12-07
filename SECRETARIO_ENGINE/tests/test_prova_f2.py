"""F2, Tarefa 9: prova ponta a ponta do Gateway (tomadas falsas, livro em memória, relógio falso)."""
import pytest

from app.gateway import EstimativaMaestro, GatewayErro, LivroMemoria, PedidoIA, TomadaFalsa
from app.gateway.cota import CotaMaestro
from app.gateway.gateway import Gateway
from app.gateway.precos import TabelaPrecos
from app.gateway.trava import AlertaDono, TravaAbuso

ADMIN, B = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"
PRECOS = TabelaPrecos.de_dict({"fonte": "teste", "conferido_em": "2026-12-04", "modelos": {
    m: {"entrada_micro_usd_por_milhao": 1_000_000, "saida_micro_usd_por_milhao": 1_000_000}
    for m in ("haiku", "sonnet", "opus")}})
MODELOS = {"secretario": "haiku", "maestro_planejador": "opus", "maestro_executor": "haiku",
           "maestro_revisor": "sonnet"}


class Tomada(TomadaFalsa):
    def __init__(self, nome, ligada=True):
        super().__init__(["ok"], tokens=(100, 0))
        self.nome, self.ligada = nome, ligada

    def disponivel(self):
        return self.ligada


def p(dono, papel="secretario"):
    return PedidoIA.model_validate({"papel": papel, "dono": dono, "espaco": E, "op_id": "REQ-1", "texto": "x"})


def test_prova_f2(relogio):
    livro, avisos = LivroMemoria(relogio), []
    cc, api = Tomada("claude_code"), Tomada("api_anthropic", ligada=False)
    gw = Gateway([cc, api], PRECOS, livro, TravaAbuso(livro, relogio, por_minuto=3, teto_dia=1000),
                 AlertaDono(livro, relogio, limite_micro_usd=500, avisar=avisos.append),
                 CotaMaestro(livro, PRECOS, relogio, lambda dono: 1000), ADMIN, MODELOS, relogio)

    # 1. o admin é atendido pela assinatura, com custo anotado e papel
    assert gw.chamar(p(ADMIN)).tomada == "claude_code"
    assert livro.linhas[-1]["papel"] == "secretario" and livro.linhas[-1]["custo_micro_usd"] == 100

    # 2. B com a API desligada: sem IA, nada chamado
    with pytest.raises(GatewayErro) as e:
        gw.chamar(p(B))
    assert e.value.codigo == "sem_ia" and len(cc.pedidos) == 1

    # 3. liga a API: B é atendido por ela, nunca pela assinatura
    api.ligada = True
    assert gw.chamar(p(B)).tomada == "api_anthropic" and len(cc.pedidos) == 1

    # 4. B martela: a trava barra no mesmo minuto, sem número na frase. A tentativa recusada no passo 2
    #    também conta na janela (é proteção contra robô e não gastou nada): 3 por minuto = esta e mais nenhuma.
    gw.chamar(p(B))
    with pytest.raises(GatewayErro) as e:
        gw.chamar(p(B))
    assert e.value.codigo == "devagar"

    # 5. o gasto do Secretário no mês passa de 500 (já são 300; 3 chamadas de 100): 1 aviso só ao dono
    relogio.andar(minutes=2)
    gw.chamar(p(B))
    gw.chamar(p(B))
    assert avisos == []  # 500 ainda não passou de 500
    gw.chamar(p(B))
    assert len(avisos) == 1

    # 6. B estima um trabalho do Maestro: % inteiro, para cima
    est = EstimativaMaestro(itens=[{"papel": "maestro_planejador", "tokens_entrada": 251, "tokens_saida": 0}])
    r = gw.estimar_maestro(B, est)
    assert (r.custo_pct, r.cabe) == (26, True)

    # 7. B gasta até 100% da cota: a próxima chamada do Maestro não sai
    for _ in range(10):
        gw.chamar(p(B, "maestro_executor"))
    with pytest.raises(GatewayErro) as e:
        gw.chamar(p(B, "maestro_revisor"))
    assert e.value.codigo == "cota_maestro" and gw.situacao_cota(B).restante_pct == 0
    assert gw.situacao_cota(ADMIN).restante_pct == 100  # a cota de um não é do outro

    # 8. vira o mês: a cota volta
    relogio.andar(days=10)
    gw.chamar(p(B, "maestro_revisor"))
