"""Bloco de notas (pedido do usuário, 01/12/2026): áudio ou texto começando com "bloco de notas", separado por
assunto, guardado no Vault da instalação, e a resposta devolve o texto inteiro que foi anotado."""
from datetime import datetime

import pytest

from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido, Responder
from app.memory.bloco_notas import BlocoDeNotas, separar


def _pedir(m, frase):
    d = m.roteador.decidir(frase)
    assert isinstance(d, NovoPedido), (frase, d)
    req = m.estado.criar(d.task_type, d.payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


AUDIO_RENATA = ("Bloco de notas. Mudanças que a Renata quer no Telegram. Quero que o menu tenha letra maior, "
                "que a lista de compras mostre o preço e que o bot me lembre da feira no sábado.")


@pytest.mark.parametrize("frase,assunto,inicio", [
    (AUDIO_RENATA, "Mudanças que a Renata quer no Telegram", "Quero que o menu"),
    ("bloco de notas, ideias Brisa, kit de volta às aulas com planner", "Ideias Brisa", "kit de volta"),
    ("anota no bloco de notas: Vitale: cobrar a rede X na sexta", "Vitale", "cobrar a rede X"),
    ("Coloca isso no meu bloco de notas — viagem: levar carregador", "Viagem", "levar carregador"),
    ("nota: ligar pro contador sobre o PGDAS", "Ligar pro contador sobre o PGDAS", None),
    ("/nota Reunião com o pai: falar da folha por fora", "Reunião com o pai", "falar da folha"),
])
def test_frases_viram_nota_com_assunto(motor, frase, assunto, inicio):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.NOTA_ANOTAR, d
    if inicio is None:  # sem texto depois da pontuação: o assunto é Geral e a nota é tudo
        assert d.payload["assunto"] == "Geral" and d.payload["nota"] == "ligar pro contador sobre o PGDAS"
    else:
        assert d.payload["assunto"] == assunto
        assert d.payload["nota"].startswith(inicio)


def test_sem_pontuacao_vai_para_geral():
    assert separar("lembrar de ver o preço do frete grátis da shopee") == (
        "Geral", "lembrar de ver o preço do frete grátis da shopee")


@pytest.mark.parametrize("frase", ["bloco de notas", "Bloco de notas.", "minhas notas", "/notas"])
def test_bloco_sozinho_mostra(motor, frase):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, Responder) and "bloco de notas está vazio" in d.texto


@pytest.mark.parametrize("frase", ["anota pagar o boleto", "guarda que o contador é o João", "comprar leite"])
def test_nao_rouba_as_outras_funcoes(motor, frase):
    d = motor.roteador.decidir(frase)
    assert not (isinstance(d, NovoPedido) and d.task_type is TaskType.NOTA_ANOTAR), d


def test_ciclo_completo_devolve_o_texto_e_agrupa_por_assunto(motor, cfg):
    r = _pedir(motor, AUDIO_RENATA)
    assert r.status is Status.COMPLETED, r
    msg = r.result["message"]
    assert "Mudanças que a Renata quer no Telegram (1 nota)" in msg
    assert "lembre da feira no sábado." in msg  # o texto inteiro volta para quem ditou

    _pedir(motor, "bloco de notas, mudanças que a renata quer no telegram, botão de desfazer")  # mesmo assunto
    _pedir(motor, "bloco de notas, ideias Brisa, kit de volta às aulas")
    bloco = BlocoDeNotas(cfg.vault)
    assert [a["assunto"] for a in bloco.assuntos()] == ["Mudanças que a Renata quer no Telegram", "Ideias Brisa"]
    assert [a["quantidade"] for a in bloco.assuntos()] == [2, 1]

    arquivo = (cfg.vault / "01_MEMORIA" / "BLOCO_DE_NOTAS.md").read_text(encoding="utf-8")
    assert arquivo.startswith("---\nid: memoria-bloco-de-notas")
    # as duas notas do mesmo assunto ficam juntas, antes do assunto seguinte
    assert arquivo.index("botão de desfazer") < arquivo.index("## Ideias Brisa")

    lista = motor.roteador.decidir("/notas").texto
    assert "2 assuntos" in lista and "Mudanças que a Renata quer no Telegram (2 notas" in lista
    aberto = motor.roteador.decidir("/notas renata").texto
    assert "letra maior" in aberto and "botão de desfazer" in aberto and "volta às aulas" not in aberto
    busca = motor.roteador.decidir("/notas planner volta").texto  # palavra que não é assunto: busca no texto
    assert "Não achei" in busca
    assert "kit de volta" in motor.roteador.decidir("/notas volta aulas").texto


def test_repetir_o_pedido_nao_duplica(tmp_path):
    bloco = BlocoDeNotas(tmp_path)
    agora = datetime(2026, 12, 1, 14, 30)
    bloco.anotar("Teste", "uma nota", "REQ-20261201-0001", agora)
    bloco.anotar("Teste", "uma nota", "REQ-20261201-0001", agora)
    assert len(bloco.notas()) == 1


def test_segredo_nao_entra(motor, cfg):
    r = _pedir(motor, "bloco de notas, banco, a senha do app é 1234")
    assert r.status is Status.FAILED
    assert not (cfg.vault / "01_MEMORIA" / "BLOCO_DE_NOTAS.md").exists()


def test_aparece_no_ajuda(motor):
    assert "/nota Assunto: texto" in motor.roteador.texto_ajuda()
