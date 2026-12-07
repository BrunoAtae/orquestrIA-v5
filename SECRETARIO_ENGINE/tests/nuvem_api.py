"""Fixtures da API da nuvem: Supabase falso, login falso, motor de verdade (só o núcleo + módulos da nuvem)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.api.login_nuvem import LoginErro
from app.config import carregar_config
from app.core.armazem import montar_armazem
from tests.armazens import A, B, E, E2
from tests.fakes.postgrest_falso import PostgrestFalso

BR = timezone(timedelta(hours=-3))
ENV = {"SUPABASE_URL": "https://teste.supabase.co", "SUPABASE_CHAVE_SERVICO": "chave-servico-teste",
       "SUPABASE_CHAVE_PUBLICA": "chave-publica-teste", "ORQUESTRIA_ADMIN_ID": A}
TOKENS = {"tok-a": A, "tok-b": B}
HA = {"Authorization": "Bearer tok-a"}
HB = {"Authorization": "Bearer tok-b"}


class LoginFalso:
    def __init__(self):
        self.fora = False

    def usuario(self, token):
        if self.fora:
            raise LoginErro("login_indisponivel")
        if token not in TOKENS:
            raise LoginErro("login_vencido")
        return TOKENS[token]


class Relogio:
    def __init__(self):
        self.agora = datetime(2026, 12, 4, 10, 0, tzinfo=BR)

    def __call__(self):
        return self.agora

    def andar(self, **kw):
        self.agora += timedelta(**kw)


DA_NUVEM = ("secretario_nuvem", "integracoes_nuvem")   # os módulos que sobem no servidor


def cfg_nuvem(tmp_path, **mais):
    from app.modulos import CATALOGO
    base = {"modulos_desligados": [c.nome for c in CATALOGO if c.nome not in DA_NUVEM], "acesso_ao_pc": False,
            "vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"),
            "estado_backend": "supabase", "p2_autoaprovado": False, "tradutor_livre": False,
            "conversa_ligada": False, "triagem_email": False, "resumo_manha_hora": "",
            "limpeza_cache_hora": "", "vigia_ligado": False}
    base.update(mais)
    return carregar_config(arquivo=tmp_path / "nao_existe.toml", sobrescrever=base)


def semear_espacos(falso):
    for uid, esp in ((A, E), (B, E2)):
        falso.tabela("espacos").append({"id": esp, "tipo": "pessoal", "nome": "Pessoal"})
        falso.tabela("membros").append({"espaco": esp, "usuario": uid, "papel": "dono"})


@pytest.fixture
def nuvem(tmp_path):
    from app.api.nuvem import criar_app_nuvem
    from app.modulos.secretario_nuvem import ModuloSecretarioNuvem
    from app.motor import montar
    from fastapi.testclient import TestClient
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    cfg = cfg_nuvem(tmp_path, modulos_desligados=[])  # catálogo de teste: só o módulo da nuvem
    arm = montar_armazem(cfg, env=ENV, transporte=falso, agora=rel)
    motor = montar(cfg, relogio=rel, armazem=arm, integracoes={}, catalogo=[ModuloSecretarioNuvem])
    login = LoginFalso()
    app = criar_app_nuvem(arm, login, cfg, admin_id=A, relogio=rel)
    app.state.motor = motor   # como no montar_nuvem (as fotos acham o Gateway pelo motor)

    class N:
        pass
    n = N()
    n.cli, n.falso, n.arm, n.motor, n.login, n.relogio, n.app = TestClient(app), falso, arm, motor, login, rel, app

    def girar(vezes=5):
        for _ in range(vezes):
            motor.orquestrador.ciclo()
    n.girar = girar
    return n
