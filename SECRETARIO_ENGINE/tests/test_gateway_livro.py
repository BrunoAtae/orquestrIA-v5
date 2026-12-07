"""F2, Tarefa 3: livro de custo (protocolo, memória e adaptador para a F1)."""
from datetime import timedelta

import pytest

from app.gateway.livro import LivroDeCusto, LivroMemoria, LivroSobreRegistros, inicio_do_dia, inicio_do_mes

A, B = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"


def _anotar(livro, dono, custo, papel, op="REQ-1"):
    livro.custo(op, dono, E, "falsa", "haiku", 10, 5, custo, papel=papel)


def test_livro_memoria_cumpre_o_protocolo(relogio):
    assert isinstance(LivroMemoria(relogio), LivroDeCusto)


def test_soma_por_dono_e_papel(relogio):
    livro = LivroMemoria(relogio)
    _anotar(livro, A, 100, "maestro_executor")
    _anotar(livro, A, 30, "secretario")
    _anotar(livro, B, 999, "maestro_executor")
    desde = inicio_do_mes(relogio())
    assert livro.consumo_micro_usd(A, desde, {"maestro_executor", "maestro_revisor"}) == 100
    assert livro.consumo_micro_usd(A, desde) == 130


def test_soma_de_todos_para_o_alerta(relogio):
    livro = LivroMemoria(relogio)
    _anotar(livro, A, 30, "secretario")
    _anotar(livro, B, 40, "secretario")
    _anotar(livro, B, 500, "maestro_planejador")
    assert livro.consumo_micro_usd(None, inicio_do_mes(relogio()), {"secretario"}) == 70


def test_contagem_do_dia(relogio):
    livro = LivroMemoria(relogio)
    _anotar(livro, A, 1, "secretario")
    relogio.andar(days=1)
    _anotar(livro, A, 1, "secretario")
    _anotar(livro, A, 1, "secretario")
    assert livro.chamadas(A, inicio_do_dia(relogio()), {"secretario"}) == 2
    assert livro.chamadas(A, inicio_do_dia(relogio()) - timedelta(days=1), {"secretario"}) == 3


def test_livro_recusa_custo_torto(relogio):
    with pytest.raises(ValueError):
        LivroMemoria(relogio).custo("R", A, E, "falsa", "haiku", 1, 1, -5, papel="secretario")


class RegistrosDaF1:
    """Falso com EXATAMENTE a assinatura do `Registros.custo` do plano da F1 (sem papel)."""

    def __init__(self):
        self.linhas = []

    def custo(self, op_id: str, dono: str, espaco: str, provedor: str, modelo: str, tokens_entrada: int,
              tokens_saida: int, custo_micro_usd: int) -> None:
        self.linhas.append((op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd))


def test_registros_falso_da_f1_recebe_a_mesma_assinatura(relogio):
    reg = RegistrosDaF1()
    livro = LivroSobreRegistros(reg, consumo=lambda d, desde, p: 0, chamadas=lambda d, desde, p: 0)
    livro.custo("REQ-9", A, E, "claude_code", "haiku", 10, 5, 7, papel="secretario")
    assert reg.linhas == [("REQ-9#secretario", A, E, "claude_code", "haiku", 10, 5, 7)]  # papel no op_id (alternativa)


def test_registros_que_aceitam_papel_recebem_papel():
    class ComPapel(RegistrosDaF1):
        def custo(self, op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd, *,
                  papel=None):
            self.linhas.append((op_id, papel))
    reg = ComPapel()
    LivroSobreRegistros(reg, consumo=lambda *a: 0, chamadas=lambda *a: 0).custo(
        "REQ-9", A, E, "claude_code", "haiku", 1, 1, 1, papel="maestro_revisor")
    assert reg.linhas == [("REQ-9", "maestro_revisor")]


def test_sem_soma_da_f1_recusa_montar():
    with pytest.raises(NotImplementedError, match="consumo_micro_usd"):
        LivroSobreRegistros(RegistrosDaF1())


def test_inicio_do_mes_e_do_dia(relogio):
    assert inicio_do_mes(relogio()).day == 1 and inicio_do_mes(relogio()).hour == 0
    assert inicio_do_dia(relogio()).tzinfo is relogio().tzinfo
