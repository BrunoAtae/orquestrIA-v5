"""Fase 6: integrações com permissões e evidências (servidor de mentira; nunca toca a rede)."""
import pytest

from app.core.contracts import Status, TaskType
from app.core.permissions import hash_conteudo
from app.core.router import NovoPedido, Responder
from app.motor import montar
from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas


class Queda(BaseException):
    pass


@pytest.fixture
def srv():
    return ServidorFalso()


@pytest.fixture
def m(cfg, relogio, srv):
    integ, _ = integracoes_falsas(srv)
    return montar(cfg, relogio=relogio, integracoes=integ)


def _rodar(m, n=6):
    for _ in range(n):
        m.orquestrador.ciclo()


def _aprovar(m, rid):
    req = m.estado.carregar(rid)
    m.aprovacoes.decidir(req, True, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(req))


# ---------------------------------------------------------------- Agenda
def test_lembrete_criado_conferido_na_api_e_registrado_no_vault(m, srv, cfg):
    req = m.estado.criar("create_reminder", {"description": "Ligar pro contador", "date": "2026-11-25",
                                             "time": "09:00"}, origem="cli", quando=m.relogio())
    _rodar(m)
    final = m.estado.carregar(req.request_id)
    assert final.status is Status.COMPLETED
    assert final.evidence.verification_method == "calendar_api_confirmation"
    assert final.permissions.calendar_write is True
    [ev] = srv.eventos.values()
    assert ev["summary"] == "Ligar pro contador" and ev["start"]["dateTime"].startswith("2026-11-25T09:00")
    nota = (cfg.vault / "04_OPERACOES" / "LEMBRETES" / "2026-11.md").read_text(encoding="utf-8")
    assert nota.startswith("---\nid: operacoes-lembretes-2026-11") and f"`{req.request_id}`" in nota
    assert final.result["message"].startswith("Anotei pra amanhã às 09:00: Ligar pro contador")
    assert [i.texto for i in m.lista.abertos()] == ["Ligar pro contador (às 09:00)"]  # e entrou na lista


def test_lembrete_sem_hora_vira_dia_inteiro(m, srv):
    m.estado.criar("create_reminder", {"description": "Aniversário", "date": "2026-12-01"}, origem="cli",
                   quando=m.relogio())
    _rodar(m)
    [ev] = srv.eventos.values()
    assert ev["start"] == {"date": "2026-12-01"} and ev["end"] == {"date": "2026-12-02"}


def test_queda_depois_de_criar_o_evento_nao_cria_outro(m, srv, cfg, relogio):
    req = m.estado.criar("create_reminder", {"description": "Reunião", "date": "2026-11-26", "time": "10:00"},
                         origem="cli", quando=m.relogio())
    original = m.integracoes["agenda"].criar

    def cria_e_cai(*a, **k):
        original(*a, **k)
        raise Queda()  # o Google criou, o programa morreu antes de anotar

    m.integracoes["agenda"].criar = cria_e_cai
    with pytest.raises(Queda):
        _rodar(m)
    integ2, _ = integracoes_falsas(srv)
    m2 = montar(cfg, relogio=relogio, integracoes=integ2)
    m2.recuperacao.na_partida()
    _rodar(m2)
    assert m2.estado.carregar(req.request_id).status is Status.COMPLETED
    assert len(srv.eventos) == 1
    assert sum(1 for c in srv.chamadas if c[0] == "POST" and c[1].endswith("/events")) == 1


def test_resposta_perdida_conta_como_feito_pelo_409(m, srv):
    srv.cair_depois_de = "evento"  # o evento foi criado, mas a resposta não chegou: falha
    req = m.estado.criar("create_reminder", {"description": "X", "date": "2026-11-27"}, origem="cli",
                         quando=m.relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.FAILED
    req2 = m.estado.criar("create_reminder", {"description": "X", "date": "2026-11-27"}, origem="cli",
                          quando=m.relogio())  # outro pedido: outro id, outro evento (é outro pedido)
    _rodar(m)
    assert m.estado.carregar(req2.request_id).status is Status.COMPLETED


def test_google_vencido_falha_com_orientacao_e_sem_vazar_segredo(m, srv):
    srv.token_valido = False
    req = m.estado.criar("create_reminder", {"description": "X", "date": "2026-11-27"}, origem="cli",
                         quando=m.relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.FAILED and f.error.code == "credenciais"
    assert "conectar_google" in f.error.message
    for segredo in ("RT-SECRETO", "CS-SECRETO", "AT-SECRETO"):
        assert segredo not in f.to_json()


def test_nao_conectado(cfg, relogio, srv):
    integ, _ = integracoes_falsas(srv, conectado=False)
    m = montar(cfg, relogio=relogio, integracoes=integ)
    req = m.estado.criar("create_reminder", {"description": "X", "date": "2026-11-27"}, origem="cli",
                         quando=m.relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.FAILED and f.error.code == "nao_conectada"
    assert srv.chamadas == []


def test_ler_agenda_e_p0(m, srv):
    srv.eventos["e1"] = {"id": "e1", "summary": "Dentista", "status": "confirmed",
                         "start": {"dateTime": "2026-11-24T15:00:00-03:00"}}
    req = m.estado.criar("agenda_ler", {}, origem="cli", quando=m.relogio())
    _rodar(m, 2)
    f = m.estado.carregar(req.request_id)
    assert [h.para.value for h in f.history] == ["classified", "running", "completed"]
    assert "Dentista" in f.result["message"] and "24/11 15:00" in f.result["message"]


# ---------------------------------------------------------------- Gmail
EMAIL = {"para": "contador@exemplo.com.br", "assunto": "Notas de novembro", "corpo": "Segue em anexo."}


def test_enviar_email_e_p2_nada_sai_antes_do_ok(m, srv):
    req = m.estado.criar("email_enviar", EMAIL, origem="cli", quando=m.relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL
    assert srv.enviadas == {}
    _aprovar(m, req.request_id)
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.COMPLETED and f.permissions.external_send is True
    assert f.evidence.verification_method == "gmail_api_confirmation"
    [msg] = srv.enviadas.values()
    assert msg["to"] == EMAIL["para"] and msg["message_id"] == f"<{req.request_id.lower()}@secretario-v3.local>"


def test_queda_depois_de_enviar_nao_reenvia(m, srv, cfg, relogio):
    req = m.estado.criar("email_enviar", EMAIL, origem="cli", quando=m.relogio())
    _rodar(m)
    _aprovar(m, req.request_id)
    original = m.integracoes["gmail"].enviar

    def envia_e_cai(*a, **k):
        original(*a, **k)
        raise Queda()

    m.integracoes["gmail"].enviar = envia_e_cai
    with pytest.raises(Queda):
        _rodar(m)
    integ2, _ = integracoes_falsas(srv)
    m2 = montar(cfg, relogio=relogio, integracoes=integ2)
    m2.recuperacao.na_partida()
    _rodar(m2)
    assert m2.estado.carregar(req.request_id).status is Status.COMPLETED
    assert len(srv.enviadas) == 1  # achou pelo Message-ID e não mandou de novo


def test_queda_antes_de_enviar_nao_reenvia_sozinho_pede_ajuda(m, srv, cfg, relogio):
    req = m.estado.criar("email_enviar", EMAIL, origem="cli", quando=m.relogio())
    _rodar(m)
    _aprovar(m, req.request_id)

    def cai_antes(*a, **k):
        raise Queda()  # caiu sem saber se saiu

    m.integracoes["gmail"].enviar = cai_antes
    with pytest.raises(Queda):
        _rodar(m)
    integ2, _ = integracoes_falsas(srv)
    m2 = montar(cfg, relogio=relogio, integracoes=integ2)
    m2.recuperacao.na_partida()
    _rodar(m2)
    f = m2.estado.carregar(req.request_id)
    assert f.status is Status.AWAITING_APPROVAL  # pede ajuda: não reenvia por conta própria
    assert "Não sei se o passo terminou" in f.history[-1].motivo
    assert srv.enviadas == {}


def test_rascunho_e_p1(m, srv):
    req = m.estado.criar("email_rascunho", EMAIL, origem="cli", quando=m.relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.COMPLETED and len(srv.rascunhos) == 1 and srv.enviadas == {}


@pytest.mark.parametrize("para", ["sem-arroba", "a@b", "um@x.com, dois@y.com"])
def test_email_invalido_e_recusado(m, srv, para):
    req = m.estado.criar("email_rascunho", {**EMAIL, "para": para}, origem="cli", quando=m.relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).error.code == "payload_invalido"


# ---------------------------------------------------------------- comandos
def test_comandos_da_fase6(m):
    r = m.roteador
    assert r.decidir("/lembrete 25/11 9h ligar pro contador") == NovoPedido(
        TaskType.CREATE_REMINDER, {"description": "ligar pro contador", "date": "2026-11-25", "time": "09:00"})
    # sem hora: vira item da lista no dia dito (decisão de 25/11/2026: lembrete, tarefa e item são a mesma coisa)
    assert r.decidir("/lembrete 2026-12-01 aniversário") == NovoPedido(
        TaskType.LISTA_ADICIONAR, {"itens": ["aniversário"], "dia": "2026-12-01"})
    assert r.decidir("/lembrete 05/01 renovar alvará").payload["dia"] == "2027-01-05"  # já passou: ano que vem
    assert r.decidir("/lembrete ligar pro contador") == NovoPedido(
        TaskType.LISTA_ADICIONAR, {"itens": ["ligar pro contador"], "dia": ""})  # sem dia: hoje
    assert r.decidir("/email a@b.com | Oi | Tudo bem?").task_type is TaskType.EMAIL_ENVIAR
    assert isinstance(r.decidir("/email a@b.com sem barras"), Responder)
    assert r.decidir("/agenda amanha 3") == NovoPedido(TaskType.AGENDA_LER, {"a_partir": "amanha", "dias": 3})
