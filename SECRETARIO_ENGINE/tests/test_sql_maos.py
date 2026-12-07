"""F3, Tarefa 6: SQL das mãos locais. Leitura do texto (sempre) + aplicação num Postgres de verdade (se houver)."""
import re
import uuid

import pytest

from tests.sql_util import PASTA_NUVEM, banco, ler_sql, trecho_create_table  # noqa: F401

SQL = ler_sql("011_maos_locais.sql")
# (tabela, "for select to authenticated" etc.) de cada política
POLITICAS = re.findall(r'create policy "[^"]+" on public\.(\w+)\s+for (\w+) to (\w+)', SQL)


@pytest.mark.parametrize("t", ["pcs", "trabalhos_pc", "config_admin"])
def test_rls_ligada(t):
    assert f"alter table public.{t} enable row level security" in SQL


@pytest.mark.parametrize("t", ["pcs", "trabalhos_pc"])
def test_tem_dono_e_espaco_e_app_so_le(t):
    bloco = trecho_create_table(SQL, t)
    assert "dono" in bloco and "espaco" in bloco
    assert f"revoke insert, update, delete on public.{t} from anon, authenticated" in SQL
    politicas = [(acao, papel) for tab, acao, papel in POLITICAS if tab == t]
    assert politicas == [("select", "authenticated")]


def test_config_admin_sem_politica_para_o_app():
    assert POLITICAS and all(tab != "config_admin" for tab, _a, _p in POLITICAS)
    assert "revoke all on public.config_admin from anon, authenticated" in SQL
    assert "('maos_locais_todos', 'false'::jsonb)" in SQL


def test_payload_limitado_e_funcao_so_do_servidor():
    assert "octet_length(payload::text) <= 16384" in SQL
    assert "for update skip locked" in SQL
    assert "revoke execute on function public.pegar_trabalho_pc(uuid, uuid) from public, anon, authenticated" in SQL
    assert "grant execute on function public.pegar_trabalho_pc(uuid, uuid) to service_role" in SQL


def test_pode_rodar_de_novo():
    assert "create table public." not in SQL and "drop policy if exists" in SQL


# ----------------------------------------------------------------- Postgres de verdade
A = str(uuid.uuid4())
B = str(uuid.uuid4())


def _preparar(banco):
    banco.arquivo(PASTA_NUVEM / "010_corpo.sql")
    banco.arquivo(PASTA_NUVEM / "011_maos_locais.sql")
    banco.arquivo(PASTA_NUVEM / "011_maos_locais.sql")  # de novo: não estraga
    banco.psql(f"insert into auth.users (id) values ('{A}'), ('{B}')")
    esp = {u: banco.psql(f"select espaco from public.membros where usuario = '{u}'") for u in (A, B)}
    pc = {u: banco.psql(f"insert into public.pcs (dono, espaco, nome, permitido) values ('{u}', '{esp[u]}', 'PC', "
                        f"true) returning pc_id") for u in (A, B)}
    return esp, pc


def test_pegar_um_por_vez_e_so_do_dono(banco):
    esp, pc = _preparar(banco)
    for i in (1, 2):
        banco.psql(f"insert into public.trabalhos_pc (pc_id, dono, espaco, tipo, payload) values "
                   f"('{pc[A]}', '{A}', '{esp[A]}', 'abrir_app', '{{\"n\": {i}}}')")
    assert banco.psql(f"select public.pegar_trabalho_pc('{pc[A]}', '{B}')") == ""          # dono errado
    assert banco.psql(f"select public.pegar_trabalho_pc('{pc[B]}', '{B}')") == ""          # PC de B vazio
    um = banco.psql(f"select public.pegar_trabalho_pc('{pc[A]}', '{A}') -> 'payload' ->> 'n'")
    dois = banco.psql(f"select public.pegar_trabalho_pc('{pc[A]}', '{A}') -> 'payload' ->> 'n'")
    assert (um, dois) == ("1", "2")
    assert banco.psql(f"select public.pegar_trabalho_pc('{pc[A]}', '{A}')") == ""
    assert banco.psql(f"select count(*) from public.trabalhos_pc where estado = 'entregue'") == "2"
    assert banco.psql(f"select visto_em is not null from public.pcs where pc_id = '{pc[A]}'") == "t"


def test_app_le_so_os_seus_e_nao_escreve(banco):
    esp, pc = _preparar(banco)
    como_a = f"set role authenticated; select set_config('request.jwt.claim.sub', '{A}', false); "
    assert banco.psql(como_a + "select count(*) from public.pcs").splitlines()[-1] == "1"
    saida = banco.psql(como_a + f"update public.pcs set permitido = false where pc_id = '{pc[A]}'", erro_ok=True)
    assert "permission denied" in saida
    saida = banco.psql(como_a + "select * from public.config_admin", erro_ok=True)
    assert "permission denied" in saida
    saida = banco.psql(como_a + f"select public.pegar_trabalho_pc('{pc[A]}', '{A}')", erro_ok=True)
    assert "permission denied" in saida


def test_payload_grande_recusado_no_banco(banco):
    esp, pc = _preparar(banco)
    grande = "x" * 17000
    saida = banco.psql(f"insert into public.trabalhos_pc (pc_id, dono, espaco, tipo, payload) values "
                       f"('{pc[A]}', '{A}', '{esp[A]}', 't', '{{\"x\": \"{grande}\"}}')", erro_ok=True)
    assert "violates check constraint" in saida
