"""Chat do app (P-56, 03/12/2026): a mensagem do celular chega pela nuvem e entra no MESMO chat do Telegram;
o ✅ vale no app (com login) e no Telegram; pela pasta do painel e pela porta do PC não se aprova."""
import json

import pytest
from fastapi.testclient import TestClient

from app.api import porta as mod_porta
from app.core.contracts import Status
from app.core.permissions import rodada
from app.painel.chat import AVISO_OK, AVISO_OK_APP, ChatPainel, arquivo_conversa, pasta_entrada, trecho
from app.telegram.callbacks import callbacks_aprovacao, decidir_clique, ler_clique

from tests.test_nuvem import DONO, NuvemFalsa, _item, _ponte


def _chat(cfg, motor, aprovacoes=True):
    return ChatPainel(cfg, motor.estado, motor.roteador, motor.relogio,
                      aprovacoes=motor.aprovacoes if aprovacoes else None)


def _msgs(cfg):
    return json.loads(arquivo_conversa(cfg).read_text(encoding="utf-8"))["mensagens"]


def _girar(motor, n=4):
    for _ in range(n):
        motor.orquestrador.ciclo()


def _p2_pelo_celular(cfg, motor, chat):
    assert chat.receber("nuvem-abc12345", "/teste_aprovacao apagar algo", canal="celular")
    rid = next(iter(chat.conversa["pendentes"]))
    _girar(motor)
    assert motor.estado.carregar(rid).status is Status.AWAITING_APPROVAL
    chat.volta()
    return rid


# ---------------------------------------------------------------- mensagem do celular
def test_mensagem_do_celular_entra_no_chat_com_origem_celular(cfg, motor):
    chat = _chat(cfg, motor)
    assert chat.receber("nuvem-abc12345", "/teste oi do celular", canal="celular")
    m = _msgs(cfg)
    assert m[0]["via"] == "celular" and m[0]["texto"] == "/teste oi do celular"
    rid = next(iter(chat.conversa["pendentes"]))
    assert motor.estado.carregar(rid).from_ == "celular"
    assert not chat.receber("nuvem-abc12345", "/teste oi do celular", canal="celular")  # repetida: nada
    assert len(motor.estado.listar()) == 1


# ---------------------------------------------------------------- ✅ no app
def test_p2_do_celular_mostra_botoes_e_aprovar_no_app_funciona(cfg, motor):
    chat = _chat(cfg, motor)
    rid = _p2_pelo_celular(cfg, motor, chat)
    aviso = _msgs(cfg)[-1]
    assert aviso["texto"] == AVISO_OK_APP and [o["rotulo"] for o in aviso["opcoes"]] == ["✅ Aprovar", "❌ Negar"]
    chat.volta()
    assert [m["texto"] for m in _msgs(cfg)].count(AVISO_OK_APP) == 1  # avisa uma vez só

    assert chat.receber("nuvem-clique01", aviso["opcoes"][0]["texto"], canal="celular")
    m = _msgs(cfg)
    assert m[-2]["texto"] == "✅ Aprovar" and "provado" in m[-1]["texto"]
    assert not any(x.get("opcoes") for x in m)  # os botões somem depois do clique
    _girar(motor, 6)
    assert motor.estado.carregar(rid).status is not Status.AWAITING_APPROVAL


def test_negar_no_app(cfg, motor):
    chat = _chat(cfg, motor)
    rid = _p2_pelo_celular(cfg, motor, chat)
    chat.receber("nuvem-clique02", _msgs(cfg)[-1]["opcoes"][1]["texto"], canal="celular")
    _girar(motor, 6)
    assert motor.estado.carregar(rid).status is Status.FAILED  # negado: não roda


def test_aprovar_pela_pasta_do_painel_e_recusado(cfg, motor):
    """Qualquer programa do PC grava na pasta do painel: botão de aprovar vindo de lá não vale."""
    chat = _chat(cfg, motor)
    rid = _p2_pelo_celular(cfg, motor, chat)
    dado = _msgs(cfg)[-1]["opcoes"][0]["texto"]
    (pasta_entrada(cfg) / "falsificado1.json").write_text(json.dumps({"id": "falsificado1", "texto": dado}),
                                                          encoding="utf-8")
    chat.volta()
    assert "Por aqui não dá para aprovar" in _msgs(cfg)[-1]["texto"]
    _girar(motor)
    assert motor.estado.carregar(rid).status is Status.AWAITING_APPROVAL


def test_botao_com_conteudo_diferente_nao_aprova(cfg, motor):
    chat = _chat(cfg, motor)
    rid = _p2_pelo_celular(cfg, motor, chat)
    req = motor.estado.carregar(rid)
    falso = f"/decidir a:{rid}:{rodada(req)}:00000000"
    chat.receber("nuvem-clique03", falso, canal="celular")
    assert "Conteúdo mudou" in _msgs(cfg)[-1]["texto"]
    assert motor.estado.carregar(rid).status is Status.AWAITING_APPROVAL


def test_aprovado_no_telegram_os_botoes_do_app_somem(cfg, motor):
    chat = _chat(cfg, motor)
    rid = _p2_pelo_celular(cfg, motor, chat)
    req = motor.estado.carregar(rid)
    aprovar, rid_, n, h8 = ler_clique(callbacks_aprovacao(req)[0][1])
    decidir_clique(motor.estado, motor.aprovacoes, motor.relogio, req, aprovar, n, h8, por="telegram:1")
    _girar(motor, 6)
    chat.volta()
    assert not any(m.get("opcoes") for m in _msgs(cfg))


def test_sem_aprovacoes_ligadas_o_app_avisa_como_antes(cfg, motor):
    chat = _chat(cfg, motor, aprovacoes=False)
    _p2_pelo_celular(cfg, motor, chat)
    assert _msgs(cfg)[-1]["texto"] == AVISO_OK and "opcoes" not in _msgs(cfg)[-1]


# ---------------------------------------------------------------- 25 trocas
def test_nuvem_recebe_so_as_ultimas_25_trocas():
    msgs = []
    for i in range(30):
        msgs += [{"de": "voce", "texto": f"p{i}"}, {"de": "maestro", "texto": f"r{i}"}]
    t = trecho(msgs)
    assert [m["texto"] for m in t if m["de"] == "voce"] == [f"p{i}" for i in range(5, 30)]
    assert t[-1]["texto"] == "r29"
    com_botao = [{"de": "maestro", "texto": "ok?", "opcoes": [{"rotulo": "✅", "texto": "/decidir a:x"},
                                                             {"rotulo": "🧑‍💼", "texto": "/rumo abcdef12 s"}]}]
    assert trecho(com_botao, com_aprovar=False)[0]["opcoes"] == [{"rotulo": "🧑‍💼", "texto": "/rumo abcdef12 s"}]
    assert com_botao[0]["opcoes"][0]["texto"] == "/decidir a:x"  # o original não muda


# ---------------------------------------------------------------- ponte com a nuvem
def test_ponte_entrega_a_mensagem_ao_chat_apaga_o_texto_e_publica_a_conversa(cfg, motor):
    chat = _chat(cfg, motor)
    nuvem = NuvemFalsa([_item(1, {"id": "abc12345", "texto": "/ajuda"}, tipo="mensagem")])
    p = _ponte(motor, nuvem)
    p.chat = chat
    p.sincronizar()
    assert p.situacao.erro == "" and p.situacao.mensagens == 1
    x = nuvem.caixa[0]
    assert x["dados"] == {} and x["resultado"] == "entregue ao chat"
    conversa = nuvem.painel[(DONO, "conversa")]["dados"]
    assert conversa["mensagens"][0]["texto"] == "/ajuda" and "Comandos" in conversa["mensagens"][1]["texto"]


@pytest.mark.parametrize("dados,chat_ligado,motivo", [
    ({"id": "abc12345", "texto": "oi"}, False, "chat desligado"),
    ({"id": "abc12345", "texto": ""}, True, "formato inválido"),
    ({"id": "ab", "texto": "oi"}, True, "formato inválido"),
    ({"id": "abc12345", "texto": "oi", "extra": 1}, True, "formato inválido"),
])
def test_ponte_descarta_mensagem_que_nao_serve(cfg, motor, dados, chat_ligado, motivo):
    nuvem = NuvemFalsa([_item(1, dados, tipo="mensagem")])
    p = _ponte(motor, nuvem)
    p.chat = _chat(cfg, motor) if chat_ligado else None
    p.sincronizar()
    assert motivo in nuvem.caixa[0]["resultado"] and nuvem.caixa[0]["dados"] == {}


# ---------------------------------------------------------------- porta (app do PC)
@pytest.fixture
def cliente(cfg):
    return TestClient(mod_porta.criar_app(cfg, 8766, "p" * 43), base_url="http://127.0.0.1:8766")


SENHA = {"Authorization": "Bearer " + "p" * 43}


def test_porta_manda_mensagem_para_a_caixa_do_chat(cfg, cliente, monkeypatch):
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    r = cliente.post("/conversa", json={"texto": " /ajuda ", "chave": "a1b2c3d4e5f6"}, headers=SENHA)
    assert r.status_code == 200
    d = json.loads((pasta_entrada(cfg) / "a1b2c3d4e5f6.json").read_text(encoding="utf-8"))
    assert d == {"id": "a1b2c3d4e5f6", "texto": "/ajuda"}


def test_porta_recusa_mensagem_com_motor_desligado_ou_torta(cliente, monkeypatch):
    assert cliente.post("/conversa", json={"texto": "oi", "chave": "a1b2c3d4e5f6"}, headers=SENHA).status_code == 503
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    assert cliente.post("/conversa", json={"texto": "oi", "chave": "../x"}, headers=SENHA).status_code == 422
    assert cliente.post("/conversa", json={"texto": "oi", "chave": "a1b2c3d4e5f6"}).status_code == 401


def test_porta_mostra_a_conversa_sem_os_botoes_de_aprovar(cfg, motor, cliente):
    chat = _chat(cfg, motor)
    _p2_pelo_celular(cfg, motor, chat)
    d = cliente.get("/conversa", headers=SENHA).json()
    assert d["mensagens"][-1]["texto"] == AVISO_OK_APP and "opcoes" not in d["mensagens"][-1]


# ---------------------------------------------------------------- botões do app pela nuvem (tipo "acao")
def _acao(acao, corpo, id_=None):
    d = {"acao": acao, "corpo": corpo}
    if id_ is not None:
        d["id"] = id_
    return d


def test_ponte_transforma_botao_de_humor_em_pedido_com_origem_celular(cfg, motor):
    nuvem = NuvemFalsa([_item(1, _acao("humor", {"nota": 4, "texto": " dormi bem ", "chave": "abcd1234"}),
                              tipo="acao")])
    p = _ponte(motor, nuvem)
    p.sincronizar()
    x = nuvem.caixa[0]
    assert x["resultado"].startswith("pedido ") and x["dados"] == {}
    req = motor.estado.carregar(x["resultado"].split()[1])
    assert req.from_ == "celular" and req.task_type.value == "humor_registrar"
    assert req.payload == {"nota": 4, "texto": "dormi bem"}
    _girar(motor, 8)  # o motor de teste executa o pedido como faria com o do Telegram
    assert motor.estado.carregar(req.request_id).status is Status.COMPLETED
    from app.humor.registro import RegistroHumor
    assert [r.nota for r in RegistroHumor(cfg.pasta_estado).registros()] == [4]


def test_ponte_transforma_botao_de_nova_meta_em_pedido(cfg, motor):
    nuvem = NuvemFalsa([_item(1, _acao("meta_criar", {"titulo": "Ler  12 livros", "alvo": 12.0,
                                                      "unidade": "livros", "chave": "abcd1234"}), tipo="acao")])
    p = _ponte(motor, nuvem)
    p.sincronizar()
    req = motor.estado.carregar(nuvem.caixa[0]["resultado"].split()[1])
    assert req.task_type.value == "meta_criar" and req.payload["titulo"] == "Ler 12 livros"


def test_botao_recusado_pela_regra_da_porta_avisa_no_chat(cfg, motor):
    chat = _chat(cfg, motor)
    nuvem = NuvemFalsa([_item(1, _acao("mover", {"coluna": "feito", "chave": "abcd1234"}, id_=999), tipo="acao")])
    p = _ponte(motor, nuvem)
    p.chat = chat
    p.sincronizar()
    assert nuvem.caixa[0]["resultado"].startswith("recusado: Essa tarefa não está mais na lista")
    assert motor.estado.listar() == []
    assert _msgs(cfg)[-1]["texto"].startswith("⚠️ Não fiz o que você pediu no app")


@pytest.mark.parametrize("dados", [
    _acao("apagar_tudo", {}),                                       # ação fora da lista
    _acao("mover", {"coluna": "feito", "chave": "abcd1234"}),       # mover sem id
    _acao("humor", {"nota": 9, "chave": "abcd1234"}),               # nota fora de 1..5
    _acao("humor", {"nota": 3, "chave": "abcd1234", "extra": 1}),   # campo a mais
    {**_acao("humor", {"nota": 3, "chave": "abcd1234"}), "x": 1},
])
def test_ponte_descarta_botao_torto_sem_criar_pedido(cfg, motor, dados):
    nuvem = NuvemFalsa([_item(1, dados, tipo="acao")])
    p = _ponte(motor, nuvem)
    p.sincronizar()
    assert nuvem.caixa[0]["resultado"] == "descartado: formato inválido"
    assert motor.estado.listar() == []


def test_botoes_de_mover_e_de_meta_do_celular_o_motor_executa_sem_pedir_ok(cfg, motor):
    """Prova com o motor de teste: o pedido criado pelo botão do celular termina (nenhum fica parado esperando ✅,
    porque o app não acompanharia)."""
    from app.lista.lista_dia import ListaDia
    from app.metas.caderno import CadernoMetas
    [t] = ListaDia(cfg.pasta_estado).adicionar(
        ["ligar para o contador"], motor.relogio().date(), "REQ-X", motor.relogio())
    nuvem = NuvemFalsa([
        _item(1, _acao("mover", {"coluna": "feito", "chave": "abcd1234"}, id_=t.id), tipo="acao"),
        _item(2, _acao("meta_criar", {"titulo": "Ler 12 livros", "alvo": 12, "unidade": "livros",
                                      "chave": "efgh5678"}), tipo="acao"),
    ])
    p = _ponte(motor, nuvem)
    p.sincronizar()
    pedidos = [x["resultado"].split()[1] for x in nuvem.caixa]
    _girar(motor, 10)
    for rid in pedidos:
        req = motor.estado.carregar(rid)
        assert req.from_ == "celular" and req.status is Status.COMPLETED, (req.task_type, req.status)
    assert ListaDia(cfg.pasta_estado).item(t.id).status == "feita"
    assert [m.titulo for m in CadernoMetas(cfg.pasta_estado).metas()] == ["Ler 12 livros"]


def test_botao_do_celular_que_falha_ao_executar_avisa_no_chat(cfg, motor):  # revisão de 03/12/2026
    from app.core.contracts import ErrorInfo
    chat = _chat(cfg, motor)
    nuvem = NuvemFalsa([_item(1, _acao("humor", {"nota": 3, "chave": "abcd1234"}), tipo="acao")])
    p = _ponte(motor, nuvem)
    p.chat = chat
    p.sincronizar()
    rid = nuvem.caixa[0]["resultado"].split()[1]
    falhou = motor.estado.carregar(rid).model_copy(  # simula o motor falhando ao executar
        update={"status": Status.FAILED, "error": ErrorInfo(code="teste", message="disco cheio")})
    carregar = motor.estado.carregar
    motor.estado.carregar = lambda r: falhou if r == rid else carregar(r)
    p.sincronizar()
    assert _msgs(cfg)[-1]["texto"] == f"⚠️ Não deu para registrar o humor (pedido {rid}): disco cheio"
    p.sincronizar()
    assert [m["texto"] for m in _msgs(cfg)].count(_msgs(cfg)[-1]["texto"]) == 1  # avisa uma vez só
