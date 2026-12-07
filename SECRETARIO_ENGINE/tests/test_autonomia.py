"""Fase 8: escada de autonomia. Nunca sobe sozinha; destinatário novo começa do zero; baixar sempre pode."""
import pytest

from app.core.autonomia import Escada
from app.core.contracts import Status, TaskType
from app.core.permissions import hash_conteudo
from app.core.router import NovoPedido, Responder
from app.motor import montar
from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas


@pytest.fixture
def srv():
    return ServidorFalso()


@pytest.fixture
def m(cfg, relogio, srv):
    cfg.dados["autonomia_limiar"] = 3
    integ, _ = integracoes_falsas(srv)
    return montar(cfg, relogio=relogio, integracoes=integ)


def _rodar(m, n=6):
    for _ in range(n):
        m.orquestrador.ciclo()


def _decidir(m, rid, sim=True):
    req = m.estado.carregar(rid)
    m.aprovacoes.decidir(req, sim, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(req))


def _email(m, para="contador@exemplo.com.br", n=0):
    return m.estado.criar("email_enviar", {"para": para, "assunto": f"Notas {n}", "corpo": "Segue."},
                          origem="cli", quando=m.relogio()).request_id


def _aprovar_seguidos(m, quantos, para="contador@exemplo.com.br"):
    for i in range(quantos):
        rid = _email(m, para, i)
        _rodar(m)
        assert m.estado.carregar(rid).status is Status.AWAITING_APPROVAL
        _decidir(m, rid)
        _rodar(m)
        assert m.estado.carregar(rid).status is Status.COMPLETED


def _pedidos_subir(m):
    return [r for r in m.estado.listar() if r.task_type is TaskType.AUTONOMIA_SUBIR]


def test_nao_sobe_sozinho_so_pergunta(m, srv):
    _aprovar_seguidos(m, 3)
    [pedido] = _pedidos_subir(m)
    assert pedido.status is Status.AWAITING_APPROVAL  # o pedido de subir é P2: espera você
    assert pedido.payload["chave"] == "email_enviar:contador@exemplo.com.br"
    rid = _email(m, n=99)
    _rodar(m)
    assert m.estado.carregar(rid).status is Status.AWAITING_APPROVAL  # continua perguntando
    _aprovar_seguidos(m, 2)
    assert len(_pedidos_subir(m)) == 1  # não pergunta de novo enquanto a pergunta está aberta


def test_depois_do_seu_ok_faz_sem_perguntar_so_para_aquele_destinatario(m, srv):
    _aprovar_seguidos(m, 3)
    [pedido] = _pedidos_subir(m)
    _decidir(m, pedido.request_id)
    _rodar(m)
    assert m.estado.carregar(pedido.request_id).status is Status.COMPLETED
    rid = _email(m, n=50)
    _rodar(m)
    f = m.estado.carregar(rid)
    assert f.status is Status.COMPLETED and len(srv.enviadas) == 4
    assert "autonomia nível 1" in " ".join(h.motivo for h in f.history)
    outro = _email(m, para="novo@exemplo.com.br")
    _rodar(m)
    assert m.estado.carregar(outro).status is Status.AWAITING_APPROVAL  # destinatário novo: pergunta


def test_recusa_zera_a_contagem(m):
    _aprovar_seguidos(m, 2)
    rid = _email(m, n=7)
    _rodar(m)
    _decidir(m, rid, sim=False)
    _rodar(m)
    _aprovar_seguidos(m, 2)
    assert _pedidos_subir(m) == []


def test_subida_negada_adia_e_recomeca(m):
    _aprovar_seguidos(m, 3)
    [pedido] = _pedidos_subir(m)
    _decidir(m, pedido.request_id, sim=False)
    _rodar(m)
    assert m.estado.carregar(pedido.request_id).status is Status.FAILED
    e = Escada(m.cfg.pasta_estado)
    assert e.nivel("email_enviar:contador@exemplo.com.br") == 0
    _aprovar_seguidos(m, 3)
    assert len(_pedidos_subir(m)) == 2  # pergunta de novo só depois de outra série


def test_falha_autonoma_volta_para_perguntar(m, srv):
    _aprovar_seguidos(m, 3)
    [pedido] = _pedidos_subir(m)
    _decidir(m, pedido.request_id)
    _rodar(m)

    def quebra(*a, **k):
        from app.integrations.base import IntegracaoErro
        raise IntegracaoErro("servico_fora", "Gmail fora do ar")

    m.integracoes["gmail"].enviar = quebra
    rid = _email(m, n=60)
    _rodar(m)
    assert m.estado.carregar(rid).status is Status.FAILED
    assert Escada(m.cfg.pasta_estado).nivel("email_enviar:contador@exemplo.com.br") == 0


def test_tipos_travados_nunca_sobem(cfg):
    e = Escada(cfg.pasta_estado, limiar=2)
    for chave in ("maestro_executar", "autonomia_subir", "email_enviar", "create_reminder", "inventado"):
        assert e.aprovado(chave, None) is False and e.aprovado(chave, None) is False
        assert e.subir(chave, None, "x") is None and e.nivel(chave) == 0


def test_comando_autonomia(m):
    r = m.roteador.decidir("/autonomia")
    assert isinstance(r, Responder) and "Nunca subo sozinho" in r.texto
    assert m.roteador.decidir("/autonomia baixar email_enviar:A@B.com") == NovoPedido(
        TaskType.AUTONOMIA_BAIXAR, {"chave": "email_enviar:a@b.com"})
    assert isinstance(m.roteador.decidir("/autonomia subir email_enviar:a@b.com"), Responder)  # não existe


def test_baixar_e_p0_e_funciona(m):
    _aprovar_seguidos(m, 3)
    [pedido] = _pedidos_subir(m)
    _decidir(m, pedido.request_id)
    _rodar(m)
    chave = "email_enviar:contador@exemplo.com.br"
    assert Escada(m.cfg.pasta_estado).nivel(chave) == 1
    rid = m.estado.criar("autonomia_baixar", {"chave": chave}, origem="cli", quando=m.relogio()).request_id
    _rodar(m, 2)
    assert m.estado.carregar(rid).status is Status.COMPLETED
    assert Escada(m.cfg.pasta_estado).nivel(chave) == 0
