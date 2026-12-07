"""Linha de chegada da Fase 2 (PLANO.md): "uma solicitação de teste é criada, executada, validada e
recuperada após reiniciar o programa". Processo de verdade, morto à força (como queda de energia)."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[1]


def _cmd(config: Path, *args: str) -> list[str]:
    return [sys.executable, str(ENGINE / "main.py"), "--config", str(config), *args]


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    return env


def _ler(caminho: Path) -> dict:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def test_criar_executar_cair_e_recuperar(tmp_path):
    vault, privada = tmp_path / "vault", tmp_path / "privada"
    config = tmp_path / "config.toml"
    config.write_text(f"vault = '{vault}'\npasta_privada = '{privada}'\nintervalo_ciclo_s = 0.1\n"
                      "resumo_manha_hora = ''\nlimpeza_cache_hora = ''\ntriagem_email = false\nvigia_ligado = false\n",  # nunca ler o Gmail real no teste
                      encoding="utf-8")

    # 1. criar
    r = subprocess.run(_cmd(config, "criar", "--tipo", "test_echo", "--payload",
                            json.dumps({"texto": "linha de chegada", "segundos": 4})),
                       capture_output=True, text=True, env=_env(), cwd=ENGINE, timeout=60)
    assert r.returncode == 0, r.stderr
    rid = r.stdout.strip()
    arq_pedido = vault / "07_SISTEMA_DADOS" / "requests" / f"{rid}.json"
    arq_efeitos = vault / "07_SISTEMA_DADOS" / "effects" / f"{rid}.json"
    arq_trabalho = privada / "trabalho" / f"{rid}.txt"

    # 2. executar: liga o motor e espera o efeito ("escrever") ser confirmado
    proc = subprocess.Popen(_cmd(config, "rodar"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            env=_env(), cwd=ENGINE)
    try:
        fim = time.monotonic() + 30
        while time.monotonic() < fim:
            passos = _ler(arq_efeitos).get("passos", {})
            if passos.get("escrever", {}).get("estado") == "confirmado":
                break
            time.sleep(0.05)
        else:
            raise AssertionError("o motor não chegou a executar o passo")

        # uma segunda cópia é recusada enquanto a primeira roda
        r2 = subprocess.run(_cmd(config, "rodar", "--ate-ocioso"), capture_output=True, text=True,
                            env=_env(), cwd=ENGINE, timeout=60)
        assert r2.returncode == 3, r2.stdout + r2.stderr

        # 3. cair: mata o processo à força no meio da espera
        proc.kill()
        proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
    assert _ler(arq_pedido)["status"] == "running"  # ficou pela metade no disco

    # 4. religar: recupera e termina
    r3 = subprocess.run(_cmd(config, "rodar", "--ate-ocioso"), capture_output=True, text=True,
                        env=_env(), cwd=ENGINE, timeout=120)
    assert r3.returncode == 0, r3.stdout + r3.stderr
    assert "ficaram pela metade" in r3.stdout and rid in r3.stdout

    final = _ler(arq_pedido)
    caminho = [h["para"] for h in final["history"]]
    assert final["status"] == "completed"
    assert caminho == ["classified", "queued", "running", "interrupted", "queued", "running",
                       "verifying", "completed"]
    assert final["attempts"] == 2
    assert final["evidence"]["verified"] is True
    # o efeito não foi repetido: uma linha só, e o passo "escrever" rodou uma vez
    assert arq_trabalho.read_text(encoding="utf-8") == f"{rid}|linha de chegada\n"
    assert _ler(arq_efeitos)["passos"]["escrever"]["tentativas"] == 1

    status = _ler(vault / "07_SISTEMA_DADOS" / "system_status.json")
    assert status["motor"]["ultima_recuperacao"]["retomados"] == [rid]
    assert status["motor"]["contagem"] == {"completed": 1}
    assert status["motor"]["anomalias"] == []
