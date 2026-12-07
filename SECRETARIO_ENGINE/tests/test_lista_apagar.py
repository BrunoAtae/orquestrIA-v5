"""/apagar (pedido da Renata, 29/11/2026): tira o item da lista sem marcar como feito."""
import pytest

from app.agents.haiku import TradutorHaiku
from app.core.contracts import Status, TaskType
from app.core.router import Responder
from app.modulos.lista import frase_rapida
from app.motor import ligar_telegram
from tests.fakes.telegram_falso import TelegramFalso
from tests.test_porte_v2 import DONO, _pedir


def test_comando_e_apelido(motor):
    r = motor.roteador
    assert r.decidir("/apagar pão; farmácia").payload == {"buscas": ["pão", "farmácia"]}
    assert r.decidir("/delete pão").task_type is TaskType.LISTA_APAGAR
    assert isinstance(r.decidir("/apagar"), Responder)
    assert isinstance(r.decidir("/apagar tudo"), Responder)  # nunca limpa a lista de uma vez


@pytest.mark.parametrize("frase,comando", [
    ("apaga o pão da lista", "/apagar pão"),
    ("Tira a farmácia e o pão da minha lista", "/apagar farmácia; pão"),
    ("remove comprar café da lista", "/apagar comprar café"),
    ("apaga o arquivo do relatório", None),  # sem "da lista": nunca é a lista
])
def test_frase_so_com_da_lista(frase, comando):
    assert frase_rapida(frase) == comando


def test_apaga_sem_marcar_feito_e_some_da_lista(motor):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["comprar pão", "ir na farmácia"]})
    req = _pedir(m, TaskType.LISTA_APAGAR, {"buscas": ["pão"]})
    assert req.status is Status.COMPLETED and req.evidence.verified
    assert "Apaguei da lista: comprar pão" in req.result["message"]
    assert [i.texto for i in m.lista.abertos()] == ["ir na farmácia"]
    assert m.lista.feitos_no_dia(m.relogio().date()) == []  # não conta como feito
    assert [i.status for i in m.lista.itens() if i.texto == "comprar pão"] == ["cancelada"]  # ainda no arquivo


def test_ambiguo_ou_inexistente_nao_mexe_em_nada(motor):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["pagar boleto luz", "pagar boleto água"]})
    req = _pedir(m, TaskType.LISTA_APAGAR, {"buscas": ["boleto"]})
    assert req.status is Status.FAILED and "Achei 2" in req.error.message
    req = _pedir(m, TaskType.LISTA_APAGAR, {"buscas": ["luz", "xadrez"]})
    assert req.status is Status.FAILED
    assert len(m.lista.abertos()) == 2  # a "luz" não foi apagada porque "xadrez" não existe


def test_apaga_item_ja_feito(motor):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["pagar pix"]})
    _pedir(m, TaskType.LISTA_CONCLUIR, {"buscas": ["pix"]})
    assert _pedir(m, TaskType.LISTA_APAGAR, {"buscas": ["pix"]}).status is Status.COMPLETED
    assert m.lista.feitos_no_dia(m.relogio().date()) == []


def test_pelo_telegram_sem_haiku(motor):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["comprar pão"]})
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(m, falso, DONO)
    m.roteador.interpretar_livre = lambda t: pytest.fail("não devia chamar o Haiku")
    falso.escrever("apaga o pão da lista")
    for _ in range(4):
        servico.ler_uma_vez(espera_s=0)
        m.orquestrador.ciclo()
        servico.avisar()
    assert [t.texto for t in falso.para(DONO)] == ["✅ Apaguei da lista: comprar pão. Faltam 0 na lista"]


def test_haiku_entende_apagar():
    d = TradutorHaiku.decidir({"acao": "lista_apagar", "buscas": ["pão"]}, "tira o pão")
    assert d.task_type is TaskType.LISTA_APAGAR and d.payload == {"buscas": ["pão"]}


def test_comando_novo_na_lista_comeca_conversa_nova(tmp_path):
    """A Renata perguntou "conseguimos apagar?" e a sessão antiga respondeu que não havia comando."""
    import datetime

    from app.agents.conversa import Conversa
    from tests.test_maestro_unico import CLIConversa
    cli = CLIConversa()
    agora = lambda: datetime.datetime(2026, 11, 29, 22, 0)  # noqa: E731
    antiga = Conversa(cli, tmp_path / "v", tmp_path / "conv", "/fiz pix", agora)
    antiga.responder("oi", "Telegram")
    antiga.responder("de novo", "Telegram")
    assert cli.chamadas[1]["retomar"] == cli.chamadas[0]["session_id"]  # mesma lista: continua
    nova = Conversa(cli, tmp_path / "v", tmp_path / "conv", "/fiz pix\n/apagar pão", agora)
    nova.responder("conseguimos apagar?", "Telegram")
    assert cli.chamadas[2]["retomar"] is None and cli.chamadas[2]["session_id"] != cli.chamadas[0]["session_id"]
    nova.responder("e agora?", "Telegram")
    assert cli.chamadas[3]["retomar"] == cli.chamadas[2]["session_id"]  # e segue nessa sessão nova


def test_ia_com_um_apagar_por_item_vira_um_so():
    """A Renata pediu para apagar 5 itens e só saíam 3 por vez (limite de 3 comandos por resposta da IA)."""
    from app.agents.conversa import SISTEMA, SISTEMA_CODE, limpar_comandos
    cmds = ["/apagar proteína", "/apagar vegetais", "/delete fruta congelada", "/apagar leite", "/apagar café"]
    assert limpar_comandos(cmds, {"apagar", "delete"}) == ["/apagar proteína; vegetais; fruta congelada; leite; café"]
    assert limpar_comandos(["/fiz pix", "/hoje", "/fiz boleto"], {"fiz", "hoje"}) == ["/fiz pix; boleto", "/hoje"]
    assert limpar_comandos(["/resumo", "/hoje", "/emails", "/ajuda"]) == ["/resumo", "/hoje", "/emails", "/ajuda"]  # sem limite desde 01/12/2026
    assert "ponto e vírgula" in SISTEMA and "ponto e vírgula" in SISTEMA_CODE
