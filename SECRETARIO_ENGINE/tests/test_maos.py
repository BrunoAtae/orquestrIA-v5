"""Mãos comuns do Windows e fichas dos aplicativos (app/maos, 02/12/2026)."""
from __future__ import annotations

import pytest

from app import maos
from app.maos.fichas import CONFERIR, FICHAS, Ficha
from app.workers import aplicativos, tarefas_playlist


def test_toda_ficha_tem_como_conferir_e_como_abrir():
    for chave, f in FICHAS.items():
        assert f.conferir in CONFERIR, f"{chave}: sem jeito de conferir"
        assert f.caminhos or "abrir" in f.links, f"{chave}: sem caminho nem link para abrir"
        assert f.processo, f"{chave}: sem processo"


def test_link_da_ficha_e_seguro():
    sp = FICHAS["spotify"]
    assert sp.link("abrir") == "spotify:"
    assert sp.link("buscar", "modo turbo") == "spotify:search:modo%20turbo"
    assert sp.link("buscar", "a&b /c") == "spotify:search:a%26b%20/c"
    with pytest.raises(KeyError):
        sp.link("apagar")


def test_ficha_nao_muda_depois_de_criada():
    with pytest.raises(Exception):
        FICHAS["spotify"].links["buscar"] = "outra:{valor}"  # type: ignore[index]
    with pytest.raises(Exception):
        FICHAS["spotify"].nome = "x"  # type: ignore[misc]


def test_abrir_aplicativo_usa_as_fichas_com_programa():
    assert set(aplicativos.APLICATIVOS) == {k for k, f in FICHAS.items() if f.caminhos}
    assert "spotify" not in aplicativos.APLICATIVOS  # o Spotify abre pelo link, não pelo /abrir
    assert aplicativos.Aplicativo is Ficha
    assert aplicativos.rodando is maos.processo_rodando


def test_teclas_de_midia():
    feitos = []
    maos.apertar_tecla_midia("proxima", lambda vk, scan, flags, extra: feitos.append((vk, flags)))
    assert feitos == [(0xB0, 1), (0xB0, 3)]
    assert tarefas_playlist.eventos_tecla_play_pause() == maos.eventos_tecla("play_pause")
    with pytest.raises(KeyError):
        maos.eventos_tecla("volume_infinito")


def test_esperar_ate_confere_sem_espera_fixa():
    vezes = iter([False, False, True])
    dormidas = []
    assert maos.esperar_ate(lambda: next(vezes), 5, dormidas.append, passo_s=1) is True
    assert dormidas == [1, 1]
    assert maos.esperar_ate(lambda: False, 2, lambda s: None, passo_s=1) is False
