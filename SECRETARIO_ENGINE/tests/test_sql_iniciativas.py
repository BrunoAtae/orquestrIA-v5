"""020: avisos_enviados aceita o tipo 'iniciativa' (uma vez por dia). Texto (sempre) + Postgres de verdade (se houver)."""
import uuid

from tests.sql_util import PASTA_NUVEM, banco, ler_sql  # noqa: F401

SQL = ler_sql("020_iniciativas.sql")
A = str(uuid.uuid4())


def test_so_troca_a_lista_de_tipos():
    assert "'lembrete', 'remedio', 'conta', 'aniversario', 'iniciativa'" in SQL
    assert "drop constraint if exists avisos_enviados_item_tipo_check" in SQL
    assert "create table" not in SQL


def test_iniciativa_entra_uma_vez_por_dia(banco):  # noqa: F811
    for arq in ("010_corpo.sql", "012_secretario.sql", "020_iniciativas.sql", "020_iniciativas.sql"):
        banco.arquivo(PASTA_NUVEM / arq)
    banco.psql(f"insert into auth.users (id) values ('{A}')")
    esp = banco.psql(f"select espaco from public.membros where usuario = '{A}'")
    ins = (f"insert into public.avisos_enviados (dono, espaco, item_tipo, item_id, marco, alvo) values "
           f"('{A}', '{esp}', 'iniciativa', 7, 'hora', '2026-12-07') on conflict do nothing returning id")
    assert banco.psql(ins) != ""
    assert banco.psql(ins) == ""                       # de novo no mesmo dia: não entra
    erro = banco.psql(f"insert into public.avisos_enviados (dono, espaco, item_tipo, item_id, marco, alvo) "
                           f"values ('{A}', '{esp}', 'outra_coisa', 1, 'hora', '2026-12-07')", erro_ok=True)
    assert "avisos_enviados_item_tipo_check" in erro
