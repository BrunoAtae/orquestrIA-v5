"""Trava de instância: duas cópias nunca rodam juntas."""
import pytest

from app.lifecycle import JaEmExecucao, TravaInstancia


def test_segunda_trava_e_recusada_e_liberar_solta(tmp_path):
    arq = tmp_path / "locks" / "motor.lock"
    with TravaInstancia(arq):
        with pytest.raises(JaEmExecucao, match="outra cópia"):
            TravaInstancia(arq).adquirir()
    with TravaInstancia(arq):  # depois de liberar, pega de novo
        pass
