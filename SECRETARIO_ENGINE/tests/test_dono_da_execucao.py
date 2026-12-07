"""F1 Tarefa 4b: na partida, a cópia nova do servidor não derruba o trabalho de outra cópia viva."""
from datetime import timedelta

from app.core.contracts import Status
from app.core.estado_supabase import EstadoSupabase
from app.core.permissions import Aprovacoes
from app.workers.recovery import Recuperacao
from tests.armazens import AGORA, A, E, cliente, falso  # noqa: F401


def _rodando(est):
    req = est.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E)
    req = est.salvar(req.transitar(Status.CLASSIFIED, AGORA))
    req = est.salvar(req.transitar(Status.QUEUED, AGORA))
    return est.salvar(req.transitar(Status.RUNNING, AGORA))


def test_em_execucao_grava_quem_e_quando(cliente, falso):
    velho = EstadoSupabase(cliente, agora=lambda: AGORA, processo="velho")
    _rodando(velho)
    linha = falso.tabela("pedidos")[0]
    assert linha["executando_por"] == "velho" and linha["vivo_em"] == AGORA.isoformat()


def test_partida_nao_derruba_trabalho_vivo_de_outro(cliente, falso, tmp_path):
    velho = EstadoSupabase(cliente, agora=lambda: AGORA, processo="velho")
    req = _rodando(velho)
    novo = EstadoSupabase(cliente, agora=lambda: AGORA + timedelta(seconds=60), processo="novo")
    assert novo.em_voo_orfaos() == []
    Recuperacao(novo, Aprovacoes(tmp_path), lambda: AGORA + timedelta(seconds=60)).na_partida()
    assert novo.carregar(req.request_id).status is Status.RUNNING


def test_partida_recupera_o_que_parou_ha_mais_de_2_min(cliente, falso, tmp_path):
    velho = EstadoSupabase(cliente, agora=lambda: AGORA, processo="velho")
    req = _rodando(velho)
    depois = AGORA + timedelta(minutes=3)
    novo = EstadoSupabase(cliente, agora=lambda: depois, processo="novo")
    resumo = Recuperacao(novo, Aprovacoes(tmp_path), lambda: depois).na_partida()
    assert resumo.interrompidos == [req.request_id]
    assert novo.carregar(req.request_id).status is Status.QUEUED


def test_bater_mantem_vivo(cliente, falso):
    t = {"agora": AGORA}
    velho = EstadoSupabase(cliente, agora=lambda: t["agora"], processo="velho")
    _rodando(velho)
    t["agora"] = AGORA + timedelta(minutes=5)
    assert velho.bater() == 1
    novo = EstadoSupabase(cliente, agora=lambda: AGORA + timedelta(minutes=6), processo="novo")
    assert novo.em_voo_orfaos() == []


def test_sem_vivo_em_e_orfao(cliente, falso):
    est = EstadoSupabase(cliente, agora=lambda: AGORA, processo="p")
    req = _rodando(est)
    falso.tabela("pedidos")[0]["vivo_em"] = None
    assert [r.request_id for r in EstadoSupabase(cliente, processo="q").em_voo_orfaos()] == [req.request_id]
