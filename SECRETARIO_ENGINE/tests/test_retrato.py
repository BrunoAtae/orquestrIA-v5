"""Retrato do painel (27/11/2026): o motor grava o que o painel mostra num arquivo privado, que o app do Claude lê."""
import json
import threading
import time

from app.core.contracts import Status
from app.painel.retrato import Retratista, arquivo_retrato, gravar_retrato


def _com_pedidos(motor):
    motor.estado.criar("test_echo", {"texto": "<b>oi</b>"}, origem="cli", quando=motor.relogio())
    espera = motor.estado.criar("test_approval", {"texto": "aprovar isto"}, origem="agendador", quando=motor.relogio())
    for _ in range(4):
        motor.orquestrador.ciclo()
    assert motor.estado.carregar(espera.request_id).status is Status.AWAITING_APPROVAL
    return espera


def test_retrato_tem_o_mesmo_que_o_painel_e_fica_fora_do_vault(cfg, motor):
    espera = _com_pedidos(motor)
    arq = gravar_retrato(cfg)
    assert arq == cfg.pasta_privada / "painel" / "estado.json"
    assert str(cfg.vault) not in str(arq)
    d = json.loads(arq.read_text(encoding="utf-8"))
    assert {"motor", "contagem", "esperando", "andamento", "recentes", "porteiro", "anomalias", "gerado_em"} <= set(d)
    assert d["esperando"][0]["id"] == espera.request_id and d["esperando"][0]["motivo"]
    assert d["retrato"]["intervalo_s"] == cfg.painel_retrato_s
    assert not list(arq.parent.glob("*.tmp"))  # trocou de uma vez, sem sobra


def test_retrato_nao_escreve_no_estado(cfg, motor):
    _com_pedidos(motor)
    antes = {p: p.stat().st_mtime_ns for p in cfg.pasta_estado.rglob("*") if p.is_file()}
    gravar_retrato(cfg)
    depois = {p: p.stat().st_mtime_ns for p in cfg.pasta_estado.rglob("*") if p.is_file()}
    assert antes == depois


def test_erro_no_retrato_nao_derruba_e_a_proxima_volta_tenta_de_novo(cfg):
    chamadas = []

    def coletor(c):
        chamadas.append(1)
        if len(chamadas) == 1:
            raise OSError("Drive ocupado")
        return {"gerado_em": "x"}

    r = Retratista(cfg, threading.Event(), coletor=coletor)
    r._uma()
    assert r.ultimo_erro == "OSError" and not arquivo_retrato(cfg).exists()
    r._uma()
    assert r.ultimo_erro is None and arquivo_retrato(cfg).exists()


def test_linha_propria_grava_ate_mandarem_parar_e_avisa_o_desligamento(cfg):
    cfg.dados["painel_retrato_s"] = 0.05
    parar = threading.Event()
    r = Retratista(cfg, parar, coletor=lambda c: {"gerado_em": time.time()})
    r.start()
    fim = time.monotonic() + 5
    while r.voltas < 3 and time.monotonic() < fim:
        time.sleep(0.02)
    assert r.voltas >= 3 and r.daemon
    parar.set()
    r.encerrar("2026-11-27T15:00:00-03:00")
    assert not r.is_alive()
    d = json.loads(arquivo_retrato(cfg).read_text(encoding="utf-8"))
    assert d["retrato"]["motor_desligado"] == "2026-11-27T15:00:00-03:00"


def test_desligado_na_configuracao(cfg):
    cfg.dados["painel_retrato_s"] = 0
    assert cfg.painel_retrato_s == 0  # o motor nem cria a linha (motor.rodar: só se > 0)


def test_pagina_do_app_le_dois_arquivos_e_so_grava_na_caixa_de_entrada():
    """A página do app tem acesso total; o limite é o código. Lê o retrato e a conversa; grava só a sua
    mensagem na caixa de entrada (writeFile + rename). Nada de apagar, rodar programa ou HTML."""
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parents[1] / "app" / "painel" / "app_claude" / "painel_app.html").read_text(encoding="utf-8")
    script = html.split('<script type="module">', 1)[1]
    for proibido in ("appendFile", ".rm(", "rmdir", "copyFile", "mkdir", "childProcess",
                     "pty", "shell.", "exec(", "spawn", "trashItem", "openPath", "innerHTML", "outerHTML",
                     "insertAdjacentHTML", "document.write", "eval(", "new Function", "fetch("):
        assert proibido not in script, proibido
    assert sorted(set(re.findall(r"desktop\.fs\.(\w+)", script))) == ["readFile", "rename", "writeFile"]
    assert sorted(re.findall(r"desktop\.fs\.readFile\((\w+)", script)) == ["CONVERSA", "RETRATO"]
    gravar = re.findall(r"desktop\.fs\.writeFile\(([^,]+),", script)
    renomear = re.findall(r"desktop\.fs\.rename\(([^,]+),([^)]+)\)", script)
    assert gravar == ['ENTRADA + id + ".tmp"']
    assert [(a.strip(), b.strip()) for a, b in renomear] == [('ENTRADA + id + ".tmp"', 'ENTRADA + id + ".json"')]
    assert '"~/.orquestria/painel/estado.json"' in script
    assert '"~/.orquestria/painel/conversa.json"' in script
    assert '"~/.orquestria/painel/entrada/"' in script
