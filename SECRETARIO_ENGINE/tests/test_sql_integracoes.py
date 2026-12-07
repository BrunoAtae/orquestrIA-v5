"""F7, Tarefa 1: SQL das integrações. Leitura do texto (sempre) + aplicação num Postgres de verdade (se houver)."""
import re
import uuid

import pytest

from tests.sql_util import PASTA_NUVEM, banco, ler_sql, trecho_create_table  # noqa: F401

SQL = ler_sql("013_integracoes.sql")
POLITICAS = re.findall(r'create policy "[^"]+" on public\.(\w+)\s+for (\w+) to (\w+)', SQL)


@pytest.mark.parametrize("t", ["credenciais_integracao", "conexoes", "oauth_states"])
def test_rls_ligada(t):
    assert f"alter table public.{t} enable row level security" in SQL


@pytest.mark.parametrize("t", ["credenciais_integracao", "oauth_states"])
def test_segredos_sem_politica_nenhuma(t):
    assert all(tab != t for tab, _a, _p in POLITICAS)
    assert f"revoke all on public.{t} from anon, authenticated" in SQL


def test_conexoes_app_so_le_as_suas():
    bloco = trecho_create_table(SQL, "conexoes")
    assert "dono" in bloco and "espaco" in bloco and "token" not in bloco
    assert [(a, p) for tab, a, p in POLITICAS if tab == "conexoes"] == [("select", "authenticated")]
    assert "revoke insert, update, delete on public.conexoes from anon, authenticated" in SQL


def test_chaves_e_provedores():
    assert "primary key (dono, provedor, chave)" in trecho_create_table(SQL, "credenciais_integracao")
    assert "provedor in ('google', 'spotify')" in SQL
    assert "situacao in ('ok', 'reconectar')" in SQL


def test_pode_rodar_de_novo():
    assert "create table public." not in SQL and "drop policy if exists" in SQL


A = str(uuid.uuid4())
B = str(uuid.uuid4())


def _preparar(banco):
    banco.arquivo(PASTA_NUVEM / "010_corpo.sql")
    banco.arquivo(PASTA_NUVEM / "013_integracoes.sql")
    banco.arquivo(PASTA_NUVEM / "013_integracoes.sql")   # de novo: não estraga
    banco.psql(f"insert into auth.users (id) values ('{A}'), ('{B}')")
    esp = {u: banco.psql(f"select espaco from public.membros where usuario = '{u}'") for u in (A, B)}
    for u in (A, B):
        banco.psql(f"insert into public.credenciais_integracao (dono, espaco, provedor, chave, valor_cifrado) "
                   f"values ('{u}', '{esp[u]}', 'google', 'google_refresh', 'gAAAA-cifrado')")
        banco.psql(f"insert into public.conexoes (dono, espaco, provedor, conta_exibicao, escopos) "
                   f"values ('{u}', '{esp[u]}', 'google', 'a@x', '{{calendar.events}}')")
    return esp


def test_app_nao_le_segredo_e_le_so_a_propria_conexao(banco):
    _preparar(banco)
    como_a = f"set role authenticated; select set_config('request.jwt.claim.sub', '{A}', false); "
    assert "permission denied" in banco.psql(como_a + "select * from public.credenciais_integracao", erro_ok=True)
    assert "permission denied" in banco.psql(como_a + "select * from public.oauth_states", erro_ok=True)
    assert banco.psql(como_a + "select count(*) from public.conexoes").splitlines()[-1] == "1"
    saida = banco.psql(como_a + "update public.conexoes set situacao = 'ok'", erro_ok=True)
    assert "permission denied" in saida


def test_situacao_invalida_recusada(banco):
    _preparar(banco)
    saida = banco.psql(f"update public.conexoes set situacao = 'quebrada' where dono = '{A}'", erro_ok=True)
    assert "violates check constraint" in saida
