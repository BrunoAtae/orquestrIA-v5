"""Porte da v2 (P-36): "como eu falo", lista do dia, áudio e rotinas. Tudo falso: sem rede, sem Whisper."""
from datetime import timedelta

import pytest

from app.agents.haiku import TradutorHaiku
from app.core.contracts import Status, TaskType
from app.core.permissions import hash_conteudo
from app.core.router import NovoPedido, Responder
from app.memory.como_eu_falo import ComoEuFalo
from app.motor import ligar_telegram, montar
from app.rotinas.base import Resultado
from app.voz.transcritor import TranscritorFalso
from tests.fakes.telegram_falso import TelegramFalso

DONO = "111"


def _rodar(m, n=6):
    for _ in range(n):
        m.orquestrador.ciclo()


def _pedir(m, tipo, payload, origem="cli"):
    req = m.estado.criar(tipo, payload, origem=origem, quando=m.relogio())
    _rodar(m)
    return m.estado.carregar(req.request_id)


# ---------------------------------------------------------------- como eu falo
def test_como_eu_falo_le_o_vault_sem_frontmatter_e_guarda_copia(tmp_path):
    vault, priv = tmp_path / "v", tmp_path / "p"
    arq = vault / "01_MEMORIA" / "COMO_EU_FALO.md"
    arq.parent.mkdir(parents=True)
    arq.write_text("---\nid: x\n---\n\n\"mete dale\" = pode fazer\n", encoding="utf-8")
    dic = ComoEuFalo(vault, priv)
    assert dic() == "\"mete dale\" = pode fazer"
    arq.unlink()  # Drive fora: usa a cópia local
    assert dic() == "\"mete dale\" = pode fazer"


def test_como_eu_falo_ausente_devolve_vazio_e_respeita_limite(tmp_path):
    assert ComoEuFalo(tmp_path / "v", tmp_path / "p")() == ""
    arq = tmp_path / "v" / "01_MEMORIA" / "COMO_EU_FALO.md"
    arq.parent.mkdir(parents=True)
    arq.write_text("a" * 50_000, encoding="utf-8")
    assert len(ComoEuFalo(tmp_path / "v", tmp_path / "p")()) == 20_000


def test_dicionario_vai_para_o_tradutor_como_dado_a_cada_mensagem(tmp_path):
    texto = {"v": "\"pix\" = pagamento"}
    t = TradutorHaiku(cli=None, pasta=tmp_path, hoje=lambda: "2026-11-25", dicionario=lambda: texto["v"])
    assert "<como_eu_falo>\n\"pix\" = pagamento\n</como_eu_falo>" in t.sistema()
    texto["v"] = "\"dale\" = sim"  # editou no Obsidian: vale na próxima mensagem
    assert "\"dale\" = sim" in t.sistema()
    assert "<como_eu_falo>" not in TradutorHaiku(cli=None, pasta=tmp_path, hoje=lambda: "x").sistema()


# ---------------------------------------------------------------- tradutor -> lista
@pytest.mark.parametrize("dados,tipo,payload", [
    ({"acao": "lista_adicionar", "itens": ["pagar pix", " ", "ligar contador"]}, TaskType.LISTA_ADICIONAR,
     {"itens": ["pagar pix", "ligar contador"]}),
    ({"acao": "lista_concluir", "buscas": ["pix"]}, TaskType.LISTA_CONCLUIR, {"buscas": ["pix"]}),
    ({"acao": "lista_concluir", "buscas": []}, TaskType.LISTA_VER, {"pergunta_quais": True}),
    ({"acao": "lista_adiar", "busca": "boleto", "para": ""}, TaskType.LISTA_ADIAR, {"busca": "boleto", "para": ""}),
    ({"acao": "lista_reabrir", "busca": "pix"}, TaskType.LISTA_REABRIR, {"busca": "pix"}),
    ({"acao": "rodar_rotina", "rotina": "zip_hotmail_hub"}, TaskType.ROTINA_ENSAIO, {"rotina_id": "zip_hotmail_hub"}),
])
def test_tradutor_monta_pedidos_da_lista(dados, tipo, payload):
    d = TradutorHaiku.decidir(dados, "texto")
    assert isinstance(d, NovoPedido) and d.task_type is tipo and d.payload == payload


def test_tradutor_sem_item_nao_cria_pedido():
    assert isinstance(TradutorHaiku.decidir({"acao": "lista_adicionar", "itens": []}, "x"), Responder)
    assert isinstance(TradutorHaiku.decidir({"acao": "lista_adiar", "busca": ""}, "x"), Responder)


def test_lembrete_so_com_hora_vira_hoje_ou_amanha(relogio):
    from app.modulos.lista import unificar as completar_data
    relogio.agora = relogio.agora.replace(hour=18, minute=3)
    d = TradutorHaiku.decidir({"acao": "lembrete", "lembrete": {"descricao": "dar comida", "hora": "20:00"}}, "x")
    assert completar_data(d, relogio()).payload["date"] == "2026-11-24"  # 20h ainda não chegou: hoje
    d = TradutorHaiku.decidir({"acao": "lembrete", "lembrete": {"descricao": "acordar", "hora": "07:00"}}, "x")
    assert completar_data(d, relogio()).payload["date"] == "2026-11-25"  # 7h já passou: amanhã
    d = TradutorHaiku.decidir({"acao": "lembrete", "lembrete": {"descricao": "comprar café"}}, "x")
    d = completar_data(d, relogio())  # sem hora: é item da lista de hoje
    assert d.task_type is TaskType.LISTA_ADICIONAR and d.payload == {"itens": ["comprar café"], "dia": ""}
    d = TradutorHaiku.decidir({"acao": "lembrete", "lembrete": {"descricao": "pagar boleto", "data": "2026-11-27"}}, "x")
    assert completar_data(d, relogio()).payload == {"itens": ["pagar boleto"], "dia": "2026-11-27"}


def test_lembrete_com_hora_vai_para_a_lista_e_para_a_agenda(cfg, relogio):
    from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas
    srv = ServidorFalso()
    integ, _ = integracoes_falsas(srv)
    m = montar(cfg, relogio=relogio, integracoes=integ)
    d = m.roteador.decidir("/lembrete 22h dar comida pro cachorro")
    assert d.task_type is TaskType.CREATE_REMINDER and d.payload["date"] == "2026-11-24"
    r = _pedir(m, d.task_type, d.payload)
    assert r.status is Status.COMPLETED and len(srv.eventos) == 1
    assert r.result["message"] == "Anotei pra hoje às 22:00: dar comida pro cachorro. Pus alarme no celular (Google Agenda)"
    assert [i.texto for i in m.lista.abertos()] == ["dar comida pro cachorro (às 22:00)"]
    assert m.roteador.decidir("/lembrete comprar café").task_type is TaskType.LISTA_ADICIONAR


def test_erro_de_pedido_incompleto_vem_em_portugues(motor):
    r = _pedir(motor, TaskType.CREATE_REMINDER, {"description": "x", "date": "", "time": "20:00"})
    assert r.status is Status.FAILED
    assert "pydantic" not in r.error.message and "validation error" not in r.error.message
    assert r.error.message.startswith("Falta a data do lembrete")


# ---------------------------------------------------------------- repetição
@pytest.mark.parametrize("frase,esperado", [
    ("tomar remédio todo dia às 20h", {"texto": "tomar remédio", "hora": "20:00", "dias": list(range(7))}),
    ("preciso tomar remédio todos os dias 20:30", {"texto": "tomar remédio", "hora": "20:30", "dias": list(range(7))}),
    ("me lembra de regar as plantas toda segunda e quinta 9h",
     {"texto": "regar as plantas", "hora": "09:00", "dias": [0, 3]}),
    ("academia dia útil às 7h", {"texto": "academia", "hora": "07:00", "dias": [0, 1, 2, 3, 4]}),
    ("conferir o caixa toda sexta", {"texto": "conferir o caixa", "hora": "", "dias": [4]}),
    ("pagar o pix amanhã", None),
])
def test_entende_repeticao_sem_haiku(frase, esperado):
    from app.modulos.lista import repeticao
    assert repeticao(frase) == esperado


@pytest.fixture
def m_agenda(cfg, relogio):
    from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas
    srv = ServidorFalso()
    integ, _ = integracoes_falsas(srv)
    return montar(cfg, relogio=relogio, integracoes=integ), srv


def _modulo(m, nome):
    return next(x for x in m.modulos if x.nome == nome)


def test_repetir_todo_dia_lista_e_alarme(m_agenda, relogio):
    materializar_hoje = lambda m: _modulo(m, "lista").materializar()  # noqa: E731
    m, srv = m_agenda  # relógio: 24/11 21h
    m.roteador.interpretar_livre = lambda t: pytest.fail("não devia chamar o Haiku")
    d = m.roteador.decidir("tomar remédio todo dia às 22h")
    r = _pedir(m, d.task_type, d.payload)
    assert r.status is Status.COMPLETED, r.error
    assert r.result["message"] == ("🔁 todo dia às 22:00: tomar remédio. Entra sozinho na lista. "
                                   "Toca alarme no celular (Google Agenda).")
    [ev] = srv.eventos.values()
    assert ev["recurrence"] == ["RRULE:FREQ=DAILY"] and ev["start"]["dateTime"].startswith("2026-11-24T22:00")
    assert [i.texto for i in m.lista.abertos()] == ["tomar remédio (às 22:00)"]  # hoje já entrou
    _pedir(m, TaskType.LISTA_CONCLUIR, {"buscas": ["remedio"]})
    assert m.lista.abertos() == []
    relogio.andar(days=1)  # dia seguinte: volta sozinho
    assert materializar_hoje(m) == 1 and materializar_hoje(m) == 0
    assert [(i.texto, i.dia) for i in m.lista.abertos()] == [("tomar remédio (às 22:00)", "2026-11-25")]
    ver = m.roteador.decidir("hoje").texto
    assert "◷ 22:00  tomar remédio 🔁" in ver  # 📋 HOJE novo (30/11/2026)


def test_repetir_com_hora_ja_passada_comeca_amanha(m_agenda):
    m, srv = m_agenda  # 21h
    d = m.roteador.decidir("tomar remédio todo dia às 20h")
    r = _pedir(m, d.task_type, d.payload)
    assert r.result["message"].endswith("Começa amanhã.") and m.lista.abertos() == []
    [ev] = srv.eventos.values()
    assert ev["start"]["dateTime"].startswith("2026-11-25T20:00")


def test_repetir_so_em_alguns_dias(m_agenda, relogio):
    materializar_hoje = lambda m: _modulo(m, "lista").materializar()  # noqa: E731
    m, srv = m_agenda  # 24/11/2026 é terça
    d = m.roteador.decidir("conferir o caixa toda sexta 10h")
    _pedir(m, d.task_type, d.payload)
    assert m.lista.abertos() == []
    assert list(srv.eventos.values())[0]["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=FR"]
    relogio.andar(days=3)  # sexta
    materializar_hoje(m)
    assert [i.texto for i in m.lista.abertos()] == ["conferir o caixa (às 10:00)"]


def test_parar_de_lembrar(m_agenda):
    m, srv = m_agenda
    m.roteador.interpretar_livre = lambda t: pytest.fail("não devia chamar o Haiku")
    d = m.roteador.decidir("tomar remédio todo dia às 22h")
    _pedir(m, d.task_type, d.payload)
    assert "tomar remédio: todo dia às 22:00" in m.roteador.decidir("recorrentes").texto
    d = m.roteador.decidir("parar de lembrar o remédio")
    assert d.task_type is TaskType.LISTA_PARAR
    r = _pedir(m, d.task_type, d.payload)
    assert r.status is Status.COMPLETED and r.result["message"].startswith("Parei: tomar remédio")
    assert m.lista.abertos() == [] and m.lista.recorrentes() == []
    [ev] = srv.eventos.values()
    assert ev["recurrence"][0].startswith("RRULE:FREQ=DAILY;UNTIL=20261124")  # agenda: encerrado, não apagado
    assert "Nada se repetindo" in m.roteador.decidir("recorrentes").texto


def test_haiku_repetir_e_parar():
    d = TradutorHaiku.decidir({"acao": "repetir", "repetir": {"texto": "academia", "hora": "07:00",
                                                              "dias": ["seg", "qua"]}}, "x")
    assert d.task_type is TaskType.LISTA_REPETIR and d.payload == {"texto": "academia", "hora": "07:00", "dias": [0, 2]}
    d = TradutorHaiku.decidir({"acao": "parar_repeticao", "busca": "academia"}, "x")
    assert d.task_type is TaskType.LISTA_PARAR


# ---------------------------------------------------------------- comandos
def test_comandos_da_lista(motor):
    r = motor.roteador
    d = r.decidir("/lista pagar pix; ligar pro contador")
    assert d.task_type is TaskType.LISTA_ADICIONAR and d.payload == {"itens": ["pagar pix", "ligar pro contador"]}
    assert "✨ Nenhuma tarefa por enquanto." in r.decidir("/hoje").texto  # leitura: resposta na hora
    assert r.decidir("/fiz tudo").texto.startswith("Tudo o quê?")  # "fiz tudo" nunca fecha item
    assert r.decidir("/fiz pix; boleto").payload == {"buscas": ["pix", "boleto"]}
    assert r.decidir("/adiar boleto | 28/11").payload == {"busca": "boleto", "para": "2026-11-28"}
    assert isinstance(r.decidir("/fiz"), Responder)
    assert r.decidir("/rodar zip_hotmail_hub").task_type is TaskType.ROTINA_ENSAIO
    assert r.decidir("/rodar zip_hotmail_hub real").task_type is TaskType.ROTINA_REAL


@pytest.mark.parametrize("texto", ["📋 Hoje", "hoje", "O que falta?", "Lista do dia"])
def test_palavra_solta_e_botao_funcionam_sem_barra_e_sem_haiku(motor, texto):
    motor.roteador.interpretar_livre = lambda t: pytest.fail("não devia chamar o Haiku")
    assert motor.roteador.decidir(texto).texto.startswith("📋")


@pytest.mark.parametrize("frase,comando", [
    ("fiz o pix", "/fiz pix"),
    ("Já paguei o pix e o boleto da luz", "/fiz pix; boleto da luz"),
    ("fiz tudo", "/fiz tudo"),
    ("anota: comprar café, ligar pro contador", "/lista comprar café; ligar pro contador"),
    ("coloca na lista pagar a Vitale", "/lista pagar a Vitale"),
    ("não fiz o boleto", "/naofiz boleto"),
    ("preciso que você monte um relatório", None),  # pode ser trabalho: vai para o Haiku
    ("fiz o pix?", None),
])
def test_frases_rapidas_sem_haiku(frase, comando):
    from app.modulos.lista import frase_rapida
    assert frase_rapida(frase) == comando


def test_hoje_pelo_botao_mostra_a_lista_sem_req(motor):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["pagar boleto luz"]})
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(m, falso, DONO)
    falso.escrever("📋 Hoje")
    servico.ler_uma_vez(espera_s=0)
    [msg] = falso.para(DONO)
    assert "pagar boleto luz" in msg.texto and "REQ-" not in msg.texto


def test_marcar_feito_por_frase_responde_curto_sem_req(motor):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["pagar boleto luz"]})
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(m, falso, DONO)
    m.roteador.interpretar_livre = lambda t: pytest.fail("não devia chamar o Haiku")
    falso.escrever("paguei o boleto da luz")
    for _ in range(4):
        servico.ler_uma_vez(espera_s=0)
        m.orquestrador.ciclo()
        servico.avisar()
    textos = [t.texto for t in falso.para(DONO)]
    assert textos == ["✅ Feito: pagar boleto luz. Faltam 0 na lista"]


def test_botoes_ajuda_e_rotinas_sem_barra(motor):
    motor.roteador.interpretar_livre = lambda t: pytest.fail("não devia chamar o Haiku")
    assert motor.roteador.decidir("❓ Ajuda").texto == motor.roteador.texto_ajuda()
    assert "rotinas" in motor.roteador.decidir("🔁 Rotinas").texto.lower()


def test_menu_vai_uma_vez_ao_ligar_e_volta_na_ajuda(motor):
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(motor, falso, DONO)
    assert servico.mandar_menu_uma_vez() is True
    assert servico.mandar_menu_uma_vez() is False  # só na primeira vez
    falso.escrever("ajuda")
    servico.ler_uma_vez(espera_s=0)
    assert len(falso.menus) == 2 and falso.menus[0][1][0][0] == "📋 Hoje"


# ---------------------------------------------------------------- lista do dia (fim a fim)
def test_lista_adicionar_concluir_reabrir_adiar(motor):
    m = motor
    r = _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["Pagar o pix da Vitale", "Ligar pro contador"]})
    assert r.status is Status.COMPLETED and r.evidence.verification_method == "leitura_lista_dia"
    assert [i.texto for i in m.lista.abertos()] == ["Pagar o pix da Vitale", "Ligar pro contador"]

    r = _pedir(m, TaskType.LISTA_CONCLUIR, {"buscas": ["pix"]})
    assert r.status is Status.COMPLETED and "Faltam 1" in r.result["message"]
    assert [i.texto for i in m.lista.feitos_no_dia(m.relogio().date())] == ["Pagar o pix da Vitale"]

    r = _pedir(m, TaskType.LISTA_REABRIR, {"busca": "PIX vitale"})  # sem maiúscula/acento importa
    assert r.status is Status.COMPLETED and len(m.lista.abertos()) == 2

    r = _pedir(m, TaskType.LISTA_ADIAR, {"busca": "contador", "para": ""})
    assert r.status is Status.COMPLETED
    [item] = m.lista.buscar("contador")
    assert item.dia == (m.relogio().date() + timedelta(days=1)).isoformat()

    ver = _pedir(m, TaskType.LISTA_VER, {})
    assert "Hoje:\n• Pagar o pix da Vitale" in ver.result["message"] and "Próximos dias" in ver.result["message"]


def test_busca_ambigua_ou_vazia_nao_mexe_em_nada(motor):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["pagar boleto luz", "pagar boleto água"]})
    r = _pedir(m, TaskType.LISTA_CONCLUIR, {"buscas": ["boleto"]})
    assert r.status is Status.FAILED and "Achei 2" in r.error.message
    r = _pedir(m, TaskType.LISTA_CONCLUIR, {"buscas": ["luz", "gás"]})  # uma não acha: nenhuma fecha
    assert r.status is Status.FAILED and "Não achei" in r.error.message
    assert len(m.lista.abertos()) == 2


def test_item_aberto_nao_some_na_virada_do_dia(motor, relogio):
    m = motor
    _pedir(m, TaskType.LISTA_ADICIONAR, {"itens": ["mandar nota"]})
    relogio.andar(days=2)
    ver = _pedir(m, TaskType.LISTA_VER, {})
    assert "Atrasados:\n• mandar nota (de 24/11)" in ver.result["message"]


def test_adicionar_repetido_nao_duplica(motor):
    m = motor
    req = m.estado.criar(TaskType.LISTA_ADICIONAR, {"itens": ["a", "b"]}, origem="cli", quando=m.relogio())
    m.lista.adicionar(["a", "b"], m.relogio().date(), req.request_id, m.relogio())  # 1ª tentativa caiu depois de gravar
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.COMPLETED
    assert len(m.lista.abertos()) == 2


def test_lista_e_p1_sem_aprovacao_e_ver_e_p0(motor):
    from app.core.permissions import REGRAS, Nivel
    assert REGRAS[TaskType.LISTA_VER][0] is Nivel.P0
    assert REGRAS[TaskType.LISTA_CONCLUIR][0] is Nivel.P1
    assert REGRAS[TaskType.ROTINA_ENSAIO][0] is Nivel.P1
    assert REGRAS[TaskType.ROTINA_REAL][0] is Nivel.P2


# ---------------------------------------------------------------- áudio
@pytest.fixture
def tg_voz(motor):
    falso = TelegramFalso(dono=DONO)
    voz = TranscritorFalso("/lista comprar café")
    servico = ligar_telegram(motor, falso, DONO, transcritor=voz)
    return motor, servico, falso, voz


def test_audio_vira_texto_e_segue_como_mensagem(tg_voz):
    m, servico, falso, voz = tg_voz
    falso.mandar_audio(file_id="abc")
    servico.ler_uma_vez(espera_s=0)
    textos = falso.textos()
    assert textos[0] == "🎤 Entendi: «/lista comprar café»"
    assert falso.baixados == ["abc"] and len(voz.chamadas) == 1
    [req] = m.estado.listar()
    assert req.task_type is TaskType.LISTA_ADICIONAR and req.payload == {"itens": ["comprar café"]}
    pasta_voz = m.cfg.pasta_privada / "trabalho" / "voz"
    assert not any(pasta_voz.glob("*.ogg"))  # o áudio não fica guardado


def test_audio_sem_fala_ou_com_erro_nao_cria_pedido(motor):
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(motor, falso, DONO, transcritor=TranscritorFalso(""))
    falso.mandar_audio()
    servico.ler_uma_vez(espera_s=0)
    assert "Não ouvi fala" in falso.textos()[-1] and motor.estado.listar() == []
    servico.recepcao.transcritor = TranscritorFalso(erro="Não consegui transcrever o áudio.")
    falso.mandar_audio()
    servico.ler_uma_vez(espera_s=0)
    assert "Não consegui transcrever" in falso.textos()[-1] and motor.estado.listar() == []


def test_audio_com_voz_desligada_responde_honesto(motor):
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(motor, falso, DONO, transcritor=None)
    falso.mandar_audio()
    servico.ler_uma_vez(espera_s=0)
    assert "voz está desligada" in falso.textos()[-1]


def test_audio_de_estranho_nem_e_baixado(tg_voz):
    m, servico, falso, voz = tg_voz
    falso.mandar_audio(de="999")
    servico.ler_uma_vez(espera_s=0)
    assert voz.chamadas == [] and not getattr(falso, "baixados", [])


# ---------------------------------------------------------------- rotinas
YAML = """rotinas:
  - id: zip_hotmail_hub
    nome: "Zip"
    maquina: pc
    quando: "30 7 * * *"
    ativa: {ativa}
    modo: {modo}
  - id: boletos_hub
    nome: "Boletos"
    maquina: notebook
    quando: "0 9 * * *"
    ativa: true
    modo: ensaio
"""


class RotinasFalsas:
    def __init__(self, status="ok"):
        self.chamadas = []
        self.status = status

    def __call__(self, rotina_id, raiz, ensaio, parametros):
        self.chamadas.append((rotina_id, ensaio))
        return Resultado(self.status, "Subi 1 zip" if self.status == "ok" else "Faltou a pasta", [],
                         {"ensaio": ensaio})


@pytest.fixture
def rot(cfg, relogio):
    falsas = RotinasFalsas()
    m = montar(cfg, relogio=relogio, executar_rotina=falsas)
    cfg.pasta_rotinas.mkdir(parents=True, exist_ok=True)
    return m, falsas


def _yaml(m, ativa="true", modo="ensaio"):
    (m.cfg.pasta_rotinas / "rotinas.yaml").write_text(YAML.format(ativa=ativa, modo=modo), encoding="utf-8")


def test_rodar_rotina_em_ensaio(rot):
    m, falsas = rot
    _yaml(m)
    r = _pedir(m, TaskType.ROTINA_ENSAIO, {"rotina_id": "zip_hotmail_hub"})
    assert r.status is Status.COMPLETED and r.result["message"].startswith("[ENSAIO")
    assert falsas.chamadas == [("zip_hotmail_hub", True)]


def test_rotina_real_espera_o_ok_do_usuario(rot):
    m, falsas = rot
    _yaml(m, modo="real")
    req = m.estado.criar(TaskType.ROTINA_REAL, {"rotina_id": "zip_hotmail_hub"}, origem="cli", quando=m.relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL and falsas.chamadas == []
    atual = m.estado.carregar(req.request_id)
    m.aprovacoes.decidir(atual, True, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(atual))
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.COMPLETED
    assert falsas.chamadas == [("zip_hotmail_hub", False)]


def test_rotina_com_erro_vira_falha_com_o_motivo(cfg, relogio):
    m = montar(cfg, relogio=relogio, executar_rotina=RotinasFalsas(status="erro"))
    r = _pedir(m, TaskType.ROTINA_ENSAIO, {"rotina_id": "zip_hotmail_hub"})
    assert r.status is Status.FAILED and "Faltou a pasta" in r.error.message


def test_agendador_dispara_no_horario_uma_vez_e_so_no_pc(rot, relogio):
    m, falsas = rot
    _yaml(m)
    relogio.agora = relogio.agora.replace(hour=7, minute=0)
    assert _modulo(m, "rotinas").relogio.verificar() == []  # primeira vez: só marca o relógio
    relogio.andar(minutes=31)  # 7h31: passou das 7h30
    [rid] = _modulo(m, "rotinas").relogio.verificar()
    req = m.estado.carregar(rid)
    assert req.task_type is TaskType.ROTINA_ENSAIO and req.from_ == "agendador"
    relogio.andar(minutes=1)
    assert _modulo(m, "rotinas").relogio.verificar() == []  # não repete o mesmo horário
    _rodar(m)
    assert falsas.chamadas == [("zip_hotmail_hub", True)]  # boletos_hub é do notebook: não roda aqui


def test_agendador_ignora_inativa_e_horario_muito_atrasado(rot, relogio):
    m, falsas = rot
    _yaml(m, ativa="false")
    relogio.agora = relogio.agora.replace(hour=7, minute=0)
    _modulo(m, "rotinas").relogio.verificar()
    relogio.andar(minutes=40)
    assert _modulo(m, "rotinas").relogio.verificar() == []
    _yaml(m)
    relogio.andar(hours=10)  # PC "desligado" das 7h30 até 17h40: atrasado demais
    assert _modulo(m, "rotinas").relogio.verificar() == []


def test_agendador_com_yaml_quebrado_nao_dispara_nada(rot, relogio):
    m, _ = rot
    (m.cfg.pasta_rotinas / "rotinas.yaml").write_text("rotinas: [ {id: X", encoding="utf-8")
    assert _modulo(m, "rotinas").relogio.verificar() == []


def test_resultado_da_rotina_agendada_chega_ao_dono(rot, relogio):
    m, _ = rot
    _yaml(m)
    falso = TelegramFalso(dono=DONO)
    servico = ligar_telegram(m, falso, DONO)
    relogio.agora = relogio.agora.replace(hour=7, minute=0)
    _modulo(m, "rotinas").relogio.verificar()
    relogio.andar(minutes=31)
    _modulo(m, "rotinas").relogio.verificar()
    _rodar(m)
    servico.avisar()
    assert any("[ENSAIO" in t and "zip_hotmail_hub" in t for t in falso.textos())


def test_lista_de_rotinas_no_telegram(rot):
    m, _ = rot
    _yaml(m)
    texto = m.roteador.decidir("/rotinas").texto
    assert "zip_hotmail_hub — Zip: ligada, ensaio, próxima" in texto and "notebook: não roda aqui" in texto


def test_rotinas_yaml_copiado_da_v2_carrega_e_esta_tudo_desligado():
    from pathlib import Path
    from app.rotinas.base import carregar_rotinas
    modelo = Path(__file__).resolve().parents[1] / "rotinas.exemplo.yaml"
    rotinas = carregar_rotinas(modelo)
    assert len(rotinas) == 5 and not any(r.ativa for r in rotinas) and all(r.modo == "ensaio" for r in rotinas)


@pytest.mark.parametrize("ligadas,criados", [(True, 1), (False, 0)])
def test_rotina_no_horario_pela_volta_do_motor_respeita_ligadas(rot, relogio, ligadas, criados):
    from app.modulos import rodadas
    m, _ = rot
    _yaml(m)
    _modulo(m, "rotinas").ligadas = ligadas  # rotinas_agendadas da configuração
    relogio.agora = relogio.agora.replace(hour=7, minute=0)
    rodadas(m.modulos)
    relogio.andar(minutes=31)
    rodadas(m.modulos)
    assert len([r for r in m.estado.listar() if r.task_type is TaskType.ROTINA_ENSAIO]) == criados
