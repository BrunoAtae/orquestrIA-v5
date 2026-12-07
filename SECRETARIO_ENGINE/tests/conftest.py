"""Base dos testes: Vault e pasta privada temporários, relógio controlado. Nunca toca no Vault real."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.config import carregar_config
from app.motor import montar

BR = timezone(timedelta(hours=-3))
PASTA_ENGINE = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _testados_isolado(tmp_path_factory, monkeypatch):
    """Cada teste lê/escreve um `testados.txt` temporário; o de verdade só é anotado no fim da bateria."""
    monkeypatch.setenv("ORQUESTRIA_TESTADOS", str(tmp_path_factory.mktemp("testados") / "testados.txt"))


@pytest.fixture(autouse=True)
def _sem_google_real(monkeypatch):
    """Nenhum teste toca o Google de verdade nem o cofre de senhas do PC (05/12/2026).

    Antes, `montar(cfg)` sem `integracoes` usava o Google real do cofre do Windows: no PC do dono, com o Google
    conectado, `/lembrete` nos testes criava evento DE VERDADE na Agenda. Agora o padrão vira um Google falso
    desconectado; quem precisa do Google conectado passa `integracoes_falsas(...)` (como o `motor` abaixo).
    """
    from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas
    monkeypatch.setattr("app.motor.integracoes_reais",
                        lambda cfg: integracoes_falsas(ServidorFalso(), conectado=False, fuso_nome=cfg.fuso_nome)[0])


def pytest_sessionfinish(session, exitstatus):
    """Bateria inteira passou numa pasta sem mudança fora de commit: anota a árvore (o /atualizar não repete)."""
    from app.workers.testados import anotar_se_passou
    if not hasattr(session.config, "workerinput"):  # com pytest-xdist, só o processo principal anota
        anotar_se_passou(session, int(exitstatus), PASTA_ENGINE)


class Relogio:
    def __init__(self):
        self.agora = datetime(2026, 11, 24, 21, 0, tzinfo=BR)

    def __call__(self) -> datetime:
        return self.agora

    def andar(self, **delta) -> None:
        self.agora += timedelta(**delta)


@pytest.fixture
def cfg(tmp_path):
    return carregar_config(arquivo=tmp_path / "nao_existe.toml",
                           sobrescrever={"vault": str(tmp_path / "vault"),
                                         "pasta_privada": str(tmp_path / "privada"),
                                         "intervalo_ciclo_s": 0.05,
                                         # o mecanismo de aprovação continua testado com a chave desligada;
                                         # a autoaprovação (padrão real) tem o próprio teste
                                         "p2_autoaprovado": False,
                                         "tradutor_livre": False,  # teste nunca chama o Claude real
                                         "conversa_ligada": False,  # a conversa tem testes próprios (CLI falso)
                                         "triagem_email": False,
                                         "resumo_manha_hora": "", "limpeza_cache_hora": "",  # o resumo da manhã tem teste próprio
                                         "vigia_ligado": False})


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def motor(cfg, relogio):
    from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas
    integ, _ = integracoes_falsas(ServidorFalso(), conectado=True, fuso_nome=cfg.fuso_nome)
    return montar(cfg, relogio=relogio, integracoes=integ)  # Google falso conectado: nunca a Agenda real
