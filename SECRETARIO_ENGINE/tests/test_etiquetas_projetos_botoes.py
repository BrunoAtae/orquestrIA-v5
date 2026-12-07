"""P-55 etapas 3, 4 e 5 (pedido da Renata, 30/11/2026): #etiquetas e filtros, projetos com subtarefas e
progresso ▰▰▱, e botões no Telegram para marcar sem digitar."""
import pytest

from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido, Responder
from app.lista.etiquetas import extrair
from app.motor import ligar_telegram
from tests.fakes.telegram_falso import TelegramFalso
from tests.test_porte_v2 import DONO


def _frase(m, frase, ok=True):
    d = m.roteador.decidir(frase)
    assert isinstance(d, NovoPedido), (frase, d)
    req = m.estado.criar(d.task_type, d.payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    r = m.estado.carregar(req.request_id)
    if ok:
        assert r.status is Status.COMPLETED, (frase, r.error)
    return r


def _item(m, palavra):
    return next(i for i in m.lista.itens() if palavra in i.texto)


# ---------------------------------------------------------------- etapa 3: etiquetas e filtros
@pytest.mark.parametrize("texto,esperado", [
    ("lavar o quintal #casa", ("lavar o quintal", ["casa"])),
    ("#Brisa postar no insta #Saúde", ("postar no insta", ["brisa", "saude"])),
    ("lavar as toalhas", ("lavar as toalhas", [])),
    ("ver o preço R$#10", ("ver o preço R$#10", [])),  # # colado em palavra não é etiqueta
])
def test_extrair_etiquetas(texto, esperado):
    assert extrair(texto) == esperado


def test_anota_com_etiqueta_e_prioridade(motor):
    r = _frase(motor, "anota lavar o quintal #casa; urgente postar no insta #brisa")
    assert r.result["message"] == "Anotei na lista (hoje): lavar o quintal  #casa; 🔴 postar no insta  #brisa"
    assert _item(motor, "quintal").etiquetas == ["casa"] and _item(motor, "insta").prioridade == "alta"


def test_filtro_por_etiqueta_e_frases(motor):
    _frase(motor, "anota lavar o quintal #casa; postar no insta #brisa; regar as plantas #casa")
    for frase in ("#casa", "/ver casa", "tarefas da casa"):
        d = motor.roteador.decidir(frase)
        assert isinstance(d, Responder), frase
        assert d.texto.startswith("📋 #casa · 2 tarefas") and "insta" not in d.texto, frase
        assert ("📋 Hoje", "l:v:h") in d.botoes
    assert "Nenhuma tarefa aberta com #mercado" in motor.roteador.decidir("/ver mercado").texto
    assert motor.roteador.decidir("tarefas da semana") is not None  # não é etiqueta: segue o caminho normal


def test_filtro_urgentes_e_espera(motor):
    _frase(motor, "anota urgente pagar o boleto; consertar a máquina; lavar as toalhas")
    _frase(motor, "/espera máquina | esperando o técnico")
    t = motor.roteador.decidir("urgentes").texto
    assert t.startswith("📋 🔴 Urgentes · 1 tarefa") and "boleto" in t and "toalhas" not in t
    t = motor.roteador.decidir("o que está em espera?").texto
    assert t.startswith("📋 ⏸️ Em espera · 1 tarefa") and "máquina" in t


def test_etiquetar_depois_tirar_e_listar(motor):
    _frase(motor, "anota pagar o boleto")
    r = _frase(motor, "põe #brisa em pagar o boleto")
    assert r.result["message"].startswith("🏷️ Etiqueta #brisa: pagar o boleto")
    _frase(motor, "/etiqueta boleto | casa")
    assert _item(motor, "boleto").etiquetas == ["brisa", "casa"]
    t = motor.roteador.decidir("etiquetas").texto
    assert "#casa · 1 tarefa" in t and "#brisa · 1 tarefa" in t
    _frase(motor, "/tiraretiqueta boleto | casa")
    assert _item(motor, "boleto").etiquetas == ["brisa"]


def test_nenhuma_etiqueta_criada_sozinha(motor):
    _frase(motor, "anota lavar o quintal")
    assert motor.lista.etiquetas_em_uso() == {}
    assert "Eu não crio etiqueta sozinho" in motor.roteador.decidir("/etiquetas").texto


# ---------------------------------------------------------------- etapa 4: projetos
def test_projeto_cria_subtarefas_e_mostra_progresso(motor):
    r = _frase(motor, "projeto Festa da Sofia: convites, bolo; decoração #casa")
    assert r.result["message"].startswith("📁 Festa da Sofia: convites; bolo; decoração  #casa\n▱▱▱ 0/3")
    assert [i.projeto for i in motor.lista.abertos()] == ["Festa da Sofia"] * 3
    r = _frase(motor, "adiciona lembrancinhas no projeto festa")  # acha o projeto pelo pedaço do nome
    assert _item(motor, "lembrancinhas").projeto == "Festa da Sofia"
    r = _frase(motor, "fiz os convites")
    assert "📁 Festa da Sofia ▰▱▱▱ 1/4" in r.result["message"]
    t = motor.roteador.decidir("projeto festa").texto
    assert t.startswith("📁 Festa da Sofia\n▰▱▱▱  1 de 4 · 25%") and "☑️ convites" in t


def test_projeto_no_hoje_e_concluido(motor):
    _frase(motor, "anota lavar as toalhas")
    _frase(motor, "/projeto Mudança: caixas; transportadora")
    t = motor.roteador.decidir("hoje").texto
    assert "☐ PENDENTES DE HOJE · 1\n   ☐ lavar as toalhas" in t  # subtarefa não vira "pendente solta"
    assert "📁 Mudança  ▱▱ 0/2\n         ↳ próxima: caixas" in t
    r = _frase(motor, "fiz caixas; transportadora")
    assert "🎉 projeto concluído!" in r.result["message"]
    assert "Mudança" not in motor.roteador.decidir("hoje").texto  # terminado sai do HOJE
    assert "✅ Mudança  2/2" in motor.roteador.decidir("projetos").texto


def test_projeto_inexistente_nao_cria_nada(motor):
    d = motor.roteador.decidir("/projeto viagem")
    assert isinstance(d, Responder) and "Não achei o projeto" in d.texto
    assert motor.roteador.decidir("projeto viagem") is None or not isinstance(
        motor.roteador.decidir("projeto viagem"), NovoPedido)
    assert motor.lista.itens() == []


# ---------------------------------------------------------------- etapa 5: botões
def test_comandos_por_numero(motor):
    _frase(motor, "anota pagar o boleto; lavar as toalhas")
    n = _item(motor, "boleto").id
    assert motor.roteador.decidir(f"/fiz id:{n}").payload == {"ids": [n]}
    _frase(motor, f"/fiz id:{n}")
    r = _frase(motor, f"/fiz id:{n}", ok=False)  # tocar de novo num botão velho não fecha outra coisa
    assert r.status is Status.FAILED and "já não está aberto" in r.error.message
    assert [i.texto for i in motor.lista.abertos()] == ["lavar as toalhas"]


def test_hoje_tem_botoes(motor):
    _frase(motor, "anota pagar o boleto")
    d = motor.roteador.decidir("hoje")  # 01/12/2026: o HOJE é um menu de categorias
    n = _item(motor, "boleto").id
    assert ("☐ Tarefas · 1", "l:v:t") in d.botoes and ("🔄 Atualizar", "l:v:h") in d.botoes
    assert not any(cb.startswith("l:f:") for _r, cb in d.botoes)
    sub = motor.roteador.decidir("/tarefas")  # o submenu tem o ☑️ e o ⬅️ Voltar
    assert sub.texto.startswith("☐ Suas tarefas")
    assert ("☑️ pagar o boleto", f"l:f:{n}") in sub.botoes and ("⬅️ Voltar", "l:v:h") in sub.botoes


def _telegram(m):
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(m, falso, DONO)
    m.roteador.interpretar_livre = lambda t: pytest.fail("não devia chamar a IA")

    def rodar():
        for _ in range(4):
            servico.ler_uma_vez(espera_s=0)
            m.orquestrador.ciclo()
            servico.avisar()
    return falso, rodar


def test_tocar_no_botao_marca_feito_e_tira_o_botao(motor):
    _frase(motor, "anota pagar o boleto; lavar as toalhas")
    falso, rodar = _telegram(motor)
    falso.escrever("hoje")
    rodar()
    tela = falso.com_botoes()[-1]
    falso.clicar(tela.id, "Tarefas")  # menu → submenu ☐ Tarefas, na mesma mensagem
    rodar()
    assert falso.msgs[tela.id].texto.startswith("☐ Suas tarefas")
    falso.clicar(tela.id, "pagar o boleto")
    rodar()
    assert [i.texto for i in motor.lista.abertos()] == ["lavar as toalhas"]
    assert not any("boleto" in r for r, _c in falso.msgs[tela.id].botoes)  # o botão tocado sumiu
    assert any("Feito: pagar o boleto" in t for t in falso.textos())
    falso.clicar_dado(tela.id, f"l:f:{_item(motor, 'boleto').id}")  # o mesmo toque de novo: nada duplica
    rodar()
    assert len([i for i in motor.lista.itens() if i.status == "feita"]) == 1


def test_botoes_de_tela_trocam_a_mesma_mensagem(motor):
    _frase(motor, "/projeto Festa: convites; bolo")
    _frase(motor, "comprar leite")
    falso, rodar = _telegram(motor)
    falso.escrever("hoje")
    rodar()
    tela = falso.com_botoes()[-1]
    falso.clicar(tela.id, "Projetos")
    rodar()
    assert falso.msgs[tela.id].texto.startswith("📁 Seus projetos")
    falso.clicar(tela.id, "Festa")
    rodar()
    assert falso.msgs[tela.id].texto.startswith("📁 Festa\n▱▱  0 de 2")
    falso.clicar(tela.id, "convites")
    rodar()
    assert _item(motor, "convites").status == "feita"
    falso.escrever("compras")
    rodar()
    compras = falso.com_botoes()[-1]
    assert compras.texto.startswith("🛒") and any(c.startswith("l:c:") for _r, c in compras.botoes)
    falso.clicar(compras.id, "leite")
    rodar()
    assert any("No carrinho: leite" in t for t in falso.textos())


def test_botao_estranho_nao_faz_nada(motor):
    _frase(motor, "anota pagar o boleto")
    falso, rodar = _telegram(motor)
    falso.escrever("hoje")
    rodar()
    tela = falso.com_botoes()[-1]
    falso.clicar_dado(tela.id, "l:f:abc")
    rodar()
    assert falso.respostas_clique[-1][1].startswith("Esse botão venceu")
    assert len(motor.lista.abertos()) == 1
