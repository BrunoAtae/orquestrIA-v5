"""F5, Tarefa 1: SQL do Secretário. Leitura do texto (sempre) + aplicação num Postgres de verdade (se houver)."""
import re
import uuid

import pytest

from tests.sql_util import PASTA_NUVEM, banco, ler_sql, trecho_create_table  # noqa: F401

SQL = ler_sql("012_secretario.sql")
ITENS = ["lembretes", "contas", "aniversarios", "compras", "notas"]
TODAS = ITENS + ["preferencias_avisos", "avisos_enviados"]
POLITICAS = re.findall(r'create policy "[^"]+" on public\.(\w+)\s+for (\w+) to (\w+)', SQL)


@pytest.mark.parametrize("t", ITENS + ["avisos_enviados"])
def test_tem_dono_espaco_criado_em(t):
    bloco = trecho_create_table(SQL, t)
    for col in ("dono", "espaco"):
        assert re.search(rf"^\s*{col}\s+uuid not null references", bloco, re.M), col
    assert "criado_em" in bloco or "enviado_em" in bloco


@pytest.mark.parametrize("t", ITENS)
def test_itens_tem_request_id_sem_duplicar(t):
    bloco = trecho_create_table(SQL, t)
    assert "request_id" in bloco and "unique (request_id, ordem)" in bloco


@pytest.mark.parametrize("t", TODAS)
def test_rls_e_app_so_le(t):
    assert f"alter table public.{t} enable row level security" in SQL
    assert f"revoke insert, update, delete on public.{t} from anon, authenticated" in SQL
    assert [(a, p) for tab, a, p in POLITICAS if tab == t] == [("select", "authenticated")]


def test_avisos_enviados_chave_unica():
    bloco = trecho_create_table(SQL, "avisos_enviados")
    assert "unique (item_tipo, item_id, marco, alvo)" in bloco
    assert "'enviado', 'perdido'" in bloco


def test_preferencias_padroes():
    bloco = trecho_create_table(SQL, "preferencias_avisos")
    assert "dono" in bloco and "primary key" in bloco
    assert "'america/sao_paulo'" in bloco and "'22:00'" in bloco and "'06:00'" in bloco


def test_pode_rodar_de_novo():
    assert "create table public." not in SQL and "drop policy if exists" in SQL


# ----------------------------------------------------------------- Postgres de verdade
A = str(uuid.uuid4())
B = str(uuid.uuid4())


def _preparar(banco):
    banco.arquivo(PASTA_NUVEM / "010_corpo.sql")
    banco.arquivo(PASTA_NUVEM / "012_secretario.sql")
    banco.arquivo(PASTA_NUVEM / "012_secretario.sql")  # de novo: não estraga
    banco.psql(f"insert into auth.users (id) values ('{A}'), ('{B}')")
    return {u: banco.psql(f"select espaco from public.membros where usuario = '{u}'") for u in (A, B)}


def test_aviso_nao_repete_e_conta_positiva(banco):
    esp = _preparar(banco)
    ins = (f"insert into public.avisos_enviados (dono, espaco, item_tipo, item_id, marco, alvo, situacao) values "
           f"('{A}', '{esp[A]}', 'conta', 1, 'amanha', '2026-12-10', 'enviado') on conflict do nothing returning 1")
    assert banco.psql(ins) == "1"
    assert banco.psql(ins) == ""
    saida = banco.psql(f"insert into public.contas (dono, espaco, request_id, descricao, centavos, vencimento) "
                       f"values ('{A}', '{esp[A]}', 'REQ-1', 'luz', 0, '2026-12-10')", erro_ok=True)
    assert "violates check constraint" in saida


def test_app_le_so_os_seus(banco):
    esp = _preparar(banco)
    for u in (A, B):
        banco.psql(f"insert into public.notas (dono, espaco, request_id, assunto, texto) values "
                   f"('{u}', '{esp[u]}', 'REQ-{u[:4]}', 'a', 'b')")
    como_a = f"set role authenticated; select set_config('request.jwt.claim.sub', '{A}', false); "
    assert banco.psql(como_a + "select count(*) from public.notas").splitlines()[-1] == "1"
    assert "permission denied" in banco.psql(como_a + "delete from public.notas", erro_ok=True)
