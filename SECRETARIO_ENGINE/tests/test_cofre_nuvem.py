"""F7, Tarefa 1: cofre cifrado por usuário no Supabase (falso)."""
import logging

import pytest
from cryptography.fernet import Fernet

from app.integrations.cofre_nuvem import CofreSupabase
from app.nuvem.postgrest import ClientePostgrest
from tests.armazens import A, B, E, E2
from tests.fakes.postgrest_falso import PostgrestFalso

CHAVE = Fernet.generate_key()


@pytest.fixture
def base():
    falso = PostgrestFalso()
    return falso, ClientePostgrest("https://x.supabase.co", "chave", transporte=falso)


def test_grava_e_le_cifrado(base):
    falso, cli = base
    c = CofreSupabase(cli, A, E, "google", CHAVE)
    assert c.ler("google_refresh") is None
    c.gravar("google_refresh", "1//refresh-secreto")
    c.gravar("google_refresh", "1//refresh-novo")             # regrava (upsert), não duplica
    assert c.ler("google_refresh") == "1//refresh-novo"
    linhas = falso.tabela("credenciais_integracao")
    assert len(linhas) == 1 and "refresh" not in linhas[0]["valor_cifrado"]
    assert (linhas[0]["dono"], linhas[0]["espaco"], linhas[0]["provedor"]) == (A, E, "google")


def test_dono_a_nao_le_segredo_de_b(base):
    _falso, cli = base
    CofreSupabase(cli, B, E2, "google", CHAVE).gravar("google_refresh", "de-B")
    assert CofreSupabase(cli, A, E, "google", CHAVE).ler("google_refresh") is None
    assert CofreSupabase(cli, B, E2, "spotify", CHAVE).ler("google_refresh") is None   # outro provedor


def test_chave_errada_vira_nao_conectado(base, caplog):
    _falso, cli = base
    CofreSupabase(cli, A, E, "google", CHAVE).gravar("google_refresh", "segredo-123")
    with caplog.at_level(logging.WARNING):
        assert CofreSupabase(cli, A, E, "google", Fernet.generate_key()).ler("google_refresh") is None
    assert "ilegível" in caplog.text and "segredo-123" not in caplog.text


def test_apagar_tudo_so_do_provedor_e_dono(base):
    falso, cli = base
    for dono, esp, prov in ((A, E, "google"), (A, E, "spotify"), (B, E2, "google")):
        c = CofreSupabase(cli, dono, esp, prov, CHAVE)
        c.gravar("x", "1")
        c.gravar("y", "2")
    assert CofreSupabase(cli, A, E, "google", CHAVE).apagar_tudo() == 2
    restam = {(x["dono"], x["provedor"]) for x in falso.tabela("credenciais_integracao")}
    assert restam == {(A, "spotify"), (B, "google")}


def test_chave_do_cofre_invalida_recusada(base):
    _falso, cli = base
    with pytest.raises(ValueError, match="ORQUESTRIA_CHAVE_COFRE"):
        CofreSupabase(cli, A, E, "google", b"curta")
    with pytest.raises(ValueError):
        CofreSupabase(cli, A, E, "github", CHAVE)
