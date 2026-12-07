"""F1 Tarefa 6: registros de operação (Central de Atividades), auditoria e custo."""
import pytest

from app.core.registros import Registros, RegistrosMemoria, RegistrosSupabase, limpar_detalhes
from tests.armazens import A, B, E, E2, cliente, falso  # noqa: F401


def test_detalhe_com_segredo_mascarado():
    d = limpar_detalhes({"a": 1, "Authorization": "Bearer x", "n": {"refresh_token": "y"}})
    assert d == {"a": 1, "Authorization": "***", "n": {"refresh_token": "***"}}


@pytest.mark.parametrize("chave", ["token", "senha", "client_secret", "api_key", "password", "Cookie", "minhaSenha"])
def test_toda_chave_sensivel_mascarada(chave):
    assert limpar_detalhes({chave: "v"}) == {chave: "***"}


def test_segredo_dentro_de_lista():
    assert limpar_detalhes({"l": [{"senha": "x"}, 1]}) == {"l": [{"senha": "***"}, 1]}


def test_texto_longo_cortado():
    d = limpar_detalhes({"t": "a" * 900})
    assert len(d["t"]) <= 501


def test_detalhe_grande_recusado():
    with pytest.raises(ValueError):
        limpar_detalhes({"x": ["a" * 400] * 40})


def test_atividades_so_do_dono():
    r = RegistrosMemoria()
    r.operacao("REQ-1", A, E, "lembrete", "ok", "Criei o lembrete")
    r.operacao("REQ-2", B, E2, "lembrete", "ok", "Outro")
    assert [x["op_id"] for x in r.atividades(A)] == ["REQ-1"]


def test_atividades_mais_nova_primeiro_e_paginadas():
    r = RegistrosMemoria()
    for i in range(5):
        r.operacao(f"REQ-{i}", A, E, "t", "ok", f"feito {i}")
    pagina = r.atividades(A, limite=2)
    assert [x["op_id"] for x in pagina] == ["REQ-4", "REQ-3"]
    assert [x["op_id"] for x in r.atividades(A, limite=2, antes_de_id=pagina[-1]["id"])] == ["REQ-2", "REQ-1"]


def test_situacao_invalida_recusada():
    with pytest.raises(ValueError):
        RegistrosMemoria().operacao("R", A, E, "t", "talvez", "x")


def test_resumo_cortado_em_300():
    r = RegistrosMemoria()
    r.operacao("R", A, E, "t", "ok", "x" * 500)
    assert len(r.atividades(A)[0]["resumo"]) == 300


def test_cumprem_o_protocolo(cliente):
    assert isinstance(RegistrosMemoria(), Registros)
    assert isinstance(RegistrosSupabase(cliente), Registros)


def test_supabase_grava_sem_segredo(cliente, falso):
    r = RegistrosSupabase(cliente)
    r.operacao("REQ-1", A, E, "email", "falhou", "Não consegui ler", {"access_token": "abc123", "n": 2})
    r.auditoria(A, E, "dono", "desconectou", "google", {"refresh_token": "zzz"})
    r.custo("REQ-1", A, E, "anthropic", "haiku", 100, 20, 345)
    texto = str(falso.tabelas)
    assert "abc123" not in texto and "zzz" not in texto
    assert falso.tabela("registro_operacao")[0]["detalhes"] == {"access_token": "***", "n": 2}
    assert falso.tabela("registro_custo")[0]["custo_micro_usd"] == 345
    r.operacao("REQ-2", B, E2, "email", "ok", "Li")
    assert [x["op_id"] for x in r.atividades(A)] == ["REQ-1"]


def test_custo_negativo_recusado():
    with pytest.raises(ValueError):
        RegistrosMemoria().custo("R", A, E, "p", "m", -1, 0, 0)
