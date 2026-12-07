"""Limpeza semanal do cache do Windows (26/11/2026). Só em pastas de mentira."""
import os
import time
from datetime import datetime, timedelta

from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido
from app.motor import montar
from app.modulos.limpeza import ModuloLimpeza
from app.workers.agendador import Agendador
from app.workers.limpeza import TarefaLimparCache, limpar
from tests.conftest import BR

DIA = 86400


def _arquivo(p, tamanho, idade_dias, agora):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * tamanho)
    os.utime(p, (agora - idade_dias * DIA, agora - idade_dias * DIA))


def test_so_apaga_o_que_esta_parado_e_pula_a_pasta_do_claude(tmp_path):
    agora = time.time()
    temp = tmp_path / "Temp"
    _arquivo(temp / "velho.tmp", 1000, 5, agora)
    _arquivo(temp / "instalador" / "a.cab", 3000, 9, agora)
    _arquivo(temp / "novo.tmp", 500, 0.1, agora)          # em uso agora: fica
    _arquivo(temp / "claude" / "sessao.txt", 100, 30, agora)  # sessões do Claude: nunca
    os.utime(temp / "instalador", (agora - 9 * DIA, agora - 9 * DIA))
    r = limpar([temp, tmp_path / "nao_existe"], idade_dias=2, agora=agora)
    assert r["apagados"] == 2 and r["bytes"] == 4000 and r["pastas"] == [str(temp)]
    assert (temp / "novo.tmp").exists() and (temp / "claude" / "sessao.txt").exists()
    assert not (temp / "velho.tmp").exists() and not (temp / "instalador" / "a.cab").exists()


def test_pedido_de_limpeza_conta_e_mostra_janela(cfg, relogio, tmp_path):
    agora = time.time()
    _arquivo(tmp_path / "T" / "x.tmp", 2 * 1024 * 1024, 10, agora)

    class Tela:
        janelas = []

        def mostrar_na_tela(self, texto, titulo=""):
            self.janelas.append((titulo, texto))
    tela = Tela()
    m = montar(cfg, relogio=relogio)
    m.orquestrador.executor.tarefas[TaskType.LIMPAR_CACHE] = TarefaLimparCache(tela, pastas=[tmp_path / "T"])
    req = m.estado.criar("limpar_cache", {}, origem="agendador", quando=relogio())
    for _ in range(4):
        m.orquestrador.ciclo()
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.COMPLETED and f.evidence.verification_method == "contagem_do_python"
    assert f.result["message"].startswith("🧹 Limpei o cache do Windows: liberei 2 MB (1 arquivos")
    assert len(tela.janelas) == 1 and "limpeza do cache" in tela.janelas[0][0]


def test_agendador_uma_vez_por_semana_e_recupera_pc_desligado(cfg, relogio):
    m = montar(cfg, relogio=relogio)
    segunda = datetime(2026, 11, 30, 9, 0, tzinfo=BR)  # segunda-feira
    hora = {"t": segunda}
    ag = Agendador(m.estado, lambda: hora["t"], a_cada_s=0,
                   horarios=ModuloLimpeza(None, 0, "10:00").horarios())
    assert ag.verificar() == []                       # antes das 10h
    hora["t"] = segunda + timedelta(days=2)           # PC só ligou na quarta
    [rid] = ag.verificar()
    assert m.estado.carregar(rid).task_type is TaskType.LIMPAR_CACHE
    hora["t"] = segunda + timedelta(days=5)
    assert ag.verificar() == []                       # já feita nesta semana
    hora["t"] = segunda + timedelta(days=7, hours=2)  # semana seguinte
    assert len(ag.verificar()) == 1


def test_limpar_pelo_telegram(cfg, relogio):
    r = montar(cfg, relogio=relogio).roteador
    assert r.decidir("/limpar") == NovoPedido(TaskType.LIMPAR_CACHE, {})
    assert r.decidir("limpa o cache") == NovoPedido(TaskType.LIMPAR_CACHE, {})
