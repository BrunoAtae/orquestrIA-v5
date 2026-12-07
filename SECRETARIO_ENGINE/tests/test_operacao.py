"""Fase 7: supervisor (religa), parada a pedido, sinal de vida, backup e diagnóstico."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from app.diagnostico import diagnosticar
from app.motor import backup_vencido, fazer_backup_agora, montar
from app.supervisor import ESPERAS, arquivo_parar, supervisionar

ENGINE = Path(__file__).resolve().parents[1]


class Proc:
    def __init__(self, codigo):
        self.codigo = codigo

    def wait(self, timeout=None):
        return self.codigo


def test_supervisor_religa_depois_de_queda_e_para_quando_pedido(cfg):
    codigos = [1, 1, 0]  # caiu, caiu, parou a pedido
    esperas, avisos, cmds = [], [], []

    def iniciar(cmd):
        cmds.append(cmd)
        return Proc(codigos.pop(0))

    r = supervisionar(cfg, iniciar=iniciar, dormir=esperas.append, avisar=avisos.append)
    assert r == 0 and len(cmds) == 3
    assert cmds[0][-1] == "rodar"
    assert esperas == [ESPERAS[1], ESPERAS[2]]  # espera crescente (quedas rápidas seguidas)
    assert len(avisos) == 2 and "caiu" in avisos[0]


def test_supervisor_nao_religa_config_invalida_nem_segunda_copia(cfg):
    assert supervisionar(cfg, iniciar=lambda c: Proc(2), dormir=lambda s: None, avisar=lambda t: None) == 2
    assert supervisionar(cfg, iniciar=lambda c: Proc(3), dormir=lambda s: None, avisar=lambda t: None) == 3


def test_parar_com_o_arquivo_impede_religar(cfg):
    def iniciar(cmd):
        arquivo_parar(cfg).write_text("parar")
        return Proc(1)  # mesmo saindo com erro, havia pedido de parada

    assert supervisionar(cfg, iniciar=iniciar, dormir=lambda s: None, avisar=lambda t: None) == 0


def _config(tmp_path) -> Path:
    vault, privada = tmp_path / "vault", tmp_path / "privada"
    (vault / "00_SISTEMA").mkdir(parents=True)
    (vault / "00_SISTEMA" / "INDEX.md").write_text("# x", encoding="utf-8")
    arq = tmp_path / "config.toml"
    arq.write_text(f"vault = '{vault}'\npasta_privada = '{privada}'\nintervalo_ciclo_s = 0.1\n"
                   "tradutor_livre = false\nbatida_s = 1\n"
                   "resumo_manha_hora = ''\nlimpeza_cache_hora = ''\ntriagem_email = false\nvigia_ligado = false\n", encoding="utf-8")  # nunca o Gmail real
    return arq


def test_motor_de_verdade_para_com_main_parar_e_deixa_sinal_de_vida(tmp_path):
    config = _config(tmp_path)
    env = {**os.environ, "PYTHONUTF8": "1"}
    proc = subprocess.Popen([sys.executable, str(ENGINE / "main.py"), "--config", str(config), "rodar"],
                            cwd=ENGINE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    status = tmp_path / "vault" / "07_SISTEMA_DADOS" / "system_status.json"
    try:
        fim = time.monotonic() + 30
        while time.monotonic() < fim:
            try:
                if json.loads(status.read_text(encoding="utf-8"))["motor"].get("batida"):
                    break
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(0.1)
        r = subprocess.run([sys.executable, str(ENGINE / "main.py"), "--config", str(config), "parar"],
                           cwd=ENGINE, env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0
        assert proc.wait(timeout=30) == 0  # saiu sozinho, com código 0 (o supervisor não religaria)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
    motor = json.loads(status.read_text(encoding="utf-8"))["motor"]
    assert motor["batida"] and motor["desligado_em"]
    assert motor["backup"]["arquivos"] >= 1  # primeiro backup do dia foi feito e conferido
    retrato = json.loads((tmp_path / "privada" / "painel" / "estado.json").read_text(encoding="utf-8"))
    assert retrato["retrato"]["motor_desligado"]  # o painel do app vê que o motor desligou de propósito


def test_backup_pelo_motor(cfg, relogio):
    (cfg.vault / "00_SISTEMA").mkdir(parents=True)
    (cfg.vault / "00_SISTEMA" / "INDEX.md").write_text("# x", encoding="utf-8")
    m = montar(cfg, relogio=relogio)
    fazer_backup_agora(m)
    zips = list((cfg.vault / "09_ARQUIVO" / "BACKUPS").glob("vault_*.zip"))
    assert len(zips) == 1
    assert not backup_vencido(relogio().isoformat(), relogio(), 24)
    relogio.andar(hours=25)
    assert backup_vencido((relogio.agora.replace(day=24)).isoformat(), relogio(), 24)


def test_backup_que_falha_nao_derruba_o_motor(cfg, relogio):
    m = montar(cfg, relogio=relogio)  # vault sem 00_SISTEMA: o backup recusa
    fazer_backup_agora(m)
    st = json.loads((cfg.pasta_estado / "system_status.json").read_text(encoding="utf-8"))
    assert "erro" in st["motor"]["backup"]


def test_diagnostico_sem_motor(cfg):
    d = diagnosticar(cfg, verificar_claude=False)
    assert d["motor_rodando"] is False and d["ok"] is False
    assert d["contagem"] == {} and d["anomalias"] == []


# P-61: a porta do motor liga junto com o supervisor e é religada se cair.
class ProcPorta:
    """Processo falso da porta: fica 'rodando' até sair (codigo) ou até terminate()."""

    def __init__(self, codigo=None):
        import threading
        self.saiu = threading.Event()
        self.codigo = codigo
        self.terminado = False
        if codigo is not None:
            self.saiu.set()

    def wait(self, timeout=None):
        self.saiu.wait(timeout)
        return self.codigo

    def terminate(self):
        self.terminado = True
        self.codigo = 1
        self.saiu.set()

    def kill(self):
        self.terminate()


def _esperar(cond, s=5.0):
    fim = time.monotonic() + s
    while time.monotonic() < fim:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_porta_liga_com_o_supervisor_religa_com_codigo_novo_e_desliga_no_fim(cfg):
    from app.supervisor import VigiaPorta, comando_porta
    portas = []

    def iniciar_porta(cmd):
        assert cmd[-1] == "porta"
        portas.append(ProcPorta())
        return portas[-1]

    vigia = VigiaPorta(comando_porta(None), iniciar_porta)
    codigos = [4, 0]  # motor religa com código novo, depois para a pedido

    def iniciar_motor(cmd):
        _esperar(lambda: len(portas) >= 1)
        if codigos[0] == 0:
            _esperar(lambda: len(portas) >= 2)  # a porta já foi religada
        return Proc(codigos.pop(0))

    r = supervisionar(cfg, iniciar=iniciar_motor, dormir=lambda s: None, avisar=lambda t: None, vigia_porta=vigia)
    assert r == 0
    assert len(portas) == 2  # ligou + religou pelo código novo (sem espera de queda)
    assert portas[0].terminado and portas[1].terminado  # o supervisor saiu: a porta desliga junto


def test_porta_que_cai_e_religada_e_vaga_ocupada_espera(cfg, monkeypatch):
    import app.supervisor as sup
    monkeypatch.setattr(sup, "ESPERAS", (0.01,) * 6)
    monkeypatch.setattr(sup, "ESPERA_OCUPADA_S", 0.01)
    saidas = [1, sup.PORTA_OCUPADA, None]  # caiu, vaga ocupada, depois fica ligada
    portas = []

    def iniciar_porta(cmd):
        portas.append(ProcPorta(saidas.pop(0)))
        return portas[-1]

    vigia = sup.VigiaPorta(["x", "porta"], iniciar_porta)
    vigia.ligar()
    try:
        assert _esperar(lambda: len(portas) == 3)
    finally:
        vigia.desligar()
    assert portas[-1].terminado


def test_porta_falhando_ao_iniciar_nao_derruba_a_vigia(cfg, monkeypatch):
    import app.supervisor as sup
    monkeypatch.setattr(sup, "ESPERAS", (0.01,) * 6)
    tentativas = []

    def iniciar_porta(cmd):
        tentativas.append(1)
        if len(tentativas) < 3:
            raise OSError("python sumiu")
        return ProcPorta()

    vigia = sup.VigiaPorta(["x", "porta"], iniciar_porta)
    vigia.ligar()
    try:
        assert _esperar(lambda: vigia.ligacoes == 1 and len(tentativas) == 3)
    finally:
        vigia.desligar()


def test_porta_com_vaga_ocupada_sai_sem_trocar_a_senha(cfg):
    import socket
    from app.api.porta import arquivo_senha, servir
    arq = arquivo_senha(cfg)
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text("senha-da-porta-que-funciona", encoding="ascii")
    with socket.socket() as ocupante:
        ocupante.bind(("127.0.0.1", 0))
        ocupante.listen()
        vaga = ocupante.getsockname()[1]
        assert servir(cfg, vaga) == 3
    assert arq.read_text(encoding="ascii") == "senha-da-porta-que-funciona"
