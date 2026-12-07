"""Fase 5: o Maestro planeja, delega ao Haiku e revisa (com um Claude de mentira)."""
import json
from pathlib import Path

import pytest

from app.agents.claude_cli import ClaudeErro, Resposta
from app.agents.haiku import TradutorHaiku
from app.agents.maestro import SCHEMA_PLANO, SCHEMA_REVISAO
from app.core.contracts import Status, TaskType
from app.core.permissions import hash_conteudo
from app.core.router import Consultar, NovoPedido, Responder
from app.motor import montar

PLANO = {"resumo": "Checklist de abertura", "arquivos_lidos": ["00_SISTEMA/INDEX.md", "nao/existe.md"],
         "tarefas": [{"instrucao": "Crie checklist.txt com 3 itens; o primeiro é ABRIR CAIXA",
                      "arquivo_esperado": "checklist.txt", "conteudo_esperado": "ABRIR CAIXA",
                      "criterio": "tem ABRIR CAIXA"},
                     {"instrucao": "Crie avisos.txt com a palavra EQUIPE", "arquivo_esperado": "avisos.txt",
                      "criterio": "tem EQUIPE"}],
         "pendencias": ["horário de abertura não informado"]}


class ClaudeTresPapeis:
    def __init__(self, plano=None, aprovar=True, haiku_escreve=True):
        self.plano = plano or PLANO
        self.aprovar = aprovar
        self.haiku_escreve = haiku_escreve
        self.chamadas = []

    def executar(self, prompt, modelo, pasta, ferramentas=(), sistema=None, retomar=None, session_id=None,
                 json_schema=None, salvar_sessao=True, timeout_s=None):
        papel = ("maestro_plano" if json_schema is SCHEMA_PLANO else
                 "maestro_revisao" if json_schema is SCHEMA_REVISAO else "haiku")
        self.chamadas.append({"papel": papel, "modelo": modelo, "pasta": Path(pasta),
                              "ferramentas": list(ferramentas), "prompt": prompt})
        if papel == "maestro_plano":
            texto = json.dumps(self.plano)
        elif papel == "maestro_revisao":
            texto = json.dumps({"aprovado": self.aprovar, "comentario": "Tudo conforme." if self.aprovar
                                else "Falta item.", "por_tarefa": []})
        else:
            if self.haiku_escreve:
                if "checklist" in prompt:
                    (Path(pasta) / "checklist.txt").write_text("ABRIR CAIXA\nLIGAR LUZES\nCONFERIR ESTOQUE")
                else:
                    (Path(pasta) / "avisos.txt").write_text("Reunião com a EQUIPE às 8h")
            texto = "Feito."
        return Resposta(texto=texto, session_id=session_id, num_turns=1, duration_ms=10, custo_usd=0.0,
                        modelo=modelo, bruto={})


@pytest.fixture
def ambiente(cfg, relogio):
    falso = ClaudeTresPapeis()
    (cfg.vault / "00_SISTEMA").mkdir(parents=True, exist_ok=True)
    (cfg.vault / "00_SISTEMA" / "INDEX.md").write_text("# índice", encoding="utf-8")
    return montar(cfg, relogio=relogio, cli=falso), falso


def _ciclos(m, n=8):
    for _ in range(n):
        m.orquestrador.ciclo()


def _aprovar(m, rid):
    req = m.estado.carregar(rid)
    m.aprovacoes.decidir(req, True, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(req))


def test_maestro_planeja_delega_ao_haiku_e_verifica(ambiente, cfg):
    m, falso = ambiente
    plan = m.estado.criar("maestro_planejar", {"pedido": "monte um checklist de abertura da loja"},
                          origem="cli", quando=m.relogio())
    _ciclos(m)
    plan = m.estado.carregar(plan.request_id)
    assert plan.status is Status.COMPLETED
    assert plan.evidence.verification_method == "plano_validado_pelo_python"
    # o Maestro só leu (pasta = Vault, sem escrever) e o Python conferiu o que ele disse ter lido
    assert falso.chamadas[0]["pasta"] == cfg.vault and falso.chamadas[0]["modelo"] == "opus"
    assert set(falso.chamadas[0]["ferramentas"]) == {"Read", "Glob", "Grep"}
    assert plan.result["maestro"]["arquivos_lidos_conferidos"] == ["00_SISTEMA/INDEX.md"]
    assert plan.result["maestro"]["arquivos_lidos_inexistentes"] == ["nao/existe.md"]

    exe = m.estado.carregar(plan.result["execucao"])
    assert exe.parent_id == plan.request_id and exe.status is Status.AWAITING_APPROVAL  # plano pede OK
    assert len(falso.chamadas) == 1  # nada do Haiku rodou antes do OK

    _aprovar(m, exe.request_id)
    _ciclos(m)
    exe = m.estado.carregar(exe.request_id)
    assert exe.status is Status.COMPLETED
    assert exe.evidence.verification_method == "filhos_conferidos_pelo_python_e_revisao_do_maestro"
    filhos = [m.estado.carregar(r) for r in exe.result["filhos"]]
    assert len(filhos) == 2
    for f in filhos:
        assert f.parent_id == exe.request_id and f.task_type is TaskType.CLAUDE_LOCAL
        assert f.status is Status.COMPLETED and f.evidence.verified
    assert [c["papel"] for c in falso.chamadas] == ["maestro_plano", "haiku", "haiku", "maestro_revisao"]
    assert all(c["modelo"] == "haiku" for c in falso.chamadas if c["papel"] == "haiku")
    # a revisão recebeu o conteúdo REAL lido pelo Python
    assert "ABRIR CAIXA" in falso.chamadas[-1]["prompt"] and "EQUIPE" in falso.chamadas[-1]["prompt"]
    # e o briefing original, para conferir que nada foi inventado além dele
    assert "<briefing>" in falso.chamadas[-1]["prompt"] and "o primeiro é ABRIR CAIXA" in falso.chamadas[-1]["prompt"]
    # 28/11/2026: o que o Haiku produziu chega até você na mensagem final (antes só ia o comentário da revisão)
    from app.telegram.textos import texto_final
    assert "ABRIR CAIXA" in exe.result["texto"] and "EQUIPE" in exe.result["texto"]
    assert "ABRIR CAIXA" in texto_final(exe)


def test_negar_o_plano_nao_roda_nada(ambiente):
    m, falso = ambiente
    plan = m.estado.criar("maestro_planejar", {"pedido": "algo"}, origem="cli", quando=m.relogio())
    _ciclos(m)
    exe_id = m.estado.carregar(plan.request_id).result["execucao"]
    req = m.estado.carregar(exe_id)
    m.aprovacoes.decidir(req, False, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(req))
    _ciclos(m)
    assert m.estado.carregar(exe_id).status is Status.FAILED
    assert [c["papel"] for c in falso.chamadas] == ["maestro_plano"]


def test_maestro_reprova_e_o_pedido_nao_conclui(cfg, relogio):
    falso = ClaudeTresPapeis(aprovar=False)
    m = montar(cfg, relogio=relogio, cli=falso)
    plan = m.estado.criar("maestro_planejar", {"pedido": "algo"}, origem="cli", quando=m.relogio())
    _ciclos(m)
    exe_id = m.estado.carregar(plan.request_id).result["execucao"]
    _aprovar(m, exe_id)
    _ciclos(m)
    exe = m.estado.carregar(exe_id)
    assert exe.status is Status.FAILED and exe.error.code == "verificacao_falhou"


def test_haiku_que_nao_entrega_reprova_pelo_python(cfg, relogio):
    falso = ClaudeTresPapeis(haiku_escreve=False)  # e o Maestro, mesmo assim, "aprovaria"
    m = montar(cfg, relogio=relogio, cli=falso)
    plan = m.estado.criar("maestro_planejar", {"pedido": "algo"}, origem="cli", quando=m.relogio())
    _ciclos(m)
    exe_id = m.estado.carregar(plan.request_id).result["execucao"]
    _aprovar(m, exe_id)
    _ciclos(m)
    exe = m.estado.carregar(exe_id)
    assert exe.status is Status.FAILED  # o Python não aceita "feito" sem arquivo
    assert exe.error.code == "verificacao_falhou"


@pytest.mark.parametrize("plano_ruim", [
    {"resumo": "x", "arquivos_lidos": [], "tarefas": []},
    {"resumo": "ok", "arquivos_lidos": [], "tarefas": [{"instrucao": "crie algo aqui", "arquivo_esperado": "../fora.txt",
                                                         "criterio": "abc"}]},
    {"resumo": "ok", "arquivos_lidos": [], "tarefas": [{"instrucao": "crie algo aqui", "arquivo_esperado": "a.txt",
                                                         "criterio": "abc"}] * 6},
])
def test_plano_fora_das_regras_e_recusado_pelo_python(cfg, relogio, plano_ruim):
    m = montar(cfg, relogio=relogio, cli=ClaudeTresPapeis(plano=plano_ruim))
    plan = m.estado.criar("maestro_planejar", {"pedido": "algo"}, origem="cli", quando=m.relogio())
    _ciclos(m)
    final = m.estado.carregar(plan.request_id)
    assert final.status is Status.FAILED and final.error.code == "plano_invalido"
    assert [r.task_type for r in m.estado.listar()] == [TaskType.MAESTRO_PLANEJAR]  # nada foi criado


def test_queda_durante_a_execucao_nao_duplica_filhos(cfg, relogio):
    class Cai(BaseException):
        pass

    falso = ClaudeTresPapeis()
    original = falso.executar
    estado = {"caiu": False}

    def executar(*a, **k):
        r = original(*a, **k)
        if falso.chamadas[-1]["papel"] == "haiku" and not estado["caiu"]:
            estado["caiu"] = True
            raise Cai()  # cai logo depois do primeiro Haiku escrever
        return r

    falso.executar = executar
    m = montar(cfg, relogio=relogio, cli=falso)
    plan = m.estado.criar("maestro_planejar", {"pedido": "algo"}, origem="cli", quando=m.relogio())
    _ciclos(m)
    exe_id = m.estado.carregar(plan.request_id).result["execucao"]
    _aprovar(m, exe_id)
    with pytest.raises(Cai):
        _ciclos(m)
    m2 = montar(cfg, relogio=relogio, cli=falso)
    m2.recuperacao.na_partida()
    _ciclos(m2)
    exe = m2.estado.carregar(exe_id)
    assert exe.status is Status.COMPLETED
    filhos_claude = [r for r in m2.estado.listar() if r.task_type is TaskType.CLAUDE_LOCAL]
    assert len(filhos_claude) == 2  # nenhum filho duplicado


# ---------------------------------------------------------------- tradutor (texto livre)
@pytest.mark.parametrize("dados,esperado", [
    ({"acao": "planejar"}, NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": "TEXTO ORIGINAL"})),
    ({"acao": "status"}, Consultar("status")),
    ({"acao": "lembrete", "lembrete": {"descricao": "pagar conta", "data": "2026-11-25", "hora": ""}},
     NovoPedido(TaskType.CREATE_REMINDER, {"description": "pagar conta", "date": "2026-11-25", "time": ""})),
])
def test_tradutor_so_monta_acoes_da_lista(dados, esperado):
    assert TradutorHaiku.decidir(dados, "TEXTO ORIGINAL") == esperado


def test_tradutor_com_acao_inventada_nao_executa():
    d = TradutorHaiku.decidir({"acao": "apagar_tudo"}, "x")
    assert isinstance(d, Responder) and "Nada foi executado" in d.texto


def test_tradutor_sem_claude_responde_honesto(tmp_path):
    class SemCota:
        def executar(self, *a, **k):
            raise ClaudeErro("cota", "usage limit", cota=True)

    d = TradutorHaiku(SemCota(), tmp_path, hoje=lambda: "2026-11-24")("me lembra de algo")
    assert isinstance(d, Responder) and "cota" in d.texto


def test_comando_maestro(cfg, relogio):
    m = montar(cfg, relogio=relogio, cli=ClaudeTresPapeis())
    assert m.roteador.decidir("/maestro organize a semana") == NovoPedido(
        TaskType.MAESTRO_PLANEJAR, {"pedido": "organize a semana"})
