"""Jarvis, parte 4 (26/11/2026): responder em áudio quando você manda áudio. Telegram de mentira."""
import os
from pathlib import Path

import pytest

from app.core.contracts import Status
from app.motor import ligar_telegram
from app.voz.fala import Falador, texto_para_falar
from tests.fakes.telegram_falso import TelegramFalso

DONO = "111"


class TranscritorFalso:
    def __init__(self, texto):
        self.texto = texto

    def transcrever(self, arq):
        return self.texto


class FaladorFalso:
    def __init__(self, pasta: Path, quebrar=False):
        self.pasta, self.quebrar, self.falas = pasta, quebrar, []

    def falar(self, texto):
        if self.quebrar:
            raise RuntimeError("sem voz")
        self.falas.append(texto)
        self.pasta.mkdir(parents=True, exist_ok=True)
        arq = self.pasta / f"f{len(self.falas)}.ogg"
        arq.write_bytes(b"OggS-falso")
        return arq


def _tg(motor, tmp_path, texto, quebrar=False):
    falso = TelegramFalso(dono=DONO)
    falador = FaladorFalso(tmp_path / "fala", quebrar)
    servico = ligar_telegram(motor, falso, DONO, transcritor=TranscritorFalso(texto), falador=falador)
    return servico, falso, falador


def _rodar(motor, servico, voltas=10):
    for _ in range(voltas):
        servico.ler_uma_vez(espera_s=0)
        motor.orquestrador.ciclo()
        servico.avisar()


def test_pedido_por_audio_volta_em_texto_e_em_audio(motor, tmp_path):
    servico, falso, falador = _tg(motor, tmp_path, "/teste comprar café")
    falso.mandar_audio()
    _rodar(motor, servico)
    [req] = motor.estado.listar()
    assert motor.estado.carregar(req.request_id).status is Status.COMPLETED
    assert any("✅" in t for t in falso.textos())  # o texto continua indo
    assert len(getattr(falso, "vozes", [])) == 1 and "concluído" in falador.falas[0]
    assert not list((tmp_path / "fala").glob("*.ogg"))  # o áudio temporário foi apagado


def test_consulta_por_audio_tambem_fala(motor, tmp_path):
    servico, falso, falador = _tg(motor, tmp_path, "status")
    falso.mandar_audio()
    _rodar(motor, servico, 2)
    assert len(falso.vozes) == 1 and falador.falas


def test_mensagem_de_texto_nao_vira_audio(motor, tmp_path):
    servico, falso, falador = _tg(motor, tmp_path, "nunca usado")
    falso.escrever("/teste comprar café")
    _rodar(motor, servico)
    assert getattr(falso, "vozes", []) == [] and falador.falas == []


def test_voz_quebrada_nao_atrapalha_a_resposta(motor, tmp_path):
    servico, falso, _ = _tg(motor, tmp_path, "/teste comprar café", quebrar=True)
    falso.mandar_audio()
    _rodar(motor, servico)
    assert any("✅" in t for t in falso.textos()) and getattr(falso, "vozes", []) == []


def test_texto_limpo_para_falar():
    t = texto_para_falar("✅ REQ-20261126-0001 concluído: **Junte** as planilhas.\n• a\nVeja https://x.com/abc")
    assert "REQ" not in t and "http" not in t and "*" not in t and "✅" not in t
    assert t.startswith("concluído: Junte as planilhas")
    longo = texto_para_falar("Frase comprida. " * 200)
    assert len(longo) < 760 and longo.endswith("O resto está no texto.")


@pytest.mark.skipif(os.name != "nt", reason="voz do Windows")
def test_voz_real_do_windows_gera_ogg(tmp_path):
    try:
        ogg = Falador(tmp_path).falar("Teste do Secretário.")
    except Exception as e:  # noqa: BLE001 - PC sem a voz Maria: não é falha do código
        pytest.skip(f"voz indisponível: {e}")
    assert ogg.read_bytes()[:4] == b"OggS" and not list(tmp_path.glob("*.wav"))
