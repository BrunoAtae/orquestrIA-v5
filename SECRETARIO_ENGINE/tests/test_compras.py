"""Lista de compras (pedido da Renata, 30/11/2026): separada da lista de tarefas, por seção do mercado, e as frases
que separam compra de tarefa sem IA."""
import pytest

from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido, Responder
from app.lista.compras import e_produto, secao


def _pedir(m, frase):
    d = m.roteador.decidir(frase)
    assert isinstance(d, NovoPedido), (frase, d)
    req = m.estado.criar(d.task_type, d.payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


def _compras(m):
    return next(x for x in m.modulos if x.nome == "compras").compras


@pytest.mark.parametrize("frase,itens", [
    ("comprar leite e pão", ["leite", "pão"]),
    ("Preciso comprar 2 kg de arroz, feijão e papel higiênico", ["2 kg de arroz", "feijão", "papel higiênico"]),
    ("acabou o café", ["café"]),
    ("O detergente acabou", ["detergente"]),
    ("anota pão e leite", ["pão", "leite"]),
    ("põe sabão em pó na lista de compras", ["sabão em pó"]),
    ("põe vela de aniversário na lista de compras", ["vela de aniversário"]),  # escrito "lista de compras": sempre
    ("me lembra de comprar fralda amanhã", ["fralda"]),
    ("compras: bananas, maçã e tomates", ["bananas", "maçã", "tomates"]),
])
def test_frases_de_compra_vao_para_a_lista_de_compras(motor, frase, itens):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.COMPRAS_ADICIONAR, d
    assert d.payload == {"itens": itens}


@pytest.mark.parametrize("frase,tipo", [
    ("anota pagar o boleto", TaskType.LISTA_ADICIONAR),
    ("anota pão e ligar pro contador", TaskType.LISTA_ADICIONAR),  # nem tudo é produto: fica nas tarefas
    ("fiz o pix", TaskType.LISTA_CONCLUIR),
])
def test_tarefa_continua_na_lista_de_tarefas(motor, frase, tipo):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, NovoPedido) and d.task_type is tipo


@pytest.mark.parametrize("frase", ["comprar passagem pra BH", "falta pagar a luz", "comprar pão às 18h",
                                   "compras do mês ficaram caras", "comprei um sapato"])
def test_na_duvida_nao_chuta(motor, frase):
    """Sem produto conhecido (ou com hora): não vira compra; segue para a conversa, que decide pelo /ajuda."""
    d = motor.roteador.decidir(frase)
    assert not (isinstance(d, NovoPedido) and d.task_type.value.startswith("compras_")), d


def test_secoes_do_mercado():
    assert secao("2 kg de arroz")[1] == "Mercearia"
    assert secao("leite condensado")[1] == "Mercearia"  # a palavra mais longa ganha de "leite"
    assert secao("leite")[1] == "Frios e laticínios"
    assert secao("bananas")[1] == "Hortifrúti"
    assert secao("saco de lixo")[1] == "Limpeza"
    assert secao("papel higiênico")[1] == "Higiene e farmácia"
    assert secao("vela de aniversário")[1] == "Outros"
    assert e_produto("3 pães") and not e_produto("pagar o boleto")


def test_ciclo_completo_e_lista_bonita(motor):
    for f in ["comprar leite e pão", "acabou o detergente", "/compras shoyu; vela"]:
        assert _pedir(motor, f).status is Status.COMPLETED
    r = _pedir(motor, "comprar leite")  # já estava: não duplica
    assert r.status is Status.COMPLETED and r.result["message"].startswith("Já estava na lista: leite")
    assert len(_compras(motor).abertos()) == 5
    assert motor.lista.abertos() == []  # a lista de tarefas não foi tocada

    r = _pedir(motor, "comprei pão e leite")
    assert r.status is Status.COMPLETED and r.result["message"].startswith("🧺 No carrinho: pão, leite")
    texto = motor.roteador.decidir("lista de compras").texto
    assert texto.startswith("🛒 Lista de compras · 3 itens")
    assert "🧽 Limpeza\n   ▫️ detergente" in texto and "📦 Outros" in texto
    assert "🧺 No carrinho hoje\n   ✅ leite\n   ✅ pão" in texto
    assert texto.index("🍚 Mercearia") < texto.index("🧽 Limpeza") < texto.index("📦 Outros")  # ordem do mercado

    r = _pedir(motor, "tira a vela da lista de compras")
    assert r.status is Status.COMPLETED
    r = _pedir(motor, "comprei tudo")
    assert r.status is Status.COMPLETED and "Lista de compras zerada" in r.result["message"]
    assert _compras(motor).abertos() == []


def test_comprar_item_que_nao_esta_na_lista_nao_mexe_em_nada(motor):
    _pedir(motor, "comprar leite e pão")
    d = motor.roteador.decidir("/comprei leite; queijo")
    req = motor.estado.criar(d.task_type, d.payload, origem="cli", quando=motor.relogio())
    for _ in range(6):
        motor.orquestrador.ciclo()
    r = motor.estado.carregar(req.request_id)
    assert r.status is Status.FAILED and "queijo" in r.error.message
    assert len(_compras(motor).abertos()) == 2  # nem o leite foi riscado


def test_ver_e_vazia_e_ajuda(motor):
    d = motor.roteador.decidir("o que falta comprar")
    assert isinstance(d, Responder) and "lista de compras está vazia" in d.texto
    assert isinstance(motor.roteador.decidir("/tirar tudo"), Responder)
    ajuda = motor.roteador.texto_ajuda()
    assert "/compras" in ajuda and "/comprei" in ajuda
