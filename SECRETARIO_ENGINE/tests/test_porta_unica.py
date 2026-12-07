"""Porta única (PLANTA, etapa 2, 27/11/2026): Secretário ou Code; na dúvida, botão; aprende com 3 escolhas iguais.
Tudo com Claude e Telegram de mentira. Também cobre o ajuste da etiqueta "sugerido pela IA"."""
import json

import pytest

from app.agents.claude_cli import Resposta
from app.agents.conversa import ServicoConversa
from app.core import porta as pt
from app.core.contracts import TaskType
from app.core.permissions import motivo_do_freio
from app.core.porta import PalpiteHaiku, Porta, chave_de, direto
from app.motor import ligar_telegram, montar
from app.painel.chat import ChatPainel, arquivo_conversa, pasta_entrada
from tests.fakes.telegram_falso import TelegramFalso
from tests.test_maestro_unico import CLIConversa

DONO = "111"


class Palpites:
    """Palpite de mentira: devolve o que o teste mandar e guarda o que recebeu."""

    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.vistos = resposta, erro, []

    def __call__(self, texto):
        self.vistos.append(texto)
        if self.erro:
            raise self.erro
        return self.resposta


def _porta(tmp_path, relogio, palpite=None, perguntar=True):
    """Jeito antigo (com botão), ainda disponível com `porta_perguntar`. O novo (05/12/2026) está no fim."""
    return Porta(tmp_path / "estado", tmp_path / "privada", relogio, palpite=palpite, perguntar=perguntar)


# ---------------------------------------------------------------- a peça sozinha
def test_jeito_de_pedir_e_prefixo_direto():
    assert chave_de("Monta um dash de vendas da Vitale") == "monta dash"
    assert chave_de("abre o Valorant pra mim") == "abre valorant"
    assert chave_de("oi") == ""  # curto demais para aprender
    assert direto("code: monta o dash") == ("code", "monta o dash")
    assert direto("Secretário - abre o valorant") == ("secretario", "abre o valorant")
    assert direto("o codigo da porta é 12") == (None, "o codigo da porta é 12")
    assert direto("code:") == (None, "code:")
    assert direto("Maestro, monta o plano da loja") == ("code", "monta o plano da loja")  # o usuário chama assim
    assert direto("maestro: analisa a margem") == ("code", "analisa a margem")
    assert direto("sec: abre o valorant") == ("secretario", "abre o valorant")


def test_tres_escolhas_iguais_aprende_e_correcao_volta_a_perguntar(tmp_path, relogio):
    p = _porta(tmp_path, relogio)
    for _ in range(2):
        rumo = p.decidir("monta um dash de vendas")
        assert rumo.destino is None and rumo.por == "perguntar"
        esc = p.escolher(p.guardar(rumo, "telegram"), pt.CODE)
        assert esc.aprendeu is None and not esc.correcao
    rumo = p.decidir("monta o dash do estoque")  # mesmo jeito de pedir, outro pedido
    esc = p.escolher(p.guardar(rumo, "telegram"), pt.CODE)
    assert esc.aprendeu and "monta dash" in esc.aprendeu and "/triagem esquecer" in esc.aprendeu
    rumo = p.decidir("monta um dash de margem")
    assert (rumo.destino, rumo.por) == (pt.CODE, "aprendido")
    # você corrige: pesa 2, e o aprendido cai até as escolhas firmarem de novo
    esc = p.escolher(p.guardar(rumo, "telegram"), pt.SECRETARIO)
    assert esc.correcao and esc.aprendeu is None
    assert p.decidir("monta um dash qualquer").destino is None
    esc = p.escolher(p.guardar(p.decidir("monta dash"), "telegram"), pt.SECRETARIO)
    assert esc.aprendeu and "Secretário" in esc.aprendeu
    assert p.aprendidos() == {"monta dash": pt.SECRETARIO}
    # o aprendido fica no estado (escrito pelo Python), o texto das mensagens fica fora do Drive
    assert (tmp_path / "estado" / "triagem.json").exists()
    assert "dash de margem" not in (tmp_path / "estado" / "triagem.json").read_text(encoding="utf-8")
    assert p.esquecer("monta dash") and p.aprendidos() == {}


def test_prefixo_conta_como_escolha_sua(tmp_path, relogio):
    p = _porta(tmp_path, relogio, Palpites(("secretario", 99)))
    for i in range(3):
        rumo = p.decidir(f"code: analisa margem {i}")
        assert (rumo.destino, rumo.por, rumo.texto) == (pt.CODE, "voce", f"analisa margem {i}")
    assert rumo.aprendeu and p.aprendidos() == {"analisa margem": pt.CODE}


def test_palpite_so_vale_com_certeza_alta_e_erro_vira_botao(tmp_path, relogio):
    alto = _porta(tmp_path / "a", relogio, Palpites(("code", 90))).decidir("faz uma análise da Vitale")
    assert (alto.destino, alto.por, alto.certeza) == (pt.CODE, "palpite", 90)
    baixo = _porta(tmp_path / "b", relogio, Palpites(("code", 60))).decidir("faz uma análise da Vitale")
    assert baixo.destino is None
    lixo = _porta(tmp_path / "c", relogio, Palpites(("excluir_tudo", 100))).decidir("faz uma análise")
    assert lixo.destino is None
    erro = _porta(tmp_path / "d", relogio, Palpites(erro=RuntimeError("cota"))).decidir("faz uma análise")
    assert erro.destino is None and erro.por == "perguntar"


def test_aprendido_dispensa_o_palpite(tmp_path, relogio):
    palpite = Palpites(("code", 99))
    p = _porta(tmp_path, relogio, palpite)
    for _ in range(3):
        p.anotar("abre valorant", pt.SECRETARIO)
    assert p.decidir("abre o valorant").por == "aprendido" and palpite.vistos == []


def test_botao_vencido_desconhecido_e_clique_repetido(tmp_path, relogio):
    p = _porta(tmp_path, relogio)
    pid = p.guardar(p.decidir("organiza a vitale"), "telegram")
    assert p.escolher("zzzz", pt.CODE) is None and p.escolher(pid, "apagar") is None
    assert p.escolher(pid, pt.CODE).ja_era is False
    assert p.escolher(pid, pt.CODE).ja_era is True  # clique repetido não conta duas vezes
    assert p._tabela()["organiza vitale"]["escolhas"] == [pt.CODE]
    pid2 = p.guardar(p.decidir("organiza a brisa"), "telegram")
    relogio.andar(hours=25)
    assert p.escolher(pid2, pt.CODE) is None


def test_palpite_haiku_sem_ferramentas_e_sem_sessao(tmp_path):
    class CLI:
        def __init__(self, texto):
            self.texto, self.chamada = texto, None

        def executar(self, prompt, modelo, pasta, **kw):
            self.chamada = {"prompt": prompt, "modelo": modelo, **kw}
            return Resposta(texto=self.texto, session_id=None, num_turns=1, duration_ms=1, custo_usd=None, modelo=modelo)

    cli = CLI(json.dumps({"destino": "code", "certeza": 140}))
    assert PalpiteHaiku(cli, tmp_path)("monta um dash") == ("code", 100)
    assert cli.chamada["modelo"] == "haiku" and cli.chamada["ferramentas"] == []
    assert cli.chamada["salvar_sessao"] is False and cli.chamada["json_schema"]["required"] == ["destino", "certeza"]
    assert PalpiteHaiku(CLI("não sei"), tmp_path)("x") is None
    assert PalpiteHaiku(CLI(json.dumps({"destino": "apagar", "certeza": 99})), tmp_path)("x") is None


# ---------------------------------------------------------------- Telegram e painel
@pytest.fixture
def porta_unica(cfg, relogio):
    cfg.dados["conversa_ligada"] = True
    cli = CLIConversa()
    m = montar(cfg, relogio=relogio, cli=cli)
    assert m.porta is not None and "triagem" in m.roteador.comandos  # ligada por padrão com a conversa
    palpite = Palpites()
    porta = Porta(cfg.pasta_estado, cfg.pasta_privada, relogio, palpite=palpite, perguntar=True)
    servico = ServicoConversa(m.conversa, m.parar)  # sem start(): o teste roda cada mensagem com .uma()
    falso = TelegramFalso(dono=DONO)
    tg = ligar_telegram(m, falso, DONO)
    tg.recepcao.conversa = servico
    tg.recepcao.porta = porta
    chat = ChatPainel(cfg, m.estado, m.roteador, m.relogio, servico=servico, porta=porta)
    return m, cli, servico, falso, tg, chat, porta, palpite


def _proxima(servico):
    servico.uma(*servico.fila.get_nowait())


def test_telegram_pergunta_e_o_botao_code_vira_pedido_do_maestro(porta_unica):
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    falso.escrever("monta um dash de vendas da vitale")
    tg.ler_uma_vez(espera_s=0)
    [pergunta] = falso.com_botoes()
    assert "Para quem vai" in pergunta.texto and [r for r, _ in pergunta.botoes] == ["🗂 Secretário", "🧠 Code"]
    assert m.estado.listar() == [] and servico.pendentes() == 0  # nada roda antes da sua escolha
    dado_code = pergunta.botoes[1][1]
    falso.clicar(pergunta.id, "Code")
    tg.ler_uma_vez(espera_s=0)
    [req] = m.estado.listar()
    assert req.task_type is TaskType.MAESTRO_PLANEJAR and req.payload == {"pedido": "monta um dash de vendas da vitale"}
    assert req.from_ == "telegram"
    assert falso.msgs[pergunta.id].botoes == [] and "você escolheu" in falso.msgs[pergunta.id].texto
    falso.clicar_dado(pergunta.id, dado_code)
    tg.ler_uma_vez(espera_s=0)
    assert len(m.estado.listar()) == 1  # clique repetido não cria outro pedido
    assert falso.respostas_clique[-1][1] == "Já foi para o Code."


def test_telegram_aprende_com_tres_escolhas_e_corrige(porta_unica):
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    for i in range(3):
        falso.escrever(f"abre o valorant {i}")
        tg.ler_uma_vez(espera_s=0)
        pergunta = [x for x in falso.com_botoes() if "Para quem vai" in x.texto][-1]
        falso.clicar(pergunta.id, "Secretário")
        tg.ler_uma_vez(espera_s=0)
        _proxima(servico)  # foi para a conversa (o Secretário)
    assert any("📚 Aprendi" in t for t in falso.textos())
    antes, palpites_antes = len(falso.msgs), len(palpite.vistos)
    falso.escrever("abre o valorant agora")
    tg.ler_uma_vez(espera_s=0)
    aviso = [x for x in falso.msgs.values() if x.id > antes and x.botoes][-1]
    assert "Secretário" in aviso.texto and "aprendi" in aviso.texto and "Era para o Code" in aviso.botoes[0][0]
    assert servico.pendentes() == 1 and len(palpite.vistos) == palpites_antes  # foi sozinho, sem botão e sem palpite
    _proxima(servico)
    falso.clicar(aviso.id, "Era para o Code")
    tg.ler_uma_vez(espera_s=0)
    [req] = m.estado.listar()
    assert req.task_type is TaskType.MAESTRO_PLANEJAR and "Corrigido" in falso.msgs[aviso.id].texto
    assert porta.aprendidos() == {}  # a correção derrubou o aprendido: da próxima, pergunta


def test_triagem_mostra_e_esquece(porta_unica):
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    for _ in range(3):
        m.porta.anotar("abre valorant", pt.SECRETARIO)
    falso.escrever("/triagem")
    tg.ler_uma_vez(espera_s=0)
    assert "abre valorant" in falso.textos()[-1]
    falso.escrever("/triagem esquecer abre valorant")
    tg.ler_uma_vez(espera_s=0)
    assert "esqueci" in falso.textos()[-1] and m.porta.aprendidos() == {}


def test_painel_mostra_botoes_e_o_clique_segue(porta_unica):
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    (pasta_entrada(m.cfg) / "abcd12345-10.json").write_text(json.dumps({"texto": "faz a planilha de custos"}),
                                                             encoding="utf-8")
    chat.volta()
    conv = json.loads(arquivo_conversa(m.cfg).read_text(encoding="utf-8"))
    pergunta = conv["mensagens"][-1]
    assert "Para quem vai" in pergunta["texto"] and [o["rotulo"] for o in pergunta["opcoes"]] == ["🗂 Secretário", "🧠 Code"]
    code = pergunta["opcoes"][1]["texto"]
    assert code.startswith("/rumo ") and code.endswith(" c")
    (pasta_entrada(m.cfg) / "abcd12345-11.json").write_text(json.dumps({"texto": code}), encoding="utf-8")
    chat.volta()
    [req] = m.estado.listar()
    assert req.task_type is TaskType.MAESTRO_PLANEJAR and req.from_ == "painel"
    conv = json.loads(arquivo_conversa(m.cfg).read_text(encoding="utf-8"))
    assert not any(x.get("opcoes") for x in conv["mensagens"])  # os botões somem depois do clique
    assert any(x["de"] == "voce" and x["texto"] == "🧠 Code" for x in conv["mensagens"])
    assert not any("/rumo" in x["texto"] for x in conv["mensagens"])


def test_painel_palpite_alto_vai_sozinho_com_botao_de_corrigir(porta_unica):
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    palpite.resposta = ("secretario", 95)
    cli.respostas = [{"resposta": "Tudo certo.", "comandos": []}]
    (pasta_entrada(m.cfg) / "abcd12345-12.json").write_text(json.dumps({"texto": "o que tenho amanhã cedo?"}),
                                                             encoding="utf-8")
    chat.volta()
    conv = json.loads(arquivo_conversa(m.cfg).read_text(encoding="utf-8"))
    aviso = conv["mensagens"][-1]
    assert "palpite, certeza 95%" in aviso["texto"] and aviso["opcoes"][0]["texto"].endswith(" c")
    assert servico.pendentes() == 1


# ---------------------------------------------------------------- Code responde direto (28/11/2026)
@pytest.fixture
def com_code(porta_unica):
    """O Code é uma conversa própria com o Opus (memória e fila separadas da do Secretário)."""
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    assert m.code is not None and m.code.modelo == "opus" and m.code.pasta != m.conversa.pasta
    code = ServicoConversa(m.code, m.parar)
    tg.recepcao.code = code
    chat = ChatPainel(m.cfg, m.estado, m.roteador, m.relogio, servico=servico, porta=porta, code=code)
    return m, cli, servico, code, falso, tg, chat


def test_telegram_pergunta_para_o_code_e_respondida_direto_sem_plano(com_code):
    m, cli, servico, code, falso, tg, chat = com_code
    falso.escrever("code: explique para minha esposa o que é este sistema")
    tg.ler_uma_vez(espera_s=0)
    assert code.pendentes() == 1 and servico.pendentes() == 0 and m.estado.listar() == []
    cli.respostas = [{"resposta": "É um assistente que organiza o dia dele.", "comandos": []}]
    _proxima(code)
    assert cli.chamadas[-1]["modelo"] == "opus" and set(cli.chamadas[-1]["ferramentas"]) == {"Read", "Glob", "Grep"}
    assert "explique para minha esposa" in cli.chamadas[-1]["prompt"]
    assert falso.textos()[-1] == "É um assistente que organiza o dia dele."
    assert m.estado.listar() == []  # nada de plano nem de aprovação para uma pergunta


def test_trabalho_com_arquivo_o_code_pede_o_plano_e_o_ok_continua(com_code):
    m, cli, servico, code, falso, tg, chat = com_code
    falso.escrever("code: monta a planilha de custos da vitale")
    tg.ler_uma_vez(espera_s=0)
    cli.respostas = [{"resposta": "Vou montar um plano; a execução pede o seu OK.",
                      "comandos": ["/maestro monta a planilha de custos da vitale"]}]
    _proxima(code)
    [req] = m.estado.listar()
    assert req.task_type is TaskType.MAESTRO_PLANEJAR and req.from_ == "telegram_ia"


def test_painel_code_responde_direto_e_aparece_no_chat(com_code):
    m, cli, servico, code, falso, tg, chat = com_code
    (pasta_entrada(m.cfg) / "abcd12345-20.json").write_text(json.dumps({"texto": "code: o que é a PLANTA?"}),
                                                             encoding="utf-8")
    chat.volta()
    assert code.pendentes() == 1 and m.estado.listar() == []
    assert json.loads(arquivo_conversa(m.cfg).read_text(encoding="utf-8"))["pensando"] is True
    cli.respostas = [{"resposta": "A PLANTA é o desenho do sistema.", "comandos": []}]
    _proxima(code)
    conv = json.loads(arquivo_conversa(m.cfg).read_text(encoding="utf-8"))
    assert conv["mensagens"][-1]["texto"] == "A PLANTA é o desenho do sistema."
    assert conv["mensagens"][-1]["responde_a"] == "abcd12345-20"


def test_novaconversa_esquece_as_duas(com_code):
    m, cli, servico, code, falso, tg, chat = com_code
    for c in (m.conversa, m.code):
        c.pasta.mkdir(parents=True, exist_ok=True)
        c.arquivo.write_text(json.dumps({"session_id": "x", "iniciada": True}), encoding="utf-8")
    falso.escrever("/novaconversa")
    tg.ler_uma_vez(espera_s=0)
    assert not m.conversa.arquivo.exists() and not m.code.arquivo.exists()


# ---------------------------------------------------------------- ajuste: etiqueta "sugerido pela IA"
def test_comando_da_ia_no_telegram_tem_etiqueta_e_o_pc_pede_ok(porta_unica):
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    tg.recepcao.porta = None  # direto para a conversa, como antes da porta
    cli.respostas = [{"resposta": "Pedi ao motor.", "comandos": ["/teste um", "/pc organiza meus downloads"]}]
    falso.escrever("testa e organiza", message_id=777)
    tg.ler_uma_vez(espera_s=0)
    _proxima(servico)
    reqs = sorted(m.estado.listar(), key=lambda r: r.request_id)
    assert [r.task_type for r in reqs] == [TaskType.TEST_ECHO, TaskType.PC_EXECUTAR]
    assert {r.from_ for r in reqs} == {"telegram_ia"}
    assert any("Recebido (sugerido pela IA)" in t for t in falso.textos())
    assert motivo_do_freio(reqs[0]) is None  # o resto continua liberado
    # Auditoria Etapa 1 (C1, aprovado em 29/11/2026): o /pc sugerido pela IA sempre pede o seu OK
    assert "sugerido pela IA" in (motivo_do_freio(reqs[1]) or "")


def test_varios_comandos_da_ia_no_painel_viram_varios_pedidos(porta_unica):
    m, cli, servico, falso, tg, chat, porta, palpite = porta_unica
    chat.porta = None
    cli.respostas = [{"resposta": "Feito o pedido.", "comandos": ["/teste um", "/teste dois"]}]
    (pasta_entrada(m.cfg) / "abcd12345-13.json").write_text(json.dumps({"texto": "faz dois testes"}), encoding="utf-8")
    chat.volta()
    _proxima(servico)
    reqs = m.estado.listar()
    assert sorted(r.payload["texto"] for r in reqs) == ["dois", "um"]  # antes, o segundo caía no primeiro
    assert {r.from_ for r in reqs} == {"painel_ia"}


# ---------------------------------------------------------------- sem pergunta (05/12/2026, decisão do usuário)
def test_sem_pergunta_vai_ao_secretario_sem_palpite(tmp_path, relogio):
    palpite = Palpites(("code", 99))
    p = _porta(tmp_path, relogio, palpite, perguntar=False)
    rumo = p.decidir("monta um dash de vendas da vitale")
    assert (rumo.destino, rumo.por) == (pt.SECRETARIO, "padrao") and palpite.vistos == []
    assert p.decidir("maestro: monta o dash").destino == pt.CODE  # pedir direto ao chefe continua valendo
    for _ in range(3):
        p.anotar("abre valorant", pt.CODE)
    assert p.decidir("abre o valorant").por == "aprendido"  # o que você já ensinou continua valendo


def test_motor_novo_nao_pergunta_e_o_secretario_passa_ao_chefe(cfg, relogio):
    from app.agents.superior import Diario
    cfg.dados["conversa_ligada"] = True
    cli = CLIConversa([
        {"resposta": "Isso é trabalho para o chefe; passei para ele.", "comandos": [], "situacao": "chefe",
         "problema": "quer um plano de abertura da loja nova, com custos"},
        {"resposta": "Plano pronto: ...", "comandos": []}])
    m = montar(cfg, relogio=relogio, cli=cli)
    assert m.porta is not None and m.porta.perguntar is False and m.porta.palpite is None
    assert m.conversa.chefe and "chefe" in m.conversa.sistema
    secretario, code = ServicoConversa(m.conversa, m.parar), ServicoConversa(m.code, m.parar)
    from app.agents.conversa import Escalada
    diario = Diario(cfg.pasta_estado, relogio)
    secretario.ao_escalar = Escalada(code, relogio, limite_dia=1, diario=diario)
    falso = TelegramFalso(dono=DONO)
    tg = ligar_telegram(m, falso, DONO)
    tg.recepcao.conversa, tg.recepcao.code = secretario, code
    falso.escrever("monta um plano para abrir a loja nova")
    tg.ler_uma_vez(espera_s=0)
    assert falso.com_botoes() == []  # nada de "Para quem vai?"
    _proxima(secretario)
    assert cli.chamadas[0]["modelo"] == "sonnet" and code.pendentes() == 1
    _proxima(code)
    pacote = cli.chamadas[1]
    assert pacote["modelo"] == "opus" and "plano de abertura da loja nova" in pacote["prompt"]
    assert "monta um plano para abrir a loja nova" in pacote["prompt"]
    assert falso.textos()[-2:] == ["Isso é trabalho para o chefe; passei para ele.", "Plano pronto: ..."]
    assert [d["etapa"] for d in diario.ler()] == ["chefe"]
    # passou do limite do dia: fica com o Secretário e diz como chamar o chefe direto
    cli.respostas = [{"resposta": "Passei para o chefe.", "comandos": [], "situacao": "chefe", "problema": "x"}]
    falso.escrever("outro projeto grande")
    tg.ler_uma_vez(espera_s=0)
    _proxima(secretario)
    assert code.pendentes() == 0 and "Maestro:" in falso.textos()[-1]
    assert diario.ler()[-1]["resultado"] == "limite do dia"


def test_sem_code_o_secretario_nao_oferece_chefe(tmp_path):
    from app.agents.conversa import Conversa
    cli = CLIConversa([{"resposta": "ok", "comandos": [], "situacao": "chefe"}])
    c = Conversa(cli, tmp_path / "v", tmp_path / "c", "/ajuda", lambda: __import__("datetime").datetime(2026, 12, 5))
    assert not c.chefe and "chefe" not in c.sistema.split("Comandos que o motor aceita")[0].lower()
    assert c.responder("oi", "Telegram").situacao == "ok"  # sem Code para receber, nunca promete passar
