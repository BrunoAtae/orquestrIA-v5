"""Fase 4: Claude Code por linha de comando (com um Claude de mentira; a chamada real é manual)."""
import json
import sys
import time
from pathlib import Path

import pytest

from app.agents.claude_cli import ClaudeCLI, ClaudeErro, Resposta, ambiente_sem_api
from app.core.contracts import Status
from app.motor import montar


class Queda(BaseException):
    """Simula o programa morrendo no meio (não é Exception: o executor não segura)."""


class ClaudeFalso:
    def __init__(self, escrever: dict | None = None, erro: ClaudeErro | None = None, cair_na_primeira=False):
        self.chamadas = []
        self.escrever = escrever or {}
        self.erro = erro
        self.cair_na_primeira = cair_na_primeira

    def executar(self, prompt, modelo, pasta, ferramentas=(), sistema=None, retomar=None, session_id=None,
                 json_schema=None, salvar_sessao=True, timeout_s=None):
        self.chamadas.append({"prompt": prompt, "modelo": modelo, "pasta": Path(pasta), "retomar": retomar,
                              "session_id": session_id, "ferramentas": list(ferramentas)})
        if self.erro:
            raise self.erro
        if self.cair_na_primeira and len(self.chamadas) == 1:
            raise Queda()
        for nome, conteudo in self.escrever.items():
            (Path(pasta) / nome).write_text(conteudo, encoding="utf-8")
        return Resposta(texto="Criei o arquivo.", session_id=retomar or session_id, num_turns=2,
                        duration_ms=1500, custo_usd=0.001, modelo=modelo,
                        bruto={"permission_denials": []})


def _motor(cfg, relogio, falso):
    return montar(cfg, relogio=relogio, cli=falso)


def _criar(m, **payload):
    return m.estado.criar("claude_local", payload, origem="cli", quando=m.relogio())


def _rodar(m, voltas=6):
    for _ in range(voltas):
        m.orquestrador.ciclo()


# ---------------------------------------------------------------- comando e limites
def test_comando_tem_os_limites_fixos():
    cli = ClaudeCLI(exe="claude.exe")
    cmd = cli.montar_comando("haiku", ["Read", "Write"], session_id="abc")
    junto = " ".join(cmd)
    for trecho in ("-p", "--output-format json", "--permission-mode dontAsk", "--setting-sources project",
                   "--strict-mcp-config", "--disable-slash-commands", "--session-id abc"):
        assert trecho in junto
    assert cmd[cmd.index("--allowedTools") + 1] == "Read(./**),Edit(./**)"
    assert "bypassPermissions" not in junto


def test_sem_ferramentas_nao_libera_nada():
    cmd = ClaudeCLI(exe="claude.exe").montar_comando("haiku")
    assert cmd[cmd.index("--tools") + 1] == "" and "--allowedTools" not in cmd


@pytest.mark.parametrize("proibida", ["Bash", "WebFetch", "WebSearch"])
def test_ferramenta_perigosa_e_recusada(proibida):
    with pytest.raises(ClaudeErro):
        ClaudeCLI(exe="claude.exe").montar_comando("haiku", [proibida])


def test_chave_da_api_paga_sai_do_ambiente():
    env = ambiente_sem_api({"ANTHROPIC_API_KEY": "sk-x", "ANTHROPIC_AUTH_TOKEN": "y", "PATH": "p"})
    assert env == {"PATH": "p"}


def test_le_a_saida_json():
    saida = json.dumps({"type": "result", "is_error": False, "result": "OK", "num_turns": 1,
                        "duration_ms": 900, "session_id": "s1", "total_cost_usd": 0.0007})
    r = ClaudeCLI._interpretar(0, saida, "", "haiku")
    assert (r.texto, r.num_turns, r.duration_ms, r.session_id) == ("OK", 1, 900, "s1")


def test_cota_esgotada_e_reconhecida():
    saida = json.dumps({"is_error": True, "result": "Claude AI usage limit reached|1764000000"})
    with pytest.raises(ClaudeErro) as e:
        ClaudeCLI._interpretar(1, saida, "", "haiku")
    assert e.value.codigo == "cota" and e.value.cota


def test_saida_que_nao_e_json():
    with pytest.raises(ClaudeErro) as e:
        ClaudeCLI._interpretar(0, "texto solto", "", "haiku")
    assert e.value.codigo == "saida_invalida"


def test_tempo_esgotado_encerra_o_processo(tmp_path, monkeypatch):
    cli = ClaudeCLI(exe=sys.executable, timeout_s=1)
    monkeypatch.setattr(cli, "montar_comando", lambda *a, **k: [sys.executable, "-c", "import time; time.sleep(60)"])
    inicio = time.monotonic()
    with pytest.raises(ClaudeErro) as e:
        cli.executar("x", "haiku", tmp_path)
    assert e.value.codigo == "tempo_esgotado"
    assert time.monotonic() - inicio < 30


def test_claude_ausente():
    cli = ClaudeCLI(exe=None)
    cli.exe = None
    with pytest.raises(ClaudeErro) as e:
        cli.montar_comando("haiku")
    assert e.value.codigo == "nao_encontrado"


# ---------------------------------------------------------------- tarefa claude_local
def test_tarefa_local_concluida_e_conferida_pelo_python(cfg, relogio):
    falso = ClaudeFalso(escrever={"ola.txt": "OK"})
    m = _motor(cfg, relogio, falso)
    req = _criar(m, instrucao="crie ola.txt com OK", arquivo_esperado="ola.txt", conteudo_esperado="OK")
    _rodar(m)
    final = m.estado.carregar(req.request_id)
    assert final.status is Status.COMPLETED
    assert final.evidence.verification_method == "arquivo_conferido_pelo_python"
    assert falso.chamadas[0]["pasta"] == cfg.pasta_trabalho / "claude" / req.request_id
    assert falso.chamadas[0]["modelo"] == "haiku" and falso.chamadas[0]["session_id"]
    assert [h.para for h in final.history] == ["classified", "queued", "running", "verifying", "completed"]


def test_arquivo_errado_nao_conclui(cfg, relogio):
    m = _motor(cfg, relogio, ClaudeFalso(escrever={"ola.txt": "outra coisa"}))
    req = _criar(m, instrucao="x", arquivo_esperado="ola.txt", conteudo_esperado="OK")
    _rodar(m)
    final = m.estado.carregar(req.request_id)
    assert final.status is Status.FAILED and final.error.code == "verificacao_falhou"


def test_queda_no_meio_retoma_a_mesma_sessao(cfg, relogio):
    falso = ClaudeFalso(escrever={"ola.txt": "OK"}, cair_na_primeira=True)
    m = _motor(cfg, relogio, falso)
    req = _criar(m, instrucao="crie ola.txt", arquivo_esperado="ola.txt", conteudo_esperado="OK")
    with pytest.raises(Queda):
        _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.RUNNING  # ficou pela metade

    m2 = _motor(cfg, relogio, falso)  # "religou"
    resumo = m2.recuperacao.na_partida()
    assert resumo.retomados == [req.request_id]
    _rodar(m2)
    final = m2.estado.carregar(req.request_id)
    assert final.status is Status.COMPLETED and final.result["retomado"] is True
    primeira, segunda = falso.chamadas
    assert segunda["retomar"] == primeira["session_id"]  # --resume da mesma sessão


def test_queda_depois_do_arquivo_pronto_nao_chama_de_novo(cfg, relogio):
    falso = ClaudeFalso(cair_na_primeira=True)
    m = _motor(cfg, relogio, falso)
    req = _criar(m, instrucao="crie ola.txt", arquivo_esperado="ola.txt", conteudo_esperado="OK")
    with pytest.raises(Queda):
        _rodar(m)
    pasta = cfg.pasta_trabalho / "claude" / req.request_id
    (pasta / "ola.txt").write_text("OK", encoding="utf-8")  # o Claude terminou um instante antes da queda
    m2 = _motor(cfg, relogio, falso)
    m2.recuperacao.na_partida()
    _rodar(m2)
    assert m2.estado.carregar(req.request_id).status is Status.COMPLETED
    assert len(falso.chamadas) == 1


@pytest.mark.parametrize("payload", [{"instrucao": "x", "ferramentas": ["Bash"]},
                                     {"instrucao": "x", "arquivo_esperado": "../fora.txt"},
                                     {"instrucao": "x", "arquivo_esperado": "C:/Windows/x.txt"},
                                     {"instrucao": "x", "modelo": "gpt"}])
def test_payload_fora_dos_limites_falha_sem_chamar_o_claude(cfg, relogio, payload):
    falso = ClaudeFalso()
    m = _motor(cfg, relogio, falso)
    req = _criar(m, **payload)
    _rodar(m)
    final = m.estado.carregar(req.request_id)
    assert final.status is Status.FAILED and final.error.code == "payload_invalido"
    assert falso.chamadas == []


def test_cota_esgotada_vira_falha_com_codigo(cfg, relogio):
    m = _motor(cfg, relogio, ClaudeFalso(erro=ClaudeErro("cota", "usage limit reached", cota=True)))
    req = _criar(m, instrucao="x")
    _rodar(m)
    final = m.estado.carregar(req.request_id)
    assert final.status is Status.FAILED and final.error.code == "cota"


def test_comando_claude_no_telegram(cfg, relogio):
    from app.core.router import NovoPedido
    m = _motor(cfg, relogio, ClaudeFalso())
    d = m.roteador.decidir("/claude organize as ideias")
    assert isinstance(d, NovoPedido) and d.payload == {"instrucao": "organize as ideias"}
