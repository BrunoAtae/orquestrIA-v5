"""F2, Tarefa 4: trava anti-abuso do Secretário e alerta de gasto ao dono."""
import pytest

from app.gateway.contrato import GatewayErro
from app.gateway.livro import LivroMemoria
from app.gateway.trava import AlertaDono, TravaAbuso

A, B = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"


def test_trava_por_minuto(relogio):
    trava = TravaAbuso(LivroMemoria(relogio), relogio, por_minuto=3, teto_dia=1000)
    for _ in range(3):
        trava.conferir(A)
    with pytest.raises(GatewayErro) as e:
        trava.conferir(A)
    assert e.value.codigo == "devagar" and "3" not in e.value.frase  # sem número para o usuário


def test_janela_de_um_minuto_anda(relogio):
    trava = TravaAbuso(LivroMemoria(relogio), relogio, por_minuto=2, teto_dia=1000)
    trava.conferir(A)
    relogio.andar(seconds=30)
    trava.conferir(A)
    with pytest.raises(GatewayErro):
        trava.conferir(A)
    relogio.andar(seconds=31)  # a primeira saiu da janela
    trava.conferir(A)


def test_recusada_nao_entra_na_janela(relogio):
    trava = TravaAbuso(LivroMemoria(relogio), relogio, por_minuto=1, teto_dia=1000)
    trava.conferir(A)
    for _ in range(5):
        with pytest.raises(GatewayErro):
            trava.conferir(A)
    relogio.andar(seconds=60)
    trava.conferir(A)


def test_teto_diario(relogio):
    livro = LivroMemoria(relogio)
    trava = TravaAbuso(livro, relogio, por_minuto=1000, teto_dia=2)
    for _ in range(2):
        livro.custo("R", A, E, "falsa", "haiku", 1, 1, 1, papel="secretario")
    livro.custo("R", A, E, "falsa", "opus", 1, 1, 1, papel="maestro_executor")  # Maestro não conta aqui
    with pytest.raises(GatewayErro) as e:
        trava.conferir(A)
    assert e.value.codigo == "limite_do_dia"
    relogio.andar(days=1)
    trava.conferir(A)


def test_dono_diferente_nao_divide_trava(relogio):
    trava = TravaAbuso(LivroMemoria(relogio), relogio, por_minuto=1, teto_dia=1000)
    trava.conferir(A)
    trava.conferir(B)


def _alerta(relogio, livro, avisos, limite=100):
    return AlertaDono(livro, relogio, limite_micro_usd=limite, avisar=avisos.append)


def test_alerta_uma_vez_por_mes(relogio):
    livro, avisos = LivroMemoria(relogio), []
    alerta = _alerta(relogio, livro, avisos)
    livro.custo("R", A, E, "falsa", "haiku", 1, 1, 60, papel="secretario")
    alerta.depois_de_chamar()
    assert avisos == []
    livro.custo("R", B, E, "falsa", "haiku", 1, 1, 60, papel="secretario")  # soma de TODOS: 120 > 100
    alerta.depois_de_chamar()
    alerta.depois_de_chamar()
    livro.custo("R", B, E, "falsa", "haiku", 1, 1, 500, papel="secretario")
    alerta.depois_de_chamar()
    assert len(avisos) == 1 and "US$ 0.00" in avisos[0]


def test_alerta_ignora_o_maestro(relogio):
    livro, avisos = LivroMemoria(relogio), []
    livro.custo("R", A, E, "falsa", "opus", 1, 1, 10_000, papel="maestro_executor")
    _alerta(relogio, livro, avisos).depois_de_chamar()
    assert avisos == []


def test_alerta_volta_no_mes_seguinte(relogio):
    livro, avisos = LivroMemoria(relogio), []
    alerta = _alerta(relogio, livro, avisos)
    livro.custo("R", A, E, "falsa", "haiku", 1, 1, 200, papel="secretario")
    alerta.depois_de_chamar()
    relogio.andar(days=10)  # 24/11 → 04/12
    alerta.depois_de_chamar()
    assert len(avisos) == 1  # gasto de novembro não conta em dezembro
    livro.custo("R", A, E, "falsa", "haiku", 1, 1, 200, papel="secretario")
    alerta.depois_de_chamar()
    assert len(avisos) == 2


def test_aviso_que_falha_nao_derruba(relogio):
    livro = LivroMemoria(relogio)
    livro.custo("R", A, E, "falsa", "haiku", 1, 1, 200, papel="secretario")

    def quebra(_):
        raise RuntimeError("push fora")
    AlertaDono(livro, relogio, 100, quebra).depois_de_chamar()


@pytest.mark.parametrize("ruim", [0, -1, None, 2.5, True])
def test_sem_numeros_nao_monta(relogio, ruim):
    with pytest.raises(ValueError, match="calcular_cota"):
        TravaAbuso(LivroMemoria(relogio), relogio, por_minuto=ruim, teto_dia=10)
    with pytest.raises(ValueError, match="calcular_cota"):
        AlertaDono(LivroMemoria(relogio), relogio, limite_micro_usd=ruim, avisar=print)
