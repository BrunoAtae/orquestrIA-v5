"""Fixtures comuns: o mesmo teste roda no armazém de arquivos e no do Supabase (falso)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.state_manager import Estado
from app.nuvem.postgrest import ClientePostgrest
from tests.fakes.postgrest_falso import PostgrestFalso

BR = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 4, 10, 0, tzinfo=BR)
A = "0b6f3c1e-1111-4a2b-9c3d-00000000000a"
B = "0b6f3c1e-1111-4a2b-9c3d-00000000000b"
E = "7c1e9a2b-2222-4a2b-9c3d-0000000000e1"
E2 = "7c1e9a2b-2222-4a2b-9c3d-0000000000e2"
URL = "https://teste.supabase.co"


@pytest.fixture
def falso():
    return PostgrestFalso()


@pytest.fixture
def cliente(falso):
    return ClientePostgrest(URL, "chave-de-teste", falso)


@pytest.fixture
def supabase(cliente):
    from app.core.estado_supabase import EstadoSupabase
    return EstadoSupabase(cliente)


@pytest.fixture(params=["arquivos", "supabase_falso"])
def armazem(request, tmp_path):
    if request.param == "arquivos":
        return Estado(tmp_path)
    from app.core.estado_supabase import EstadoSupabase
    return EstadoSupabase(ClientePostgrest(URL, "chave-de-teste", PostgrestFalso()))
