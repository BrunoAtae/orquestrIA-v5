"""Chat do Painel do Maestro (27/11/2026): a página grava na caixa de entrada; o motor responde em conversa.json."""
import json
import os
import threading
import time

from app.core.contracts import Status, TaskType
from app.core.permissions import motivo_do_freio
from app.painel.chat import AVISO_OK, ChatPainel, LinhaChat, arquivo_conversa, pasta_entrada


def _mandar(cfg, mid, texto):
    arq = pasta_entrada(cfg) / f"{mid}.json"
    arq.write_text(json.dumps({"id": mid, "texto": texto}), encoding="utf-8")
    return arq


def _conversa(cfg):
    return json.loads(arquivo_conversa(cfg).read_text(encoding="utf-8"))


def _chat(cfg, motor):
    return ChatPainel(cfg, motor.estado, motor.roteador, motor.relogio)


def test_responde_na_conversa_e_esvazia_a_caixa(cfg, motor):
    chat = _chat(cfg, motor)
    arq = _mandar(cfg, "abc12345-01", "/ajuda")
    assert chat.volta() == 2
    assert not arq.exists()
    m = _conversa(cfg)["mensagens"]
    assert m[0] == {"de": "voce", "id": "abc12345-01", "texto": "/ajuda", "quando": m[0]["quando"]}
    assert m[1]["de"] == "maestro" and "Comandos" in m[1]["texto"] and m[1]["responde_a"] == "abc12345-01"


def test_consulta_de_status_responde_na_hora(cfg, motor):
    chat = _chat(cfg, motor)
    _mandar(cfg, "abc12345-02", "/status")
    chat.volta()
    assert "Nenhum pedido ativo" in _conversa(cfg)["mensagens"][-1]["texto"]


def test_pedido_nasce_com_origem_painel_e_o_resultado_volta_para_o_chat(cfg, motor):
    chat = _chat(cfg, motor)
    _mandar(cfg, "abc12345-03", "/teste oi do painel")
    chat.volta()
    conv = _conversa(cfg)
    rid = next(iter(conv["pendentes"]))
    req = motor.estado.carregar(rid)
    assert req.from_ == "painel" and req.task_type is TaskType.TEST_ECHO
    assert conv["mensagens"][-1]["texto"].startswith("Recebido.")
    for _ in range(6):
        motor.orquestrador.ciclo()
    assert motor.estado.carregar(rid).status is Status.COMPLETED
    chat.volta()
    conv = _conversa(cfg)
    assert conv["pendentes"] == {} and conv["mensagens"][-1]["texto"].startswith("✅")
    assert conv["mensagens"][-1]["pedido"] == rid


def test_plano_do_code_continua_acompanhando_a_execucao(cfg, motor):
    """28/11/2026: o painel mostrava "aprove o REQ-..." e esquecia a execução; a resposta nunca voltava."""
    chat = _chat(cfg, motor)
    _mandar(cfg, "abc12345-0p", "/teste plano")
    chat.volta()
    plano_id = next(iter(_conversa(cfg)["pendentes"]))
    for _ in range(6):
        motor.orquestrador.ciclo()
    filho = motor.estado.criar(TaskType.TEST_ECHO, {"texto": "execução"}, origem="maestro", quando=motor.relogio())
    carregar = motor.estado.carregar

    def carregar_com_execucao(rid):  # o plano do Maestro devolve o pedido de execução em result["execucao"]
        r = carregar(rid)
        return r.model_copy(update={"result": {**(r.result or {}), "execucao": filho.request_id}}) if rid == plano_id else r

    chat.estado = type("E", (), {"carregar": staticmethod(carregar_com_execucao)})()
    chat.volta()
    chat.estado = motor.estado
    assert filho.request_id in _conversa(cfg)["pendentes"]
    for _ in range(6):
        motor.orquestrador.ciclo()
    chat.volta()
    conv = _conversa(cfg)
    assert conv["pendentes"] == {}
    final = conv["mensagens"][-1]
    assert final["pedido"] == filho.request_id and final["responde_a"] == "abc12345-0p"


def test_p2_vindo_do_painel_sempre_pede_ok_e_avisa_uma_vez(cfg, motor):
    chat = _chat(cfg, motor)
    _mandar(cfg, "abc12345-04", "/teste_aprovacao apagar algo")
    chat.volta()
    rid = next(iter(_conversa(cfg)["pendentes"]))
    assert motivo_do_freio(motor.estado.carregar(rid)) == "o pedido não foi digitado por você (origem: painel)"
    for _ in range(4):
        motor.orquestrador.ciclo()
    assert motor.estado.carregar(rid).status is Status.AWAITING_APPROVAL
    chat.volta()
    chat.volta()
    textos = [m["texto"] for m in _conversa(cfg)["mensagens"]]
    assert textos.count(AVISO_OK) == 1


def test_mesma_mensagem_duas_vezes_nao_cria_dois_pedidos(cfg, motor):
    chat = _chat(cfg, motor)
    _mandar(cfg, "abc12345-05", "/teste uma vez")
    chat.volta()
    _mandar(cfg, "abc12345-05", "/teste uma vez")  # caiu depois de responder e antes de apagar
    assert chat.volta() == 0
    assert len(motor.estado.listar()) == 1


def test_descarta_o_estranho_e_espera_o_que_ainda_esta_sendo_gravado(cfg, motor):
    chat = _chat(cfg, motor)
    entrada = pasta_entrada(cfg)
    ruim = entrada / "../fora.json"
    (entrada / "x.json").write_text('{"texto": "oi"}', encoding="utf-8")       # nome curto demais
    (entrada / "grande-123456.json").write_text(json.dumps({"texto": "a" * 20000}), encoding="utf-8")
    (entrada / "semtexto-1234.json").write_text('{"id": "1"}', encoding="utf-8")
    meio = entrada / "pelameio-1234.json"
    meio.write_text('{"texto": "o', encoding="utf-8")
    (entrada / "outro.tmp").write_text("x", encoding="utf-8")  # .tmp nunca é lido
    assert chat.volta() == 0
    assert sorted(p.name for p in entrada.iterdir()) == ["outro.tmp", "pelameio-1234.json"]
    velho = time.time() - 120
    os.utime(meio, (velho, velho))
    chat.volta()
    assert not meio.exists() and not ruim.exists()
    assert len(motor.estado.listar()) == 0


def test_mensagem_longa_demais_nao_vira_pedido(cfg, motor):
    chat = _chat(cfg, motor)
    _mandar(cfg, "abc12345-06", "/teste " + "a" * 2100)
    chat.volta()
    assert "longa demais" in _conversa(cfg)["mensagens"][-1]["texto"]
    assert motor.estado.listar() == []


def test_roteador_com_erro_nao_derruba(cfg, motor):
    chat = _chat(cfg, motor)

    def quebra(_t):
        raise RuntimeError("cota")
    motor.roteador.decidir = quebra
    _mandar(cfg, "abc12345-07", "organiza meus downloads")
    chat.volta()
    assert "Não consegui entender agora" in _conversa(cfg)["mensagens"][-1]["texto"]


def test_a_conversa_sobrevive_a_religada(cfg, motor):
    chat = _chat(cfg, motor)  # cria a caixa de entrada
    _mandar(cfg, "abc12345-08", "/ajuda")
    chat.volta()
    chat2 = _chat(cfg, motor)
    assert len(chat2.conversa["mensagens"]) == 2


def test_linha_propria_trata_ate_mandarem_parar(cfg, motor):
    parar = threading.Event()
    linha = LinhaChat(_chat(cfg, motor), parar, intervalo_s=0.02)
    linha.start()
    _mandar(cfg, "abc12345-09", "/status")
    fim = time.monotonic() + 5
    while not arquivo_conversa(cfg).exists() and time.monotonic() < fim:
        time.sleep(0.02)
    parar.set()
    linha.join(timeout=2)
    assert not linha.is_alive() and linha.daemon
    assert _conversa(cfg)["mensagens"][-1]["de"] == "maestro"
