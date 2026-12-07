"""018: tabelas do aprendizado da noite. Leitura do texto (sempre) + Postgres de verdade (se houver)."""
import re
import uuid

from tests.sql_util import PASTA_NUVEM, banco, ler_sql, trecho_create_table  # noqa: F401

SQL = ler_sql("018_aprendizado.sql")
TABELAS = ["perfil_aprendido", "aprendizado_propostas", "presets", "aprendizado_feito"]
DO_APP = ["perfil_aprendido", "aprendizado_propostas", "presets"]
POLITICAS = re.findall(r'create policy "[^"]+" on public\.(\w+)\s+for (\w+) to (\w+)', SQL)


def test_todas_tem_dono_e_rls():
    for t in TABELAS:
        assert re.search(r"^\s*dono\s+uuid (primary key|not null) references auth\.users", trecho_create_table(SQL, t),
                         re.M), t
        assert f"alter table public.{t} enable row level security" in SQL


def test_app_so_le_as_proprias_e_a_marca_e_so_do_servidor():
    assert sorted(t for t, a, p in POLITICAS if (a, p) == ("select", "authenticated")) == sorted(DO_APP)
    assert "aprendizado_feito" not in {t for t, _, _ in POLITICAS}
    assert "revoke all on public.perfil_aprendido, public.aprendizado_propostas, public.presets, " \
           "public.aprendizado_feito\n  from anon, authenticated" in SQL


def test_proposta_nao_repete_e_comeca_pendente():
    bloco = trecho_create_table(SQL, "aprendizado_propostas")
    assert "unique (dono, tipo, chave)" in bloco and "default 'pendente'" in bloco
    assert "'preset', 'iniciativa'" in bloco
    assert "unique (dono, gatilho)" in trecho_create_table(SQL, "presets")


def test_memoria_aceita_a_origem_aprendido_e_pode_rodar_de_novo():
    assert "'nota', 'preferencia', 'vault', 'aprendido'" in SQL
    assert "create table public." not in SQL and "drop policy if exists" in SQL
    assert "to_regclass('public.memoria_trechos')" in SQL   # sem o 015, o passo é pulado (não quebra)


# ----------------------------------------------------------------- Postgres de verdade
A = str(uuid.uuid4())
B = str(uuid.uuid4())


def _preparar(banco):
    banco.arquivo(PASTA_NUVEM / "010_corpo.sql")
    banco.arquivo(PASTA_NUVEM / "018_aprendizado.sql")
    banco.arquivo(PASTA_NUVEM / "018_aprendizado.sql")   # de novo: não estraga
    banco.psql(f"insert into auth.users (id) values ('{A}'), ('{B}')")
    return {u: banco.psql(f"select espaco from public.membros where usuario = '{u}'") for u in (A, B)}


def test_app_le_so_as_suas_e_nao_escreve(banco):  # noqa: F811
    esp = _preparar(banco)
    for u in (A, B):
        banco.psql(f"insert into public.aprendizado_propostas (dono, espaco, tipo, chave, resumo, dados) values "
                   f"('{u}', '{esp[u]}', 'preset', 'agenda de hoje', 'x', '{{}}')")
        banco.psql(f"insert into public.perfil_aprendido (dono, espaco, texto) values ('{u}', '{esp[u]}', 'fala curto')")
    repetida = banco.psql(f"insert into public.aprendizado_propostas (dono, espaco, tipo, chave, resumo, dados) "
                          f"values ('{A}', '{esp[A]}', 'preset', 'agenda de hoje', 'x', '{{}}') "
                          f"on conflict do nothing returning 1")
    assert repetida == ""
    como_a = f"set role authenticated; select set_config('request.jwt.claim.sub', '{A}', false); "
    assert banco.psql(como_a + "select count(*) from public.aprendizado_propostas").splitlines()[-1] == "1"
    assert banco.psql(como_a + "select count(*) from public.perfil_aprendido").splitlines()[-1] == "1"
    assert "permission denied" in banco.psql(como_a + "update public.aprendizado_propostas set situacao = "
                                                      "'aprovada'", erro_ok=True)
    assert "permission denied" in banco.psql(como_a + "select * from public.aprendizado_feito", erro_ok=True)
    errado = banco.psql(f"insert into public.aprendizado_propostas (dono, espaco, tipo, chave, resumo, dados) values "
                        f"('{A}', '{esp[A]}', 'apagar_tudo', 'k', 'x', '{{}}')", erro_ok=True)
    assert "violates check constraint" in errado


def test_memoria_aceita_fato_aprendido_de_verdade(banco):  # noqa: F811
    if "ERROR" in banco.psql("create extension if not exists vector", erro_ok=True):
        import pytest
        pytest.skip("Postgres de teste sem pgvector")
    esp = _preparar(banco)
    banco.arquivo(PASTA_NUVEM / "015_memoria.sql")
    banco.arquivo(PASTA_NUVEM / "018_aprendizado.sql")
    vetor = "'[" + ",".join("0.1" for _ in range(384)) + "]'"
    ins = ("insert into public.memoria_trechos (dono, espaco, origem, origem_id, titulo, texto, hash, modelo, "
           f"dimensao, vetor) values ('{A}', '{esp[A]}', '{{o}}', 'fato:contador', 'Contador', 'é o João', 'h', 'm', "
           f"384, {vetor})")
    banco.psql(ins.replace("{o}", "aprendido"))
    assert "violates check constraint" in banco.psql(ins.replace("{o}", "inventada"), erro_ok=True)
