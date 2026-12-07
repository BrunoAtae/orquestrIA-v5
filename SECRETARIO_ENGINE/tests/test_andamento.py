"""Etapa 4 da planta: o trabalho longo do Maestro avisa começo, andamento e fim (diário + Telegram)."""
from app.core.andamento import Andamento
from app.core.contracts import Status
from app.motor import montar
from tests.test_maestro import ClaudeTresPapeis, _aprovar, _ciclos


def test_diario_grava_e_avisa(tmp_path, relogio):
    a = Andamento(tmp_path, relogio)
    avisos = []
    a.avisar = avisos.append
    a.registrar("REQ-20261130-0001", "▶️ comecei", titulo="Teste")
    a.registrar("REQ-20261130-0001", "🔎 revisando", avisar=False)
    a.registrar("REQ-20261130-0001", "🏁 terminei", fim=True)
    d = a.ler("REQ-20261130-0001")
    assert [p["texto"] for p in d["passos"]] == ["▶️ comecei", "🔎 revisando", "🏁 terminei"]
    assert d["titulo"] == "Teste" and d["terminou"] is True
    assert avisos == ["▶️ comecei", "🏁 terminei"]
    r = a.recentes()
    assert r[0]["pedido"] == "REQ-20261130-0001" and r[0]["texto"] == "🏁 terminei" and r[0]["passos"] == 3


def test_aviso_que_falha_nao_derruba(tmp_path, relogio):
    a = Andamento(tmp_path, relogio)

    def quebra(_):
        raise RuntimeError("sem rede")
    a.avisar = quebra
    a.registrar("REQ-20261130-0002", "▶️ comecei")
    assert a.ler("REQ-20261130-0002")["passos"][0]["texto"] == "▶️ comecei"


def test_nome_de_arquivo_torto_e_recusado(tmp_path, relogio):
    import pytest
    with pytest.raises(ValueError):
        Andamento(tmp_path, relogio).registrar("../fora", "x")


def test_maestro_registra_comeco_tarefas_e_fim(cfg, relogio):
    (cfg.vault / "00_SISTEMA").mkdir(parents=True, exist_ok=True)
    (cfg.vault / "00_SISTEMA" / "INDEX.md").write_text("# índice", encoding="utf-8")
    m = montar(cfg, relogio=relogio, cli=ClaudeTresPapeis())
    avisos = []
    m.andamento.avisar = avisos.append
    plan = m.estado.criar("maestro_planejar", {"pedido": "monte um checklist de abertura da loja"},
                          origem="cli", quando=m.relogio())
    _ciclos(m)
    plan = m.estado.carregar(plan.request_id)
    textos_plano = [p["texto"] for p in m.andamento.ler(plan.request_id)["passos"]]
    assert textos_plano[0].startswith("🧠") and textos_plano[-1].startswith("📋")
    exe = plan.result["execucao"]
    _aprovar(m, exe)
    _ciclos(m)
    assert m.estado.carregar(exe).status is Status.COMPLETED
    d = m.andamento.ler(exe)
    textos = [p["texto"] for p in d["passos"]]
    assert textos[0].startswith("▶️") and "2 tarefa(s)" in textos[0]
    assert sum(t.startswith("⏳ Tarefa") for t in textos) == 2
    assert textos[-1].startswith("🏁") and d["terminou"] is True
    # no Telegram: começo do plano, começo da execução e as 2 tarefas (revisão e fim vêm na mensagem final)
    assert sum(a.startswith(("🧠", "▶️", "⏳")) for a in avisos) == 4


def test_conversa_mantem_o_digitando_aceso_e_mostra_o_que_faz(tmp_path):
    import threading
    import time

    from app.agents.conversa import RespostaConversa, ServicoConversa

    vistos = {}

    class Lenta:
        def responder(self, texto, canal):
            vistos["atual"] = dict(servico.atual)
            time.sleep(0.35)
            return RespostaConversa("ok")
    servico = ServicoConversa(Lenta(), threading.Event())
    servico.intervalo_s = 0.05
    acesos, entregues = [], []
    servico.pedir("monta um plano", "Telegram", entregues.append, enquanto=lambda: acesos.append(1))
    servico.uma(*servico.fila.get_nowait())
    assert entregues and entregues[0].resposta == "ok"
    assert len(acesos) >= 3  # renovou o "digitando..." várias vezes enquanto respondia
    assert vistos["atual"]["texto"] == "monta um plano" and servico.atual is None
