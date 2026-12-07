"""016: permissões do servidor e do app nas tabelas (projetos novos do Supabase não dão sozinhos)."""
import re

from tests.sql_util import PASTA_NUVEM, banco, ler_sql  # noqa: F401

SQL = ler_sql("016_permissoes.sql")
ARQUIVOS = ["010_corpo.sql", "011_maos_locais.sql", "012_secretario.sql", "013_integracoes.sql", "015_memoria.sql",
            "018_aprendizado.sql", "019_licoes_maestro.sql", "020_iniciativas.sql"]
USAM_PGVECTOR = {"015_memoria.sql", "019_licoes_maestro.sql"}
SECRETAS = {"credenciais_integracao", "oauth_states", "idempotencia", "efeitos", "contador_pedidos", "config_admin"}


def _tabelas() -> set[str]:
    return {t for a in ARQUIVOS for t in re.findall(r"create table if not exists public\.(\w+)", ler_sql(a))}


def _lista(nome: str) -> set[str]:
    m = re.search(rf"{nome} text\[\] := array\[(.*?)\];", SQL, re.S)
    return set(re.findall(r"'(\w+)'", m.group(1)))


def test_servidor_tem_toda_tabela():
    assert _tabelas() - _lista("do_servidor") == {"registro_auditoria"}   # esta tem regra própria, só cresce
    assert "grant select, insert on public.registro_auditoria to service_role" in SQL


def test_app_nunca_le_segredo():
    assert not (_lista("do_app") & SECRETAS)


def test_auditoria_continua_so_crescendo():
    assert "revoke update, delete on public.registro_auditoria from public, anon, authenticated, service_role" in SQL


# ----------------------------------------------------------------- Postgres de verdade, sem permissão automática
def test_servidor_le_e_escreve_depois_do_016(banco):  # noqa: F811
    banco.psql("alter default privileges in schema public revoke all on tables from anon, authenticated, service_role;"
               "alter default privileges in schema public revoke all on sequences from anon, authenticated, service_role")
    banco.psql("create extension if not exists vector", erro_ok=True)
    sem_vector = "ERROR" in banco.psql("select 'vector'::regtype", erro_ok=True)
    for a in ARQUIVOS:
        if not (sem_vector and a in USAM_PGVECTOR):   # Postgres sem pgvector: pula só o que depende dele
            banco.arquivo(PASTA_NUVEM / a)
    como_servidor = "set role service_role; select count(*) from public.pedidos"
    assert "permission denied" in banco.psql(como_servidor, erro_ok=True)
    banco.arquivo(PASTA_NUVEM / "016_permissoes.sql")
    banco.arquivo(PASTA_NUVEM / "016_permissoes.sql")                    # roda de novo sem erro
    assert banco.psql(como_servidor) == "0"
    assert banco.psql("set role service_role; select count(*) from public.trabalhos_pc") == "0"
    assert "permission denied" in banco.psql(
        "set role authenticated; select count(*) from public.credenciais_integracao", erro_ok=True)
    assert "permission denied" in banco.psql(
        "set role service_role; delete from public.registro_auditoria", erro_ok=True)
