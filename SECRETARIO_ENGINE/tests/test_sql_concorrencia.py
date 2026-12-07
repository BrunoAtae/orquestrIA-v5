"""Concorrência de verdade no Postgres: vários pedidos disparados NO MESMO INSTANTE contra o mesmo recurso.

Cada caso abre N conexões separadas (um `psql` por linha de execução). Todas esperam o mesmo horário do servidor
(`pg_sleep_until`) e só então rodam a mesma instrução, para forçar a corrida em vez de rodar em fila.
Os SQLs são os mesmos que o servidor usa pelo PostgREST:

- idempotência: `insert ... on conflict do nothing` (= `conflito_ignorar=True` em `IdempotenciaSupabase.reservar`);
- aprovação P2: a decisão é uma linha com chave `(request_id, rodada, tipo)` (= `AprovacoesSupabase._criar`);
- gravação do pedido: `update ... where versao = <a lida>` (= `EstadoSupabase.salvar`, trava otimista);
- número do pedido: `novo_request_id()`, contador com `on conflict do update`.

Em todos, o certo é: exatamente UM vence, os outros percebem e nada fica duplicado ou perdido.
Sem `ORQUESTRIA_PG_TESTE`, os testes são pulados (ver `tests/sql_util.py`).
"""
from __future__ import annotations

import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor

from tests.sql_util import PASTA_NUVEM, banco  # noqa: F401

N = 12  # conexões simultâneas por caso
DONO = str(uuid.uuid4())


def _preparar(banco) -> str:  # noqa: F811
    banco.arquivo(PASTA_NUVEM / "010_corpo.sql")
    banco.psql(f"insert into auth.users (id) values ('{DONO}')")
    return banco.psql(f"select espaco from public.membros where usuario = '{DONO}'")


def _ao_mesmo_tempo(banco, sql: str, n: int = N) -> list[str]:  # noqa: F811
    """Roda `sql` em n conexões separadas, todas liberadas no mesmo horário do servidor. Devolve a saída de cada."""
    largada = banco.psql("select (clock_timestamp() + interval '1.5 seconds')::text")

    def uma(_):
        r = subprocess.run(["psql", *banco.args, "-d", banco.nome, "-v", "ON_ERROR_STOP=1", "-qAt",
                            "-c", f"select pg_sleep_until('{largada}')", "-c", sql],
                           capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr)
        return r.stdout.strip()

    with ThreadPoolExecutor(max_workers=n) as ex:
        return list(ex.map(uma, range(n)))


def test_mesma_chave_de_idempotencia_ao_mesmo_tempo_reserva_uma_vez_so(banco):  # noqa: F811
    _preparar(banco)
    saidas = _ao_mesmo_tempo(banco, f"insert into public.idempotencia (dono, chave_hash) "
                                    f"values ('{DONO}', 'hash-da-chave-1') on conflict do nothing returning 'reservei'")
    assert saidas.count("reservei") == 1          # um só cria o pedido; os outros veem que a chave já existe
    assert banco.psql("select count(*) from public.idempotencia") == "1"


def test_dois_cliques_em_aprovar_ao_mesmo_tempo_gravam_uma_decisao_so(banco):  # noqa: F811
    espaco = _preparar(banco)
    saidas = _ao_mesmo_tempo(
        banco,
        f"insert into public.aprovacoes (request_id, rodada, tipo, dados, dono, espaco) "
        f"values ('REQ-20261206-0001', 1, 'decisao', '{{\"aprovado\": true}}', '{DONO}', '{espaco}') "
        f"on conflict do nothing returning 'decidi'")
    assert saidas.count("decidi") == 1            # o primeiro vence; os outros leem a decisão já gravada
    assert banco.psql("select count(*) from public.aprovacoes where tipo = 'decisao'") == "1"


def test_gravar_o_mesmo_pedido_ao_mesmo_tempo_so_um_trabalhador_vence(banco):  # noqa: F811
    espaco = _preparar(banco)
    banco.psql(f"insert into public.pedidos (request_id, dono, espaco, status, priority, task_type, created_at, "
               f"updated_at, versao, dados) values ('REQ-20261206-0002', '{DONO}', '{espaco}', 'queued', 'normal', "
               f"'teste', now(), now(), 0, '{{}}')")
    # todos leram versao = 0 e tentam avançar o pedido; a trava otimista deixa passar só um
    saidas = _ao_mesmo_tempo(banco, "update public.pedidos set status = 'running', versao = versao + 1, "
                                    "executando_por = pg_backend_pid()::text "
                                    "where request_id = 'REQ-20261206-0002' and versao = 0 returning 'peguei'")
    assert saidas.count("peguei") == 1
    assert banco.psql("select status || ' ' || versao from public.pedidos") == "running 1"


def test_numero_de_pedido_nunca_repete_mesmo_pedido_ao_mesmo_tempo(banco):  # noqa: F811
    _preparar(banco)
    ids = _ao_mesmo_tempo(banco, "select public.novo_request_id('2026-12-06')")
    assert len(set(ids)) == N                     # nenhum número repetido
    assert sorted(ids) == [f"REQ-20261206-{i:04d}" for i in range(1, N + 1)]   # e nenhum pulado
