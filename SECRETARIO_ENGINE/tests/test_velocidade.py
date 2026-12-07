"""Resposta rápida: o laço do motor acorda na hora em que chega mensagem (não espera os 2 s do intervalo)."""
import threading
import time

from app.servidor_nuvem import LacoNuvem


class _Orq:
    def __init__(self):
        self.voltas = 0
        self.viu = threading.Event()

    def ciclo(self):
        self.voltas += 1
        if self.voltas >= 2:
            self.viu.set()
        return False  # nada para fazer: o laço vai esperar


class _Motor:
    def __init__(self):
        self.parar = threading.Event()
        self.orquestrador = _Orq()
        self.estado = object()


def test_acordar_faz_a_volta_na_hora():
    motor = _Motor()
    laco = LacoNuvem(motor, intervalo_s=30)   # sem acordar, a 2ª volta só viria em 30 s
    laco.start()
    try:
        time.sleep(0.2)
        assert motor.orquestrador.voltas == 1
        inicio = time.monotonic()
        laco.acordar()
        assert motor.orquestrador.viu.wait(2), "o laço não acordou"
        assert time.monotonic() - inicio < 1
    finally:
        laco.parar()
        laco.join(2)
    assert not laco.is_alive()                # parar também acorda o laço (não espera os 30 s)


def test_mensagem_pela_api_acorda_o_laco(tmp_path):
    from fastapi.testclient import TestClient
    from app.servidor_nuvem import montar_nuvem
    from tests.fakes.postgrest_falso import PostgrestFalso
    from tests.nuvem_api import ENV, HA, LoginFalso, Relogio, cfg_nuvem, semear_espacos
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    motor, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=falso, login=LoginFalso(), relogio=rel)
    assert not laco._acordar.is_set()
    assert TestClient(app).post("/v1/mensagens", json={"texto": "oi"}, headers=HA).status_code == 202
    assert laco._acordar.is_set()
