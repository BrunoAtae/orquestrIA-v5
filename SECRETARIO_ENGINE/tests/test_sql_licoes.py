"""019: lições compartilhadas do Maestro. Texto (sempre) + Postgres com pgvector (se houver)."""
from tests.sql_util import PASTA_NUVEM, banco, ler_sql, trecho_create_table  # noqa: F401

SQL = ler_sql("019_licoes_maestro.sql")


def test_sem_dono_sem_politica_e_so_o_servidor():
    bloco = trecho_create_table(SQL, "licoes_maestro")
    assert "dono" not in bloco and "hash          text not null unique" in bloco
    assert "create policy" not in SQL and "revoke all on public.licoes_maestro from anon, authenticated" in SQL
    assert "default 'pendente'" in bloco


def test_busca_so_nas_aprovadas_e_so_para_o_servidor():
    assert "where l.situacao = 'aprovada' and l.modelo = p_modelo" in SQL
    assert "revoke execute on function public.buscar_licoes(vector, text, text, int) from public, anon, " \
           "authenticated" in SQL


def _vetor(x):
    return "'[" + ",".join(str(x) for _ in range(384)) + "]'"


def test_no_postgres_de_verdade(banco):  # noqa: F811
    if "ERROR" in banco.psql("create extension if not exists vector", erro_ok=True):
        import pytest
        pytest.skip("Postgres de teste sem pgvector")
    banco.arquivo(PASTA_NUVEM / "019_licoes_maestro.sql")
    banco.arquivo(PASTA_NUVEM / "019_licoes_maestro.sql")   # de novo: não estraga
    for i, (titulo, situacao) in enumerate([("Planilha de custos com categorias", "aprovada"),
                                            ("Planilha de custos pendente", "pendente")]):
        banco.psql(f"insert into public.licoes_maestro (titulo, texto, hash, modelo, dimensao, vetor, situacao) "
                   f"values ('{titulo}', 'combinar as categorias antes de somar', 'h{i}', 'm', 384, {_vetor(0.1)}, "
                   f"'{situacao}')")
    achadas = banco.psql(f"select titulo from public.buscar_licoes({_vetor(0.1)}::vector, 'planilha custos', 'm', 5)")
    assert achadas == "Planilha de custos com categorias"
    assert banco.psql(f"select count(*) from public.buscar_licoes({_vetor(0.1)}::vector, 'x', 'outro', 5)") == "0"
    assert "permission denied" in banco.psql("set role authenticated; select * from public.licoes_maestro",
                                             erro_ok=True)
    assert "permission denied" in banco.psql(
        f"set role authenticated; select * from public.buscar_licoes({_vetor(0.1)}::vector, 'x', 'm', 5)", erro_ok=True)
    repetida = banco.psql(f"insert into public.licoes_maestro (titulo, texto, hash, modelo, dimensao, vetor) values "
                          f"('t', 'texto qualquer', 'h0', 'm', 384, {_vetor(0.2)}) on conflict do nothing returning 1")
    assert repetida == ""
