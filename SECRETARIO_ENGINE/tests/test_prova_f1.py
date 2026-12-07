"""F1 Tarefa 8: prova ponta a ponta com Supabase falso e o motor de verdade."""
from app.core.armazem import montar_armazem
from app.core.contracts import Status
from app.core.estado_supabase import EstadoSupabase
from app.motor import montar
from tests.armazens import A, B, E
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.test_armazem_fabrica import ENV, _cfg


def test_prova_f1(tmp_path, relogio):
    cfg = _cfg(tmp_path, estado_backend="supabase")
    falso = PostgrestFalso()
    arm = montar_armazem(cfg, env=ENV, transporte=falso, agora=relogio)
    m = montar(cfg, relogio=relogio, armazem=arm, integracoes={}, catalogo=[])

    # 1) pedido do dono A, com chave de idempotência; o motor processa até o fim, com evidência
    req = m.estado.criar("test_echo", {"texto": "oi"}, "app_nuvem", relogio(), chave_idempotencia="msg-1",
                         dono=A, espaco=E)
    for _ in range(5):
        m.orquestrador.ciclo()
    feito = m.estado.carregar(req.request_id, dono=A)
    assert feito.status is Status.COMPLETED and feito.evidence.verified

    # 2) Central de Atividades: 1 linha "ok" para A, nada para B
    assert [(x["op_id"], x["situacao"]) for x in arm.registros.atividades(A)] == [(req.request_id, "ok")]
    assert arm.registros.atividades(B) == []

    # 3) a mesma mensagem de novo não duplica
    de_novo = m.estado.criar("test_echo", {"texto": "oi"}, "app_nuvem", relogio(), chave_idempotencia="msg-1",
                             dono=A, espaco=E)
    assert de_novo.request_id == req.request_id and len(falso.tabela("pedidos")) == 1

    # 4) queda no meio: um pedido fica RUNNING de um processo que morreu; a partida seguinte retoma
    caiu = m.estado.criar("test_echo", {"texto": "x"}, "app_nuvem", relogio(), dono=A, espaco=E)
    for st in (Status.CLASSIFIED, Status.QUEUED, Status.RUNNING):
        caiu = m.estado.salvar(caiu.transitar(st, relogio()))
    relogio.andar(minutes=5)
    novo = EstadoSupabase(arm.cliente, agora=relogio, processo="servidor-novo")
    arm2 = type(arm)(novo, arm.aprovacoes, arm.registros, arm.cliente)
    m2 = montar(cfg, relogio=relogio, armazem=arm2, integracoes={}, catalogo=[])
    resumo = m2.recuperacao.na_partida()
    assert resumo.interrompidos == [caiu.request_id] and resumo.retomados == [caiu.request_id]
    for _ in range(5):
        m2.orquestrador.ciclo()
    assert novo.carregar(caiu.request_id).status is Status.COMPLETED
