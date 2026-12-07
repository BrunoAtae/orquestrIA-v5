"""F1 Tarefa 2: SQL do corpo. Leitura do texto (sempre) + aplicação num Postgres de verdade (se houver)."""
import uuid

import pytest

from tests.sql_util import PASTA_NUVEM, banco, ler_sql, trecho_create_table  # noqa: F401

SQL = ler_sql("010_corpo.sql") if (PASTA_NUVEM / "010_corpo.sql").exists() else ""
TABELAS_DE_USUARIO = ["pedidos", "aprovacoes", "registro_operacao", "registro_auditoria", "registro_custo"]
TODAS = TABELAS_DE_USUARIO + ["espacos", "membros", "contador_pedidos", "idempotencia", "efeitos"]


@pytest.mark.parametrize("t", TABELAS_DE_USUARIO)
def test_tabela_tem_dono_espaco_e_rls(t):
    bloco = trecho_create_table(SQL, t)
    assert "dono" in bloco and "espaco" in bloco
    assert f"alter table public.{t} enable row level security" in SQL


@pytest.mark.parametrize("t", TODAS)
def test_toda_tabela_com_rls(t):
    assert f"alter table public.{t} enable row level security" in SQL


def test_auditoria_so_insercao():
    assert "revoke update, delete on public.registro_auditoria" in SQL
    assert "before update or delete on public.registro_auditoria" in SQL


def test_funcoes_so_para_o_servidor():
    for f in ("novo_request_id", "pegar_proximo_pedido"):
        assert f"grant execute on function public.{f}" in SQL
        assert f"revoke execute on function public.{f}" in SQL
    assert "to service_role" in SQL


def test_pode_rodar_de_novo():
    assert "create table if not exists" in SQL and "drop policy if exists" in SQL
    assert "create table public." not in SQL  # toda criação é "if not exists"


# ----------------------------------------------------------------- Postgres de verdade
A = str(uuid.uuid4())
B = str(uuid.uuid4())


def _aplicar(banco):
    banco.arquivo(PASTA_NUVEM / "010_corpo.sql")


def test_sql_aplica_duas_vezes(banco):
    _aplicar(banco)
    _aplicar(banco)


def test_espaco_pessoal_nasce_no_cadastro(banco):
    _aplicar(banco)
    banco.psql(f"insert into auth.users (id) values ('{A}')")
    linha = banco.psql(f"select e.tipo, m.papel from public.espacos e join public.membros m on m.espaco = e.id "
                       f"where m.usuario = '{A}'")
    assert linha == "pessoal|dono"


def test_request_id_sequencial_por_dia(banco):
    _aplicar(banco)
    ids = [banco.psql("select public.novo_request_id('2026-12-04')") for _ in range(3)]
    assert ids == ["REQ-20261204-0001", "REQ-20261204-0002", "REQ-20261204-0003"]
    assert banco.psql("select public.novo_request_id('2026-12-05')") == "REQ-20261205-0001"


def _pedido(banco, rid, prioridade, criado, status="queued", dono=A):
    esp = banco.psql(f"select espaco from public.membros where usuario = '{dono}'")
    banco.psql(f"insert into public.pedidos (request_id, dono, espaco, status, priority, task_type, created_at, "
               f"updated_at, versao, dados) values ('{rid}', '{dono}', '{esp}', '{status}', '{prioridade}', "
               f"'test_echo', '{criado}', '{criado}', 1, '{{\"request_id\": \"{rid}\"}}')")


def test_pegar_proximo_respeita_prioridade_e_idade(banco):
    _aplicar(banco)
    banco.psql(f"insert into auth.users (id) values ('{A}')")
    _pedido(banco, "REQ-20261204-0001", "low", "2026-12-04 08:00-03")
    _pedido(banco, "REQ-20261204-0002", "normal", "2026-12-04 09:00-03")
    _pedido(banco, "REQ-20261204-0003", "normal", "2026-12-04 08:30-03")
    _pedido(banco, "REQ-20261204-0004", "high", "2026-12-04 10:00-03", status="completed")
    assert banco.psql("select public.pegar_proximo_pedido() ->> 'request_id'") == "REQ-20261204-0003"


def test_auditoria_recusa_mudar_e_apagar(banco):
    _aplicar(banco)
    banco.psql(f"insert into auth.users (id) values ('{A}')")
    esp = banco.psql(f"select espaco from public.membros where usuario = '{A}'")
    banco.psql(f"insert into public.registro_auditoria (dono, espaco, ator, acao, alvo) "
               f"values ('{A}', '{esp}', 'dono', 'aprovou', 'REQ-20261204-0001')")
    assert "só aceita inserção" in banco.psql("update public.registro_auditoria set acao = 'x'", erro_ok=True)
    assert "só aceita inserção" in banco.psql("delete from public.registro_auditoria", erro_ok=True)


def test_rls_usuario_ve_so_os_seus(banco):
    _aplicar(banco)
    banco.psql(f"insert into auth.users (id) values ('{A}'), ('{B}')")
    _pedido(banco, "REQ-20261204-0001", "normal", "2026-12-04 08:00-03", dono=A)
    _pedido(banco, "REQ-20261204-0002", "normal", "2026-12-04 08:00-03", dono=B)
    vistos = banco.psql(f"set role authenticated; select set_config('request.jwt.claim.sub', '{A}', false); "
                        f"select string_agg(request_id, ',') from public.pedidos")
    assert vistos.splitlines()[-1] == "REQ-20261204-0001"
    gravar = banco.psql(f"set role authenticated; select set_config('request.jwt.claim.sub', '{A}', false); "
                        f"update public.pedidos set status = 'failed'; select count(*) from public.pedidos "
                        f"where status = 'failed'", erro_ok=True)
    assert gravar.splitlines()[-1] == "0"


def test_usuario_nao_chama_as_funcoes(banco):
    _aplicar(banco)
    saida = banco.psql("set role authenticated; select public.novo_request_id('2026-12-04')", erro_ok=True)
    assert "permission denied" in saida
