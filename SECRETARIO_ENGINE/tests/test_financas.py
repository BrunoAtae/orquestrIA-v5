"""P-56, Fase 3 (02/12/2026): finanças pessoais pela notificação do banco (celular -> porta) e à mão (/gasto).

Os textos de notificação abaixo são MODELOS escritos sem notificações reais do usuário (limite dito em
app/financas/notificacao.py). Quando chegarem exemplos reais, entram aqui como testes novos.
"""
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.api import porta as mod_porta
from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido, Responder
from app.financas.caderno import CadernoFinancas
from app.financas.notificacao import categoria_de, ler_notificacao, limpar_loja, reais
from app.modulos.financas import centavos_manual, ler_mes

SENHA = "f" * 43


def _rodar(m, tipo, payload, origem="cli"):
    req = m.estado.criar(tipo, payload, origem=origem, quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


# ---------------------------------------------------------------- leitor de notificação
@pytest.mark.parametrize("pacote,titulo,texto,esperado", [
    ("com.nu.production", "Compra aprovada",
     "Compra de R$ 45,90 APROVADA em PADARIA PAO QUENTE para o cartão com final 1234.",
     ("saida", "compra", 4590, "PADARIA PAO QUENTE", "Nubank", "Alimentação")),
    ("com.nu.production", "Pix recebido", "Você recebeu um Pix de R$ 1.250,00 de MARIA DA SILVA.",
     ("entrada", "pix", 125000, "MARIA DA SILVA", "Nubank", "Entradas")),
    ("com.nu.production", "Pix enviado", "Pix enviado de R$ 30,00 para João Souza",
     ("saida", "pix", 3000, "João Souza", "Nubank", "Pix e transferências")),
    ("com.itau", "Itaú", "Compra aprovada no seu cartão final 5678: R$ 89,90 em IFOOD *RESTAURANTE em 02/12 às 12:31",
     ("saida", "compra", 8990, "IFOOD *RESTAURANTE", "Itaú", "Alimentação")),
    ("br.com.intermedium", "Compra no débito", "Compra no débito aprovada: R$ 20,00 em POSTO SHELL CENTRO.",
     ("saida", "compra", 2000, "POSTO SHELL CENTRO", "Inter", "Combustível")),
    ("com.bradesco", "Bradesco", "Compra aprovada em UBER *TRIP: R$ 23,45",
     ("saida", "compra", 2345, "UBER *TRIP", "Bradesco", "Transporte")),
    ("com.nu.production", "Estorno", "Estorno de R$ 10,00 em AMAZON BR",
     ("entrada", "estorno", 1000, "AMAZON BR", "Nubank", "Entradas")),
    ("com.picpay", "PicPay", "Você pagou R$ 15,00 para Ana",
     ("saida", "pagamento", 1500, "Ana", "PicPay", "Outros")),
])
def test_le_valor_loja_tipo_e_categoria(pacote, titulo, texto, esperado):
    l = ler_notificacao(pacote, titulo, texto)
    assert l is not None
    assert (l.sentido, l.tipo, l.centavos, l.loja, l.banco, l.categoria) == esperado


@pytest.mark.parametrize("pacote,titulo,texto", [
    ("com.whatsapp", "Fulano", "Me paga os R$ 50,00"),                       # não é app de banco
    ("com.nu.production", "Fatura", "Sua fatura de R$ 2.300,00 fechou"),      # fatura não é gasto
    ("com.nu.production", "Compra negada", "Compra de R$ 50,00 negada em LOJA X"),
    ("com.nu.production", "Pix agendado", "Pix de R$ 80,00 agendado para amanhã para Ana"),
    ("com.itau", "Código", "Seu código de segurança é 123456. Compra de R$ 10,00"),
    ("com.nu.production", "Novidade", "Conheça o novo cartão Ultravioleta"),   # sem valor
    ("com.nu.production", "Limite", "Seu limite de R$ 5.000,00 está disponível"),
])
def test_descarta_o_que_nao_e_lancamento(pacote, titulo, texto):
    assert ler_notificacao(pacote, titulo, texto) is None


def test_loja_sem_numero_de_cartao_ou_conta():
    assert limpar_loja("MERCADO 1234 5678 CENTRO") == "MERCADO CENTRO"
    l = ler_notificacao("com.nu.production", "Compra", "Compra de R$ 5,00 aprovada em LOJA 4321-9876.")
    assert l is not None and "4321" not in l.loja


def test_categorias_e_reais():
    assert categoria_de("Drogasil 123", "saida", "compra") == "Saúde"
    assert categoria_de("NETFLIX.COM", "saida", "compra") == "Assinaturas"
    assert categoria_de("qualquer", "entrada", "pix") == "Entradas"
    assert categoria_de("Loja X", "saida", "saque") == "Saque"
    assert reais(123456) == "R$ 1.234,56" and reais(5) == "R$ 0,05" and reais(-1000) == "-R$ 10,00"


# ---------------------------------------------------------------- caderno
def test_caderno_nao_duplica_e_soma_por_script(cfg):
    c = CadernoFinancas(cfg.pasta_estado)
    base = dict(sentido="saida", tipo="compra", loja="Padaria", banco="Nubank", categoria="Alimentação",
                origem="notificacao")
    a, novo_a = c.lancar(quando="2026-12-02T09:00:00-03:00", centavos=1000, marca="aa11", request_id="R1", **base)
    b, novo_b = c.lancar(quando="2026-12-02T09:00:00-03:00", centavos=1000, marca="aa11", request_id="R2", **base)
    assert novo_a and not novo_b and a == b  # mesma notificação chegou 2 vezes: 1 gasto só
    c.lancar(quando="2026-12-03T10:00:00-03:00", centavos=2550, marca="bb22", request_id="R3",
             **{**base, "categoria": "Mercado", "loja": "Assaí"})
    c.lancar(quando="2026-12-04T10:00:00-03:00", centavos=500000, marca="cc33", request_id="R4",
             **{**base, "sentido": "entrada", "tipo": "pix", "categoria": "Entradas"})
    c.lancar(quando="2026-11-30T10:00:00-03:00", centavos=999, marca="dd44", request_id="R5", **base)
    r = c.resumo("2026-12")
    assert (r.saidas, r.entradas, r.saldo) == (3550, 500000, 496450)
    assert r.por_categoria == (("Mercado", 2550, 1), ("Alimentação", 1000, 1))
    assert [x.id for x in r.lancamentos] == [3, 2, 1]
    assert c.resumo("2026-11").saidas == 999
    with pytest.raises(ValueError):
        c.lancar(quando="2026-12-05T10:00:00-03:00", centavos=0, marca="", request_id="R6", **base)


def test_caderno_nao_guarda_texto_cru(cfg):
    c = CadernoFinancas(cfg.pasta_estado)
    c.lancar(quando="2026-12-02T09:00:00-03:00", sentido="saida", tipo="compra", centavos=100, loja="X", banco="Nubank",
             categoria="Outros", origem="notificacao", marca="ab", request_id="R1")
    campos = set(json.loads(c.arquivo.read_text(encoding="utf-8"))["lancamentos"][0])
    assert "texto" not in campos and "titulo" not in campos


# ---------------------------------------------------------------- Telegram
@pytest.mark.parametrize("texto,esperado", [
    ("35,90 padaria", (3590, "padaria")),
    ("R$ 1.200 aluguel", (120000, "aluguel")),
    ("12 uber", (1200, "uber")),
    ("7,5 café", (750, "café")),
    ("padaria 35", None),
])
def test_valor_manual(texto, esperado):
    assert centavos_manual(texto) == esperado


def test_mes():
    assert ler_mes("2026-11") == "2026-11" and ler_mes("3/2026") == "2026-03"
    assert ler_mes("13/2026") is None and ler_mes("novembro") is None


def test_gasto_vira_pedido_e_gastos_mostra(motor):
    d = motor.roteador.decidir("/gasto 35,90 ifood")
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.FINANCAS_LANCAR
    assert d.payload["centavos"] == 3590 and d.payload["categoria"] == "Alimentação"
    assert isinstance(motor.roteador.decidir("/gasto padaria"), Responder)
    assert "nada anotado" in motor.roteador.decidir("/gastos").texto


def test_lancar_pelo_motor_com_prova_e_resumo(motor):
    payload = {"sentido": "saida", "tipo": "manual", "centavos": 3590, "loja": "ifood", "banco": "",
               "categoria": "Alimentação", "origem": "manual"}
    r = _rodar(motor, TaskType.FINANCAS_LANCAR, payload)
    assert r.status is Status.COMPLETED and r.evidence.verified, r.error
    assert r.result["message"].startswith("Anotado: −R$ 35,90 · ifood (Alimentação)")
    mes = motor.relogio().strftime("%Y-%m")
    resumo = motor.roteador.decidir(f"/gastos {mes}").texto
    assert "Gastos: R$ 35,90" in resumo and "• Alimentação: R$ 35,90 (1)" in resumo


@pytest.mark.parametrize("payload", [
    {"sentido": "saida", "tipo": "manual", "centavos": 0, "categoria": "X", "origem": "manual"},
    {"sentido": "talvez", "tipo": "manual", "centavos": 10, "categoria": "X", "origem": "manual"},
    {"sentido": "saida", "tipo": "manual", "centavos": 10, "categoria": "X", "origem": "manual", "texto": "cru"},
    {"sentido": "saida", "tipo": "manual", "centavos": 10, "categoria": "X", "origem": "manual", "marca": "NAO HEX"},
])
def test_payload_fechado(motor, payload):
    assert _rodar(motor, TaskType.FINANCAS_LANCAR, payload).status is Status.FAILED


# ---------------------------------------------------------------- celular (porta)
@pytest.fixture
def cliente(cfg, motor, monkeypatch):
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    monkeypatch.setattr(mod_porta, "agora", lambda fuso: motor.relogio())

    def girar(estado, rid, ate_s):
        for _ in range(8):
            motor.orquestrador.ciclo()
        return estado.carregar(rid)

    monkeypatch.setattr(mod_porta, "esperar_fim", girar)
    return TestClient(mod_porta.criar_app(cfg, 8766, SENHA), base_url="http://127.0.0.1:8766")


def _h():
    return {"Authorization": f"Bearer {SENHA}"}


NOTIF = {"pacote": "com.nu.production", "titulo": "Compra aprovada",
         "texto": "Compra de R$ 45,90 APROVADA em PADARIA PAO QUENTE para o cartão com final 1234.",
         "postado_em": 1_796_300_000_000}


def test_celular_manda_notificacao_e_vira_gasto_uma_vez(cliente, motor):
    r = cliente.post("/financas/notificacao", headers=_h(), json=NOTIF)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] and d["terminado"] and "R$ 45,90" in d["mensagem"]
    assert motor.estado.carregar(d["pedido"]).from_ == "app"
    de_novo = cliente.post("/financas/notificacao", headers=_h(), json=NOTIF).json()  # o Android repetiu
    assert de_novo["ok"]
    regs = CadernoFinancas(motor.cfg.pasta_estado).registros()
    assert len(regs) == 1 and regs[0].loja == "PADARIA PAO QUENTE" and regs[0].categoria == "Alimentação"
    quando = datetime.fromisoformat(regs[0].quando)
    assert int(quando.timestamp() * 1000) == NOTIF["postado_em"]  # a hora é a do aviso do banco
    # o texto da notificação não ficou em lugar nenhum do estado
    for arq in motor.cfg.pasta_estado.rglob("*.json"):
        assert "final 1234" not in arq.read_text(encoding="utf-8")
    mes = regs[0].mes
    lido = cliente.get(f"/financas?mes={mes}", headers=_h()).json()
    assert lido["saidas"] == 4590 and lido["por_categoria"] == [
        {"categoria": "Alimentação", "centavos": 4590, "quantos": 1}]


def test_notificacao_que_nao_e_de_banco_e_descartada_sem_pedido(cliente, motor):
    antes = len(list(motor.cfg.pasta_estado.rglob("*.json")))
    d = cliente.post("/financas/notificacao", headers=_h(),
                     json={**NOTIF, "pacote": "com.whatsapp"}).json()
    assert d["ignorada"] and not d["ok"]
    assert len(list(motor.cfg.pasta_estado.rglob("*.json"))) == antes


def test_notificacao_pede_senha_json_e_corpo_fechado(cliente):
    assert cliente.post("/financas/notificacao", json=NOTIF).status_code == 401
    assert cliente.get("/financas").status_code == 401
    assert cliente.post("/financas/notificacao", headers=_h(), json={**NOTIF, "extra": 1}).status_code == 422
    assert cliente.post("/financas/notificacao", headers=_h(), json={**NOTIF, "pacote": "../x"}).status_code == 422
    assert cliente.get("/financas?mes=2026-13", headers=_h()).status_code == 422


def test_motor_desligado_nao_cria_pedido(cliente, motor, monkeypatch):
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": False})
    r = cliente.post("/financas/notificacao", headers=_h(), json=NOTIF)
    assert r.status_code == 503
    assert CadernoFinancas(motor.cfg.pasta_estado).registros() == []


def test_lista_de_bancos_do_celular_e_a_mesma_do_motor():
    """O app Android (LeitorNotificacoes.kt) só guarda notificações dos bancos que o motor sabe ler."""
    import re
    from pathlib import Path
    from app.financas.notificacao import BANCOS
    kt = Path(__file__).resolve().parents[2] / "APP/android/app/src/main/kotlin/br/orquestria/orquestria_app/LeitorNotificacoes.kt"
    if not kt.exists():
        pytest.skip("pasta do app Android não está nesta cópia")
    bloco = re.search(r"val BANCOS = setOf\((.*?)\)", kt.read_text(encoding="utf-8"), re.S).group(1)
    assert set(re.findall(r'"([^"]+)"', bloco)) == set(BANCOS)
