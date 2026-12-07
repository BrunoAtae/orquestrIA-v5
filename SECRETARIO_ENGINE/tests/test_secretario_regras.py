"""F5, Tarefa 4: Nível 1, entender a frase por regras (sem IA)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.core.contracts import TaskType
from app.secretario.payloads import validar
from app.secretario.regras import entender
from tests.test_secretario_boleto import montar_bancario

SP = ZoneInfo("America/Sao_Paulo")
AGORA = datetime(2026, 12, 4, 10, 0, tzinfo=SP)   # sexta-feira


@pytest.mark.parametrize("texto,tipo", [
    ("me lembra de pagar a luz amanhã às 9h", "sec_lembrete_criar"),
    ("toda segunda às 7h academia", "sec_lembrete_criar"),
    ("aniversário da mãe 14/03", "sec_aniversario_criar"),
    ("comprar leite e pão", "sec_compras_adicionar"),
    ("comprei leite", "sec_compras_comprei"),
    ("anota: ideia do cardápio novo", "sec_nota_anotar"),
    ("o que tenho hoje", "sec_ver"),
    ("minhas contas", "sec_ver"),
    ("lista de compras", "sec_ver"),
    ("paguei a conta de luz", "sec_conta_paga"),
    ("para de me lembrar de academia", "sec_lembrete_parar"),
])
def test_regras_entendem(texto, tipo):
    i = entender(texto, AGORA, SP)
    assert i is not None and i.tipo == tipo and not i.pergunta
    validar(i.tipo, i.payload)   # todo payload que as regras montam passa na validação da tarefa


def test_lembrete_com_data_e_hora():
    i = entender("me lembra de pagar a luz amanhã às 9h", AGORA, SP)
    assert i.payload == {"texto": "pagar a luz", "quando": "2026-12-05T09:00:00-03:00", "tipo": "lembrete",
                         "repeticao": None}


def test_lembrete_so_com_hora_e_hoje_ou_amanha():
    assert entender("me lembra de ligar pro João às 15h", AGORA, SP).payload["quando"] == "2026-12-04T15:00:00-03:00"
    assert entender("me lembra de ligar pro João às 8h", AGORA, SP).payload["quando"] == "2026-12-05T08:00:00-03:00"


def test_lembrete_com_data_e_remedio():
    i = entender("me lembre de tomar o remédio 10/12 às 20:30", AGORA, SP)
    assert i.payload["quando"] == "2026-12-10T20:30:00-03:00" and i.payload["tipo"] == "remedio"


def test_repeticao_semanal_proxima_vez():
    i = entender("toda segunda às 7h academia", AGORA, SP)
    assert i.payload["repeticao"] == {"hora": "07:00", "dias": [0]}
    assert i.payload["quando"] == "2026-12-07T07:00:00-03:00"   # próxima segunda
    assert i.payload["texto"] == "academia"


def test_lembrete_sem_hora_pergunta():
    i = entender("me lembra de pagar a luz", AGORA, SP)
    assert i.tipo is None and i.pergunta == "Para quando? (ex.: amanhã às 9h)"
    i = entender("tomar remédio todo dia", AGORA, SP)
    assert i.tipo is None and "Que horas" in i.pergunta


def test_frase_estranha_devolve_none():
    assert entender("hmm aquilo lá sabe", AGORA, SP) is None
    assert entender("", AGORA, SP) is None


def test_aniversario_com_ano():
    i = entender("aniversário do João 02/05/1980", AGORA, SP)
    assert i.payload == {"nome": "João", "dia": 2, "mes": 5, "ano": 1980}
    assert entender("aniversário da mãe 14/03", AGORA, SP).payload == {"nome": "mãe", "dia": 14, "mes": 3,
                                                                      "ano": None}


def test_compras_varios_itens():
    assert entender("comprar leite, pão e café", AGORA, SP).payload == {"itens": ["leite", "pão", "café"]}
    assert entender("comprei leite e pão", AGORA, SP).payload == {"itens": ["leite", "pão"]}


def test_nota():
    assert entender("anota: ideia do cardápio novo", AGORA, SP).payload == {
        "assunto": "ideia do cardápio novo", "texto": "ideia do cardápio novo"}


def test_conta_por_linha_digitavel():
    linha = montar_bancario(fator=1000 + 656, centavos=15990)   # 22/02/2025 + 656 dias = 10/12/2026
    i = entender(f"conta de luz {linha}", AGORA, SP)
    assert i.tipo == "sec_conta_criar"
    assert i.payload["centavos"] == 15990 and i.payload["descricao"] == "luz"
    assert i.payload["vencimento"] == "2026-12-10"
    assert i.payload["linha_digitavel"] == linha


def test_conta_por_linha_com_dv_errado_explica():
    linha = montar_bancario(fator=1291, centavos=15990)
    errada = linha[:40] + str((int(linha[40]) + 1) % 10) + linha[41:]
    i = entender(f"boleto {errada}", AGORA, SP)
    assert i.tipo is None and "não conferem" in i.pergunta


def test_conta_por_valor_e_data():
    i = entender("conta de água R$ 89,90 vence 15/12", AGORA, SP)
    assert i.tipo == "sec_conta_criar"
    assert i.payload == {"descricao": "água", "centavos": 8990, "vencimento": "2026-12-15", "linha_digitavel": None}


def test_conta_sem_vencimento_pergunta():
    i = entender("conta de água R$ 89,90", AGORA, SP)
    assert i.tipo is None and "vence" in i.pergunta.lower()


def test_ver_diz_o_que():
    assert entender("o que tenho hoje", AGORA, SP).payload == {"o_que": "hoje"}
    assert entender("minhas contas", AGORA, SP).payload == {"o_que": "contas"}
    assert entender("lista de compras", AGORA, SP).payload == {"o_que": "compras"}


def test_validar_recusa_campo_a_mais_e_tipo_fora():
    with pytest.raises(ValueError):
        validar(TaskType.SEC_NOTA_ANOTAR, {"assunto": "a", "texto": "b", "dono": "x"})
    with pytest.raises(ValueError):
        validar(TaskType.TEST_ECHO, {})
    with pytest.raises(ValueError):
        validar(TaskType.SEC_CONTA_CRIAR, {"descricao": "x", "centavos": 0, "vencimento": "2026-12-10",
                                            "linha_digitavel": None})


@pytest.mark.parametrize("texto", ["quantos emails não lidos eu tenho", "Quantos emails no meu gmail, eu tenho não lidos?",
                                   "tenho email novo?", "chegou algum e-mail?", "o que tem no meu gmail",
                                   "e-mails não lidos"])
def test_email_em_frase_solta(texto):
    i = entender(texto, AGORA, SP)
    assert i is not None and i.tipo is TaskType.INT_EMAIL_LER, texto


@pytest.mark.parametrize("texto", ["manda um email pro joão", "responde o email da maria", "envia email"])
def test_mandar_email_nunca_vira_leitura(texto):
    i = entender(texto, AGORA, SP)
    assert i is None or i.tipo is not TaskType.INT_EMAIL_LER, texto


@pytest.mark.parametrize("texto,nome,dia,mes", [
    ("DIA 20/05 É MEU ANIVERSARIO", "você", 20, 5),
    ("meu aniversário é dia 20/05", "você", 20, 5),
    ("o meu aniversário é 20/05", "você", 20, 5),
    ("dia 03/04 é aniversário da Maria", "Maria", 3, 4),
    ("aniversário da Maria é dia 03/04", "Maria", 3, 4),
])
def test_aniversario_em_frase_solta(texto, nome, dia, mes):
    i = entender(texto, AGORA, SP)
    assert i is not None and i.tipo is TaskType.SEC_ANIVERSARIO_CRIAR, texto
    assert (i.payload["nome"], i.payload["dia"], i.payload["mes"]) == (nome, dia, mes)
    validar(i.tipo, i.payload)


@pytest.mark.parametrize("frase,tipo,payload", [
    ("Consultar agenda de hoje", "sec_ver", {"o_que": "hoje"}),
    ("minha agenda de hoje", "sec_ver", {"o_que": "hoje"}),
    ("me mostra a lista de compras", "sec_ver", {"o_que": "compras"}),
    ("ver minhas contas", "sec_ver", {"o_que": "contas"}),
    ("quero ver meus lembretes", "sec_ver", {"o_que": "lembretes"}),
    ("consultar agenda de amanhã", "int_agenda_ler", {"dia": "amanha"}),
])
def test_verbo_de_pedido_na_frente(frase, tipo, payload):
    i = entender(frase, AGORA, SP)
    assert i is not None and i.tipo.value == tipo and i.payload == payload


def test_verbo_sozinho_nao_vira_nada():
    assert entender("ver tudo", AGORA, SP) is None and entender("abre o spotify", AGORA, SP) is None
