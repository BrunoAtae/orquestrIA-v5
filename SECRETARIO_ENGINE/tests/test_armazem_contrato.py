"""F1 Tarefa 4: o EstadoSupabase cumpre o mesmo contrato do Estado de arquivos."""
import pytest

from app.core.armazem import ArmazemPedidos
from app.core.contracts import ErrorInfo, Evidence, Status
from app.core.state_manager import EstadoErro
from tests.armazens import AGORA, A, B, E, E2, armazem, cliente, falso, supabase  # noqa: F401
from datetime import timedelta


def _na_fila(armazem, prioridade="normal", quando=AGORA, **kw):
    req = armazem.criar("test_echo", {"n": 1}, "cli", quando, priority=prioridade, dono=A, espaco=E, **kw)
    req = armazem.salvar(req.transitar(Status.CLASSIFIED, quando))
    return armazem.salvar(req.transitar(Status.QUEUED, quando))


def test_cumpre_o_protocolo(armazem):
    assert isinstance(armazem, ArmazemPedidos)


def test_criar_e_carregar(armazem):
    req = armazem.criar("test_echo", {"texto": "olá", "n": [1, 2]}, "cli", AGORA, dono=A, espaco=E)
    volta = armazem.carregar(req.request_id)
    assert volta == req and volta.payload == {"texto": "olá", "n": [1, 2]}
    assert volta.context.dono == A


def test_mesma_chave_devolve_mesmo_pedido(armazem):
    r1 = armazem.criar("test_echo", {}, "cli", AGORA, chave_idempotencia="msg-1", dono=A, espaco=E)
    r2 = armazem.criar("test_echo", {}, "cli", AGORA, chave_idempotencia="msg-1", dono=A, espaco=E)
    assert r1.request_id == r2.request_id
    assert len(armazem.listar()) == 1


def test_salvar_concorrente_recusa(armazem):
    req = armazem.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E)
    v1 = req.transitar(Status.CLASSIFIED, AGORA)
    v2 = req.transitar(Status.CLASSIFIED, AGORA, motivo="outro")
    armazem.salvar(v1)
    with pytest.raises(EstadoErro, match="desatualizada"):
        armazem.salvar(v2)
    assert armazem.carregar(req.request_id).history[-1].motivo == ""


def test_criar_dois_no_mesmo_instante(armazem):
    ids = {armazem.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E).request_id for _ in range(5)}
    assert len(ids) == 5


def test_proximo_da_fila_respeita_prioridade_e_idade(armazem):
    assert armazem.proximo_da_fila() is None
    _na_fila(armazem, "low", AGORA)
    velho = _na_fila(armazem, "normal", AGORA + timedelta(minutes=1))
    _na_fila(armazem, "normal", AGORA + timedelta(minutes=2))
    assert armazem.proximo_da_fila().request_id == velho.request_id
    alto = _na_fila(armazem, "high", AGORA + timedelta(minutes=3))
    assert armazem.proximo_da_fila().request_id == alto.request_id


def test_listar_por_status_e_contagem(armazem):
    _na_fila(armazem)
    armazem.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E)
    assert len(armazem.listar({Status.QUEUED})) == 1
    assert armazem.contagem() == {"queued": 1, "received": 1}


def _terminar(armazem, req, quando):
    req = armazem.salvar(req.transitar(Status.RUNNING, quando))
    return armazem.salvar(req.transitar(Status.COMPLETED, quando, evidence=Evidence(
        verified=True, verification_method="teste")))


def test_arquivar_so_terminais_e_ainda_carrega(armazem):
    feito = _terminar(armazem, _na_fila(armazem), AGORA)
    pendente = _na_fila(armazem)
    movidos = armazem.arquivar(AGORA + timedelta(days=8))
    assert movidos == [feito.request_id]
    assert [r.request_id for r in armazem.listar()] == [pendente.request_id]
    assert armazem.carregar(feito.request_id).status is Status.COMPLETED


def test_falhar_exige_erro_e_volta_igual(armazem):
    req = _na_fila(armazem)
    req = armazem.salvar(req.transitar(Status.RUNNING, AGORA))
    req = armazem.salvar(req.transitar(Status.FAILED, AGORA, error=ErrorInfo(code="x", message="deu ruim")))
    assert armazem.carregar(req.request_id).error.message == "deu ruim"


def test_diario_de_efeitos(armazem):
    req = _na_fila(armazem)
    d = armazem.diario(req.request_id, lambda: AGORA)
    assert d.passo("enviar", lambda: {"ok": 1}) == {"ok": 1}
    assert armazem.diario(req.request_id, lambda: AGORA).estado("enviar") == d.CONFIRMADO


def test_carregar_filtrando_dono(armazem):
    rid = armazem.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E).request_id
    assert armazem.carregar(rid, dono=A).request_id == rid
    with pytest.raises(EstadoErro, match=f"Pedido {rid} não existe"):
        armazem.carregar(rid, dono=B)


def test_listar_filtrando_dono(armazem):
    armazem.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E)
    armazem.criar("test_echo", {}, "cli", AGORA, dono=B, espaco=E2)
    assert [r.context.dono for r in armazem.listar(dono=B)] == [B]


# ----------------------------------------------------------------- só Supabase
def test_sem_dono_recusa(supabase):
    with pytest.raises(EstadoErro, match="sem dono ou espaço"):
        supabase.criar("test_echo", {}, "cli", AGORA)
    with pytest.raises(EstadoErro, match="sem dono ou espaço"):
        supabase.criar("test_echo", {}, "cli", AGORA, dono=A)


def test_carregar_de_outro_dono_parece_inexistente(supabase):
    rid = supabase.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E).request_id
    with pytest.raises(EstadoErro) as e1:
        supabase.carregar(rid, dono=B)
    with pytest.raises(EstadoErro) as e2:
        supabase.carregar("REQ-20261204-9999", dono=B)
    assert str(e1.value) == f"Pedido {rid} não existe."
    assert str(e2.value) == "Pedido REQ-20261204-9999 não existe."


def test_supabase_fora_vira_estado_erro(supabase, falso):
    falso.fora_do_ar = True
    with pytest.raises(EstadoErro, match="Banco indisponível"):
        supabase.listar()
    with pytest.raises(EstadoErro, match="Banco indisponível"):
        supabase.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E)


def test_chave_de_idempotencia_guardada_so_em_hash(supabase, falso):
    supabase.criar("test_echo", {}, "cli", AGORA, chave_idempotencia="mensagem-secreta-77", dono=A, espaco=E)
    assert "mensagem-secreta-77" not in str(falso.tabela("idempotencia"))


def test_mesma_chave_de_donos_diferentes_nao_se_misturam(supabase):
    r1 = supabase.criar("test_echo", {}, "cli", AGORA, chave_idempotencia="k", dono=A, espaco=E)
    r2 = supabase.criar("test_echo", {}, "cli", AGORA, chave_idempotencia="k", dono=B, espaco=E2)
    assert r1.request_id != r2.request_id


def test_colunas_de_busca_espelham_o_pedido(supabase, falso):
    req = _na_fila(supabase, "high")
    linha = falso.tabela("pedidos")[0]
    assert (linha["status"], linha["priority"], linha["versao"], linha["dono"]) == ("queued", "high", 2, A)
    assert linha["dados"]["request_id"] == req.request_id


def test_anomalias_aponta_linha_ilegivel(supabase, falso):
    _na_fila(supabase)
    falso.tabela("pedidos")[0]["dados"] = {"lixo": True}
    assert len(supabase.anomalias()) == 1 and supabase.listar() == []
