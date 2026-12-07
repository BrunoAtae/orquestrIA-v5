"""Auditoria Etapa 1 (29/11/2026, revisão do Codex): correções C1, C2 e C4.

C1: /pc sugerido pela IA da conversa (telegram_ia, painel_ia) sempre pede o seu OK; o /pc digitado segue sozinho.
C2: o plano do Maestro (maestro_executar) sempre pede OK, por regra, venha de onde vier.
C4: as regras de aprovação são conferidas nos DOIS modos: P2 automático ligado (o padrão real do PC) e desligado.
Nunca toca a rede: o Claude é falso."""
import pytest

from app.agents.claude_cli import Resposta
from app.core.contracts import Status, TaskType
from app.core.permissions import motivo_do_freio
from app.motor import montar
from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas

MODOS = [pytest.param(True, id="p2_automatico_ligado"), pytest.param(False, id="p2_automatico_desligado")]


class ClaudeFalso:
    def __init__(self, texto='{"resumo": "feito", "arquivos": []}'):
        self.texto, self.chamadas = texto, []

    def executar(self, prompt, modelo, pasta, **kw):
        self.chamadas.append({"prompt": prompt, "modelo": modelo})
        return Resposta(texto=self.texto, session_id=None, num_turns=1, duration_ms=1, custo_usd=0.0,
                        modelo=modelo, bruto={})


def _motor(cfg, relogio, automatico: bool):
    cfg.dados.update({"p2_autoaprovado": automatico, "freio_p2": True, "enderecos_proprios": ["eu@meu.com"]})
    integ, _ = integracoes_falsas(ServidorFalso())
    falso = ClaudeFalso()
    return montar(cfg, relogio=relogio, cli=falso, integracoes=integ), falso


def _rodar(m, n=6):
    for _ in range(n):
        m.orquestrador.ciclo()


# ---------------------------------------------------------------- o freio, peça por peça
@pytest.mark.parametrize("origem", ["telegram_ia", "painel_ia"])
def test_c1_pc_sugerido_pela_ia_tem_motivo_para_pedir_ok(cfg, relogio, origem):
    m, _ = _motor(cfg, relogio, True)
    req = m.estado.criar(TaskType.PC_EXECUTAR, {"instrucao": "x"}, origem=origem, quando=relogio())
    assert motivo_do_freio(req)


@pytest.mark.parametrize("origem", ["telegram", "cli"])
def test_c1_pc_digitado_por_voce_nao_tem_freio(cfg, relogio, origem):
    m, _ = _motor(cfg, relogio, True)
    req = m.estado.criar(TaskType.PC_EXECUTAR, {"instrucao": "x"}, origem=origem, quando=relogio())
    assert motivo_do_freio(req) is None


@pytest.mark.parametrize("origem", ["maestro", "telegram", "cli", "telegram_ia"])
def test_c2_plano_do_maestro_sempre_tem_freio(cfg, relogio, origem):
    m, _ = _motor(cfg, relogio, True)
    req = m.estado.criar(TaskType.MAESTRO_EXECUTAR, {"pedido": "x", "plano": {"tarefas": []}}, origem=origem,
                         quando=relogio())
    assert motivo_do_freio(req)


# ---------------------------------------------------------------- C4: o motor inteiro, nos dois modos
@pytest.mark.parametrize("automatico", MODOS)
@pytest.mark.parametrize("origem", ["telegram_ia", "painel_ia"])
def test_pc_sugerido_pela_ia_espera_o_ok_e_nao_chama_o_claude(cfg, relogio, automatico, origem):
    m, falso = _motor(cfg, relogio, automatico)
    req = m.estado.criar(TaskType.PC_EXECUTAR, {"instrucao": "leia o cofre"}, origem=origem, quando=relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL
    assert falso.chamadas == []


@pytest.mark.parametrize("automatico", MODOS)
@pytest.mark.parametrize("origem", ["maestro", "telegram", "cli"])
def test_plano_do_maestro_espera_o_ok_nos_dois_modos(cfg, relogio, automatico, origem):
    m, falso = _motor(cfg, relogio, automatico)
    req = m.estado.criar(TaskType.MAESTRO_EXECUTAR, {"pedido": "x", "plano": {"tarefas": []}}, origem=origem,
                         quando=relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL
    assert falso.chamadas == []


@pytest.mark.parametrize("automatico", MODOS)
@pytest.mark.parametrize("tipo, payload", [
    (TaskType.EMAIL_ENVIAR, {"para": "estranho@x.com", "assunto": "a", "corpo": "b"}),
    (TaskType.APAGAR_CONFIRMAR, {"itens": ["C:/x"]}),
    (TaskType.PC_EXECUTAR, {"instrucao": "x"}),  # vindo do painel (origem que não é sua)
])
def test_p2_de_fora_ou_sensivel_espera_o_ok_nos_dois_modos(cfg, relogio, automatico, tipo, payload):
    m, falso = _motor(cfg, relogio, automatico)
    origem = "painel" if tipo is TaskType.PC_EXECUTAR else "telegram"
    req = m.estado.criar(tipo, payload, origem=origem, quando=relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL
    assert falso.chamadas == []


def test_pc_digitado_por_voce_roda_sozinho_com_o_automatico_ligado(cfg, relogio):
    m, falso = _motor(cfg, relogio, True)
    req = m.estado.criar(TaskType.PC_EXECUTAR, {"instrucao": "liste a área de trabalho"}, origem="telegram",
                         quando=relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is not Status.AWAITING_APPROVAL
    assert len(falso.chamadas) == 1


def test_pc_digitado_por_voce_pede_ok_com_o_automatico_desligado(cfg, relogio):
    m, falso = _motor(cfg, relogio, False)
    req = m.estado.criar(TaskType.PC_EXECUTAR, {"instrucao": "x"}, origem="telegram", quando=relogio())
    _rodar(m)
    assert m.estado.carregar(req.request_id).status is Status.AWAITING_APPROVAL
    assert falso.chamadas == []
