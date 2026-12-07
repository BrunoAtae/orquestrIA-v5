"""F1 Tarefa 7: fábrica do armazém, configuração estado_backend e atividades no orquestrador."""
import pytest

from app.config import ConfigErro, carregar_config
from app.core.armazem import Armazem, montar_armazem
from app.core.contracts import NAO_TERMINAIS, Status
from app.core.estado_supabase import EstadoSupabase
from app.core.registros import RegistrosMemoria, RegistrosSupabase
from app.core.state_manager import Estado
from app.motor import montar
from tests.armazens import A, E
from tests.fakes.postgrest_falso import PostgrestFalso

ENV = {"SUPABASE_URL": "https://teste.supabase.co", "SUPABASE_CHAVE_SERVICO": "chave-servico-teste"}


def _cfg(tmp_path, **mais):
    base = {"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"),
            "p2_autoaprovado": False, "tradutor_livre": False, "conversa_ligada": False, "triagem_email": False,
            "resumo_manha_hora": "", "limpeza_cache_hora": "", "vigia_ligado": False}
    base.update(mais)
    return carregar_config(arquivo=tmp_path / "nao_existe.toml", sobrescrever=base)


def test_padrao_e_arquivos(tmp_path):
    cfg = _cfg(tmp_path)
    assert cfg.estado_backend == "arquivos"
    a = montar_armazem(cfg, env={})
    assert isinstance(a, Armazem) and isinstance(a.estado, Estado) and isinstance(a.registros, RegistrosMemoria)


def test_supabase_sem_variaveis_recusa(tmp_path):
    with pytest.raises(ConfigErro, match="SUPABASE_CHAVE_SERVICO"):
        montar_armazem(_cfg(tmp_path, estado_backend="supabase"), env={})


def test_supabase_monta_com_variaveis(tmp_path):
    a = montar_armazem(_cfg(tmp_path, estado_backend="supabase"), env=ENV, transporte=PostgrestFalso())
    assert isinstance(a.estado, EstadoSupabase) and isinstance(a.registros, RegistrosSupabase)
    assert "chave-servico-teste" not in repr(a)


def test_backend_desconhecido_recusa(tmp_path):
    with pytest.raises(ConfigErro, match="estado_backend"):
        _cfg(tmp_path, estado_backend="mysql")


def test_nao_terminais():
    assert Status.COMPLETED not in NAO_TERMINAIS and Status.QUEUED in NAO_TERMINAIS


def _motor_supabase(tmp_path, relogio):
    cfg = _cfg(tmp_path, estado_backend="supabase")
    falso = PostgrestFalso()
    arm = montar_armazem(cfg, env=ENV, transporte=falso)
    # só o núcleo: módulos que gravam arquivo ficam desligados na nuvem (config.nuvem da F3)
    return montar(cfg, relogio=relogio, armazem=arm, integracoes={}, catalogo=[]), falso


def test_motor_supabase_sem_agendador(tmp_path, relogio):
    m, _ = _motor_supabase(tmp_path, relogio)
    assert m.agendador is None and isinstance(m.estado, EstadoSupabase)


def test_pedido_com_dono_gera_atividade(tmp_path, relogio):
    m, falso = _motor_supabase(tmp_path, relogio)
    req = m.estado.criar("test_echo", {"texto": "oi"}, "cli", relogio(), dono=A, espaco=E)
    for _ in range(5):
        m.orquestrador.ciclo()
    assert m.estado.carregar(req.request_id).status is Status.COMPLETED
    linhas = falso.tabela("registro_operacao")
    assert [(x["op_id"], x["situacao"], x["dono"]) for x in linhas] == [(req.request_id, "ok", A)]


def test_falha_aparece_como_falha(tmp_path, relogio):
    m, falso = _motor_supabase(tmp_path, relogio)
    req = m.estado.criar("create_reminder", {}, "cli", relogio(), dono=A, espaco=E)  # sem executor ligado
    for _ in range(5):
        m.orquestrador.ciclo()
    assert m.estado.carregar(req.request_id).status is Status.FAILED
    linha = falso.tabela("registro_operacao")[-1]
    assert linha["situacao"] == "falhou" and "não está ligada" in linha["resumo"]


def test_pedido_sem_dono_nao_gera_atividade(motor, relogio):
    reg = motor.orquestrador.registros
    req = motor.estado.criar("test_echo", {"texto": "oi"}, "cli", relogio())
    for _ in range(5):
        motor.orquestrador.ciclo()
    assert motor.estado.carregar(req.request_id).status is Status.COMPLETED
    assert reg is None or reg.operacoes == []


def test_registro_quebrado_nao_derruba_o_motor(tmp_path, relogio):
    m, falso = _motor_supabase(tmp_path, relogio)

    class Quebrado:
        def operacao(self, *a, **k):
            raise RuntimeError("banco caiu")
    m.orquestrador.registros = Quebrado()
    req = m.estado.criar("test_echo", {"texto": "oi"}, "cli", relogio(), dono=A, espaco=E)
    for _ in range(5):
        m.orquestrador.ciclo()
    assert m.estado.carregar(req.request_id).status is Status.COMPLETED
