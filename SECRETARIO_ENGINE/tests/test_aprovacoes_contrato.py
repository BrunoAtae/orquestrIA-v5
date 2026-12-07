"""F1 Tarefa 5: aprovações com o mesmo comportamento nos dois armazéns (+ auditoria no Supabase)."""
from datetime import timedelta

import pytest

from app.core.contracts import Status
from app.core.permissions import Aprovacoes, PermissaoErro, Situacao
from app.core.state_manager import Estado
from app.nuvem.postgrest import ClientePostgrest
from tests.armazens import AGORA, A, E, URL
from tests.fakes.postgrest_falso import PostgrestFalso


def _aguardando(tmp_path, payload=None):
    est = Estado(tmp_path / "estado")
    req = est.criar("test_approval", payload or {"x": 1}, "cli", AGORA, dono=A, espaco=E)
    for st in (Status.CLASSIFIED, Status.PLANNED):
        req = req.transitar(st, AGORA)
    return req


@pytest.fixture(params=["arquivos", "supabase_falso"])
def par(request, tmp_path):
    if request.param == "arquivos":
        return Aprovacoes(tmp_path / "aprov", validade_horas=1), None
    from app.core.aprovacoes_supabase import AprovacoesSupabase
    falso = PostgrestFalso()
    return AprovacoesSupabase(ClientePostgrest(URL, "k", falso), validade_horas=1), falso


def _pedir(ap, req):
    ap.solicitar(req, "precisa do OK", AGORA)
    return req.transitar(Status.AWAITING_APPROVAL, AGORA)


def test_fluxo_pendente_aprovado(par, tmp_path):
    ap, _ = par
    req = _pedir(ap, _aguardando(tmp_path))
    assert ap.situacao(req, AGORA)[0] is Situacao.PENDENTE
    d = ap.decidir(req, aprovado=True, por="dono", agora=AGORA)
    assert d.aprovado and not d.ja_existia
    assert ap.situacao(req, AGORA)[0] is Situacao.APROVADO
    assert ap.pedido_atual(req.request_id, 1)["motivo"] == "precisa do OK"


def test_clique_repetido_nao_decide_duas_vezes(par, tmp_path):
    ap, _ = par
    req = _pedir(ap, _aguardando(tmp_path))
    ap.decidir(req, aprovado=False, por="dono", agora=AGORA)
    d2 = ap.decidir(req, aprovado=True, por="dono", agora=AGORA)
    assert d2.ja_existia and not d2.aprovado
    assert ap.situacao(req, AGORA)[0] is Situacao.NEGADO


def test_solicitar_duas_vezes_mantem_o_primeiro(par, tmp_path):
    ap, _ = par
    req = _aguardando(tmp_path)
    ap.solicitar(req, "primeiro", AGORA)
    assert ap.solicitar(req, "segundo", AGORA)["motivo"] == "primeiro"


def test_aprovacao_expira(par, tmp_path):
    ap, _ = par
    req = _pedir(ap, _aguardando(tmp_path))
    assert ap.situacao(req, AGORA + timedelta(hours=2))[0] is Situacao.EXPIRADO
    with pytest.raises(PermissaoErro, match="venceu"):
        ap.decidir(req, aprovado=True, por="dono", agora=AGORA + timedelta(hours=2))


def test_conteudo_alterado(par, tmp_path):
    ap, _ = par
    req = _pedir(ap, _aguardando(tmp_path))
    dados = req.model_dump(by_alias=True)
    dados["payload"] = {"x": 2}
    mudado = type(req).model_validate(dados)
    assert ap.situacao(mudado, AGORA)[0] is Situacao.ALTERADO
    with pytest.raises(PermissaoErro, match="mudou"):
        ap.decidir(req, aprovado=True, por="dono", agora=AGORA, hash_visto="outro")


def test_decidir_fora_de_aguardando_e_erro(par, tmp_path):
    ap, _ = par
    with pytest.raises(PermissaoErro):
        ap.decidir(_aguardando(tmp_path), aprovado=True, por="dono", agora=AGORA)


def test_aprovar_grava_auditoria(par, tmp_path):
    ap, falso = par
    if falso is None:
        pytest.skip("auditoria só no Supabase")
    req = _pedir(ap, _aguardando(tmp_path))
    ap.decidir(req, aprovado=True, por="dono", agora=AGORA)
    ap.decidir(req, aprovado=True, por="dono", agora=AGORA)  # clique repetido: não audita de novo
    linhas = falso.tabela("registro_auditoria")
    assert len(linhas) == 1
    assert linhas[-1]["acao"] == "aprovou" and linhas[-1]["dono"] == A and linhas[-1]["alvo"] == req.request_id
    assert all(x["dono"] == A and x["espaco"] == E for x in falso.tabela("aprovacoes"))
