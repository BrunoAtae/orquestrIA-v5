"""Jarvis, parte 2 (26/11/2026): pesquisa na internet, memória que aprende e vigia (avisos sem perguntar).
Nunca toca a rede: Claude, Gmail, Agenda e Telegram são falsos."""
from datetime import datetime
from pathlib import Path

import pytest

from app.agents.claude_cli import ClaudeCLI, ClaudeErro, Resposta
from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido
from app.memory.aprendido import Aprendido
from app.motor import montar
from app.workers.vigia import Vigia
from tests.conftest import BR
from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas


class ClaudeFalso:
    def __init__(self, texto="O leite está R$ 2,50/l.\nFontes: https://cepea.esalq.usp.br"):
        self.texto, self.chamadas = texto, []

    def executar(self, prompt, modelo, pasta, **kw):
        self.chamadas.append({"prompt": prompt, "modelo": modelo, "pasta": Path(pasta), **kw})
        return Resposta(texto=self.texto, session_id=None, num_turns=3, duration_ms=10, custo_usd=0.0,
                        modelo=modelo, bruto={})


@pytest.fixture
def srv():
    return ServidorFalso()


def _motor(cfg, relogio, srv, cli=None):
    integ, _ = integracoes_falsas(srv)
    return montar(cfg, relogio=relogio, cli=cli or ClaudeFalso(), integracoes=integ)


def _rodar(m, n=6):
    for _ in range(n):
        m.orquestrador.ciclo()


# ---------------------------------------------------------------- internet só para a pesquisa
def test_rede_so_com_web_e_sem_ferramenta_de_arquivo():
    cli = ClaudeCLI(exe="claude.exe")
    cmd = cli.montar_comando("sonnet", ["WebSearch", "WebFetch"], web=True)
    assert cmd[cmd.index("--tools") + 1] == "WebSearch,WebFetch"
    assert cmd[cmd.index("--allowedTools") + 1] == "WebFetch,WebSearch"
    for proibida in (["WebSearch", "Read"], ["Bash"], ["Write"]):
        with pytest.raises(ClaudeErro):
            cli.montar_comando("sonnet", proibida, web=True)
    with pytest.raises(ClaudeErro):  # sem web=True, rede continua proibida
        cli.montar_comando("sonnet", ["WebSearch"])


def test_pesquisa_e_p0_usa_so_a_internet_e_responde_com_fonte(cfg, relogio, srv):
    falso = ClaudeFalso()
    m = _motor(cfg, relogio, srv, falso)
    req = m.estado.criar("pesquisar", {"pergunta": "preço do leite em SP"}, origem="telegram", quando=relogio())
    _rodar(m, 2)
    f = m.estado.carregar(req.request_id)
    assert [h.para.value for h in f.history] == ["classified", "running", "completed"]
    assert f.result["message"].startswith("🔎 O leite") and f.evidence.verification_method == "resposta_com_fontes"
    c = falso.chamadas[0]
    assert c["ferramentas"] == ("WebSearch", "WebFetch") and c["web"] is True and c["modelo"] == "sonnet"
    assert "preço do leite em SP" in c["prompt"]


def test_pesquisa_sem_resposta_falha(cfg, relogio, srv):
    m = _motor(cfg, relogio, srv, ClaudeFalso(texto=""))
    req = m.estado.criar("pesquisar", {"pergunta": "algo"}, origem="telegram", quando=relogio())
    _rodar(m, 2)
    assert m.estado.carregar(req.request_id).status is Status.FAILED


# ---------------------------------------------------------------- memória
def test_guardar_fato_grava_no_vault_uma_vez_e_le_de_volta(cfg, relogio, srv):
    m = _motor(cfg, relogio, srv)
    req = m.estado.criar("memoria_anotar", {"fato": "o contador é o João, tel 11 9999-0000"}, origem="telegram",
                         quando=relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.COMPLETED and f.result["message"] == "🧠 Guardei: o contador é o João, tel 11 9999-0000"
    arq = cfg.vault / "01_MEMORIA" / "APRENDIDO.md"
    texto = arq.read_text(encoding="utf-8")
    assert texto.startswith("---\nid: memoria-aprendido") and f"`{req.request_id}`" in texto
    Aprendido(cfg.vault).anotar("o contador é o João", req.request_id, relogio())  # repetir não duplica
    assert arq.read_text(encoding="utf-8").count(req.request_id) == 1
    ler = m.estado.criar("memoria_ler", {"busca": "contador"}, origem="telegram", quando=relogio())
    _rodar(m, 2)
    assert "João" in m.estado.carregar(ler.request_id).result["message"]


@pytest.mark.parametrize("fato", ["a senha do banco é 1234", "meu PIN é 9988", "token do bling abc123"])
def test_segredo_nao_entra_na_memoria(cfg, relogio, srv, fato):
    m = _motor(cfg, relogio, srv)
    req = m.estado.criar("memoria_anotar", {"fato": fato}, origem="telegram", quando=relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.FAILED and "Segredo não entra" in f.error.message
    assert not (cfg.vault / "01_MEMORIA" / "APRENDIDO.md").exists()


def test_memoria_vai_para_o_modelo_so_os_fatos(tmp_path, relogio):
    ap = Aprendido(tmp_path)
    assert ap.para_o_modelo() == ""
    ap.anotar("a Renata cuida do Instagram", "REQ-20261124-0001", relogio())
    ap.anotar("o depósito abre às 6h", "REQ-20261124-0002", relogio())
    assert ap.para_o_modelo() == "- a Renata cuida do Instagram\n- o depósito abre às 6h"
    assert [f["fato"] for f in ap.buscar("deposito")] == ["o depósito abre às 6h"]  # sem acento também acha


def test_memoria_vazia(cfg, relogio, srv):
    m = _motor(cfg, relogio, srv)
    req = m.estado.criar("memoria_ler", {}, origem="telegram", quando=relogio())
    _rodar(m, 2)
    assert "Ainda não guardei nada" in m.estado.carregar(req.request_id).result["message"]


# ---------------------------------------------------------------- frases e tradutor
def test_frases_rapidas(cfg, relogio, srv):
    r = _motor(cfg, relogio, srv).roteador
    assert r.decidir("Pesquisa o preço do leite hoje?") == \
        NovoPedido(TaskType.PESQUISAR, {"pergunta": "o preço do leite hoje?"})
    assert r.decidir("pesquise sobre: reforma tributária") == \
        NovoPedido(TaskType.PESQUISAR, {"pergunta": "reforma tributária"})
    assert r.decidir("Guarda que o contador é o João") == \
        NovoPedido(TaskType.MEMORIA_ANOTAR, {"fato": "o contador é o João"})
    assert r.decidir("anota na memória: a Renata cuida do Instagram") == \
        NovoPedido(TaskType.MEMORIA_ANOTAR, {"fato": "a Renata cuida do Instagram"})
    assert r.decidir("anota pagar boleto").task_type is TaskType.LISTA_ADICIONAR  # lista continua igual
    assert r.decidir("/memoria contador") == NovoPedido(TaskType.MEMORIA_LER, {"busca": "contador"})
    assert r.decidir("memória") == NovoPedido(TaskType.MEMORIA_LER, {"busca": ""})


def test_haiku_traduz_pesquisa_e_memoria():
    from app.agents.haiku import TradutorHaiku as T
    assert T.decidir({"acao": "pesquisar"}, "quanto tá o dólar") == \
        NovoPedido(TaskType.PESQUISAR, {"pergunta": "quanto tá o dólar"})
    assert T.decidir({"acao": "memorizar", "fato": "meu contador é o João"}, "x") == \
        NovoPedido(TaskType.MEMORIA_ANOTAR, {"fato": "meu contador é o João"})
    assert T.decidir({"acao": "lembrar_fato", "fato": "contador"}, "x") == \
        NovoPedido(TaskType.MEMORIA_LER, {"busca": "contador"})


# ---------------------------------------------------------------- vigia
class GmailFalso:
    def __init__(self):
        self.emails, self.erro, self.buscas = [], None, 0

    def caixa(self, consulta, limite=20):
        self.buscas += 1
        if self.erro:
            raise self.erro
        return list(self.emails)


class AgendaFalsa:
    def __init__(self):
        self.eventos_ = []

    def eventos(self, ini, fim, limite=50):
        return list(self.eventos_)


def _vigia(tmp_path, relogio, gmail=None, agenda=None):
    return Vigia(tmp_path, relogio, gmail=gmail, agenda=agenda, fuso=BR, a_cada_min=10, antes_min=30)


def test_vigia_avisa_email_importante_novo_uma_vez(tmp_path, relogio):
    relogio.agora = datetime(2026, 11, 25, 9, 0, tzinfo=BR)
    g = GmailFalso()
    g.emails = [{"id": "a", "de": "Velho <v@x.com>", "assunto": "já estava lá"}]
    v, avisos = _vigia(tmp_path, relogio, gmail=g), []
    assert v.verificar(avisos.append) == 0  # primeira olhada: só marca o que já estava
    g.emails.append({"id": "b", "de": "Banco Azul <b@x.com>", "assunto": "Cobrança"})
    relogio.andar(minutes=5)
    assert v.verificar(avisos.append) == 0 and g.buscas == 1  # antes dos 10 min não olha de novo
    relogio.andar(minutes=6)
    assert v.verificar(avisos.append) == 1
    assert avisos == ["📬 Chegou e-mail importante: Banco Azul — Cobrança"]
    relogio.andar(minutes=11)
    assert v.verificar(avisos.append) == 0  # nunca avisa o mesmo duas vezes


def test_vigia_nao_toca_de_madrugada(tmp_path, relogio):
    relogio.agora = datetime(2026, 11, 25, 3, 0, tzinfo=BR)
    g = GmailFalso()
    _vigia(tmp_path, relogio, gmail=g).verificar(lambda t: None)
    assert g.buscas == 0


def test_vigia_avisa_compromisso_30_min_antes(tmp_path, relogio):
    relogio.agora = datetime(2026, 11, 25, 14, 0, tzinfo=BR)
    a = AgendaFalsa()
    a.eventos_ = [{"id": "e1", "summary": "Reunião com a fábrica", "start": {"dateTime": "2026-11-25T14:20:00-03:00"}},
                  {"id": "e2", "summary": "Longe", "start": {"dateTime": "2026-11-25T17:00:00-03:00"}},
                  {"id": "e3", "summary": "Dia todo", "start": {"date": "2026-11-25"}}]
    v, avisos = _vigia(tmp_path, relogio, agenda=a), []
    v.verificar(avisos.append)
    assert avisos == ["⏰ Daqui a 20 min (14:20): Reunião com a fábrica"]
    relogio.andar(minutes=11)
    v.verificar(avisos.append)
    assert len(avisos) == 1


def test_vigia_com_erro_segue_vivo(tmp_path, relogio):
    relogio.agora = datetime(2026, 11, 25, 9, 0, tzinfo=BR)
    g = GmailFalso()
    g.erro = RuntimeError("HTTP 403 API desligada")
    v = _vigia(tmp_path, relogio, gmail=g, agenda=AgendaFalsa())
    assert v.verificar(lambda t: None) == 0
    assert (tmp_path / "vigia.json").exists()


def test_vigia_ligado_por_padrao(tmp_path):
    from app.config import carregar_config
    c = carregar_config(arquivo=tmp_path / "x.toml")
    assert c.vigia_ligado is True and c.vigia_antes_min == 30 and c.pesquisa_modelo == "sonnet"


# ---------------------------------------------------------------- parte 3: mãos no PC
def test_modo_pc_libera_o_pc_com_bloqueios_e_sem_internet():
    cli = ClaudeCLI(exe="claude.exe")
    cmd = cli.montar_comando("sonnet", ["Bash", "Read", "Write"], pc=True)
    assert cmd[cmd.index("--allowedTools") + 1] == "Bash,Read,Write"
    bloqueios = cmd[cmd.index("--disallowedTools") + 1]
    for b in ("Bash(rm:*)", "Bash(del:*)", "Bash(Remove-Item:*)", "Bash(shutdown:*)", "Bash(curl:*)",
              "Read(~/.orquestria/**)", "Read(**/.env)", "Edit(**/07_SISTEMA_DADOS/**)"):
        assert b in bloqueios
    for proibida in (["WebFetch"], ["WebSearch", "Bash"]):
        with pytest.raises(ClaudeErro):
            cli.montar_comando("sonnet", proibida, pc=True)
    with pytest.raises(ClaudeErro):
        cli.montar_comando("sonnet", ["Bash"], web=True, pc=True)
    with pytest.raises(ClaudeErro):  # sem pc=True, Bash continua proibido
        cli.montar_comando("sonnet", ["Bash"])


def _motor_pc(cfg, relogio, srv, texto):
    cfg.dados.update({"p2_autoaprovado": True, "freio_p2": True})
    falso = ClaudeFalso(texto=texto)
    return _motor(cfg, relogio, srv, falso), falso


def test_pc_roda_sozinho_quando_voce_pede_e_confere_os_arquivos(cfg, relogio, srv, tmp_path):
    arq = tmp_path / "vendas_outubro.xlsx"
    arq.write_text("x", encoding="utf-8")
    import json as _j
    m, falso = _motor_pc(cfg, relogio, srv, _j.dumps({"resumo": "Juntei as 3 planilhas.", "arquivos": [str(arq)],
                                                      "pendencias": ""}))
    req = m.estado.criar("pc_executar", {"instrucao": "junte as planilhas"}, origem="telegram", quando=relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.COMPLETED and f.evidence.verification_method == "arquivos_conferidos"
    assert f.result["message"].startswith("🖥️ Juntei as 3 planilhas.") and str(arq) in f.result["message"]
    c = falso.chamadas[0]
    assert c["pc"] is True and "Bash" in c["ferramentas"] and "web" not in c


def test_pc_que_diz_ter_criado_arquivo_inexistente_nao_conclui(cfg, relogio, srv, tmp_path):
    import json as _j
    m, _ = _motor_pc(cfg, relogio, srv, _j.dumps({"resumo": "Feito.", "arquivos": [str(tmp_path / "nao_existe.pdf")]}))
    req = m.estado.criar("pc_executar", {"instrucao": "gere o pdf"}, origem="telegram", quando=relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.FAILED and "nao_existe.pdf" in f.error.message


def test_pc_pedido_por_outra_origem_pede_ok(cfg, relogio, srv):
    m, falso = _motor_pc(cfg, relogio, srv, '{"resumo": "x", "arquivos": []}')
    req = m.estado.criar("pc_executar", {"instrucao": "qualquer coisa"}, origem="maestro", quando=relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL and falso.chamadas == []


def test_pc_pelo_telegram(cfg, relogio, srv):
    r = _motor(cfg, relogio, srv).roteador
    assert r.decidir("/pc organize meus downloads") == \
        NovoPedido(TaskType.PC_EXECUTAR, {"instrucao": "organize meus downloads"})
    from app.agents.haiku import TradutorHaiku as T
    assert T.decidir({"acao": "pc"}, "junta as planilhas de outubro") == \
        NovoPedido(TaskType.PC_EXECUTAR, {"instrucao": "junta as planilhas de outubro"})
