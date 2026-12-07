"""Fase 6 (02/12/2026): receitas que deram certo. Rascunho até o ✅, oferta no pedido parecido, revisão na falha."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import pytest

from app.core.contracts import ErrorInfo, Status, TaskType
from app.core.permissions import hash_conteudo
from app.core.router import NovoPedido, Responder
from app.modulos.base import Ligacoes
from app.modulos.receitas import ModuloReceitas
from app.motor import montar
from app.receitas.livro import LivroReceitas, hash_plano, palavras, semelhanca

T0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone(timedelta(hours=-3)))
PEDIDO = "monte um checklist de abertura da loja da Vitale"


def plano(n: int = 1, extra: str = "") -> dict:
    return {"resumo": f"Checklist de abertura{extra}", "arquivos_lidos": [], "pendencias": [],
            "tarefas": [{"instrucao": f"Escreva o passo {i} do checklist{extra}", "arquivo_esperado": f"passo{i}.md",
                         "conteudo_esperado": None, "criterio": "tem o passo"} for i in range(1, n + 1)]}


@dataclass
class PedidoFalso:
    request_id: str
    status: Status
    payload: dict
    updated_at: datetime = T0 + timedelta(minutes=5)
    task_type: TaskType = TaskType.MAESTRO_EXECUTAR
    error: Optional[ErrorInfo] = None


def feito(rid, pedido=PEDIDO, p=None, **kw):
    return PedidoFalso(rid, Status.COMPLETED, {"pedido": pedido, "plano": p or plano(2)}, **kw)


def falhou(rid, codigo="verificacao_falhou", pedido=PEDIDO, p=None):
    return PedidoFalso(rid, Status.FAILED, {"pedido": pedido, "plano": p or plano(2)},
                       error=ErrorInfo(code=codigo, message="a entrega não apareceu"))


@pytest.fixture
def livro(tmp_path):
    lv = LivroReceitas(tmp_path)
    lv.iniciar(T0)
    return lv


# ---------------------------------------------------------------- livro
def test_deu_certo_vira_rascunho_e_nao_repete(livro):
    aviso = livro.observar(feito("REQ-20261202-0001"))
    assert "RASCUNHO" in aviso and "/receita aprovar 1" in aviso
    [r] = livro.receitas()
    assert r.situacao == "rascunho" and r.hash == hash_plano(plano(2)) and r.versao == 1
    assert livro.observar(feito("REQ-20261202-0001")) is None  # mesmo pedido: não repete
    assert livro.observar(feito("REQ-20261202-0002")) is None  # mesmo plano: não duplica
    assert len(livro.receitas()) == 1


def test_rascunho_nao_e_oferecido_so_aprovada(livro):
    livro.observar(feito("REQ-20261202-0001"))
    assert livro.parecida("checklist de abertura da loja Vitale") is None
    r = livro.receitas()[0]
    with pytest.raises(ValueError, match="mudou"):
        livro.aprovar(r.id, "0" * 64, "REQ-20261202-0009", T0)
    livro.aprovar(r.id, r.hash, "REQ-20261202-0009", T0)
    achou = livro.parecida("checklist de abertura da loja Vitale")
    assert achou and achou[0].id == r.id
    assert livro.parecida("resumo das vendas de novembro") is None


def test_aprovada_que_falha_volta_para_revisao(livro):
    livro.observar(feito("REQ-20261202-0001"))
    r = livro.receitas()[0]
    livro.aprovar(r.id, r.hash, "REQ-20261202-0002", T0)
    assert livro.observar(falhou("REQ-20261202-0003", codigo="aprovacao_negada")) is None  # você recusou: não conta
    assert livro.receita(r.id).situacao == "aprovada"
    aviso = livro.observar(falhou("REQ-20261202-0004"))
    assert "voltou para revisão" in aviso
    r2 = livro.receita(r.id)
    assert r2.situacao == "revisao" and r2.falhas[0]["req"] == "REQ-20261202-0004"
    assert livro.parecida(PEDIDO) is None  # em revisão não é oferecida
    livro.aprovar(r.id, r.hash, "REQ-20261202-0005", T0)  # você olhou e aprovou de novo
    assert livro.receita(r.id).situacao == "aprovada"


def test_uso_com_sucesso_conta(livro):
    livro.observar(feito("REQ-20261202-0001"))
    r = livro.receitas()[0]
    livro.aprovar(r.id, r.hash, "REQ-20261202-0002", T0)
    livro.observar(feito("REQ-20261202-0003", pedido="outro texto qualquer"))
    assert livro.receita(r.id).usos == 1


def test_receita_mudada_fica_rascunho_ate_o_ok(livro):
    livro.observar(feito("REQ-20261202-0001"))
    antiga = livro.receitas()[0]
    livro.aprovar(antiga.id, antiga.hash, "REQ-20261202-0002", T0)
    aviso = livro.observar(feito("REQ-20261202-0003", pedido=PEDIDO + " nova", p=plano(3, " v2")))
    assert "mudança da receita 1" in aviso
    nova = livro.receitas()[-1]
    assert nova.situacao == "rascunho" and nova.substitui == antiga.id and nova.versao == 2
    assert livro.parecida(PEDIDO)[0].id == antiga.id  # a antiga continua valendo
    livro.aprovar(nova.id, nova.hash, "REQ-20261202-0004", T0)
    assert livro.receita(antiga.id).situacao == "substituida"
    assert livro.parecida(PEDIDO)[0].id == nova.id


def test_segredo_nao_vira_receita(livro):
    aviso = livro.observar(feito("REQ-20261202-0001", pedido="anote a senha do banco no checklist"))
    assert "não guardei" in aviso and livro.receitas() == []


def test_historico_antigo_nao_vira_receita(livro):
    assert livro.observar(feito("REQ-20261202-0001", updated_at=T0 - timedelta(days=1))) is None
    assert livro.receitas() == []


def test_arquivar_nao_apaga(livro):
    livro.observar(feito("REQ-20261202-0001"))
    livro.arquivar(1)
    assert livro.receita(1).situacao == "arquivada"


def test_semelhanca_por_script():
    a = palavras("Monte um checklist de abertura da loja")
    assert a == ["checklist", "abertura", "loja"]
    assert semelhanca(a, palavras("checklist da abertura das lojas")) == 1.0
    assert semelhanca(a, palavras("relatório de vendas")) == 0.0


# ---------------------------------------------------------------- módulo: aprender, avisar, oferecer
class EstadoFalso:
    def __init__(self, pedidos):
        self.pedidos = pedidos

    def listar(self):
        return self.pedidos


def test_rodada_aprende_e_avisa(tmp_path):
    estado = EstadoFalso([])
    mod = ModuloReceitas(LivroReceitas(tmp_path), estado, relogio=lambda: T0)
    avisos = []
    import threading
    mod.ligar(Ligacoes(avisar_dono=avisos.append, anotar_resultado=lambda *a: None, parar=threading.Event()))
    mod.rodada(agora_s=100)  # marca o começo
    estado.pedidos.append(feito("REQ-20261202-0001"))
    mod.rodada(agora_s=110)  # cedo demais: espera 30 s
    assert avisos == []
    mod.rodada(agora_s=200)
    assert len(avisos) == 1 and "receita 1" in avisos[0]
    mod.rodada(agora_s=300)
    assert len(avisos) == 1


def _aprovada(mod):
    mod.livro.iniciar(T0)
    mod.livro.observar(feito("REQ-20261202-0001"))
    r = mod.livro.receitas()[0]
    mod.livro.aprovar(r.id, r.hash, "REQ-20261202-0002", T0)
    return r


def test_oferece_em_vez_de_planejar_do_zero(tmp_path):
    mod = ModuloReceitas(LivroReceitas(tmp_path))
    r = _aprovada(mod)
    d = mod.ajustar(NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": "checklist de abertura da loja Vitale"}))
    assert isinstance(d, Responder) and f"/receita usar {r.id}" in d.texto and "/receita nova" in d.texto
    usar = mod._comando(f"usar {r.id}")
    assert isinstance(usar, NovoPedido) and usar.task_type is TaskType.MAESTRO_EXECUTAR
    assert usar.payload == {"pedido": "checklist de abertura da loja Vitale", "plano": r.plano}
    outro = NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": "resumo das vendas de novembro"})
    assert mod.ajustar(outro) is outro


def test_pensar_do_zero_passa_sem_nova_oferta(tmp_path):
    mod = ModuloReceitas(LivroReceitas(tmp_path))
    _aprovada(mod)
    pedido = NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": "checklist de abertura da loja Vitale"})
    assert isinstance(mod.ajustar(pedido), Responder)
    nova = mod._comando("nova")
    assert isinstance(nova, NovoPedido) and nova.task_type is TaskType.MAESTRO_PLANEJAR
    assert mod.ajustar(nova) is nova  # passa direto para o Maestro planejar
    assert isinstance(mod.ajustar(pedido), Responder)  # da próxima vez, oferece de novo


def test_rascunho_nao_se_usa(tmp_path):
    mod = ModuloReceitas(LivroReceitas(tmp_path))
    mod.livro.iniciar(T0)
    mod.livro.observar(feito("REQ-20261202-0001"))
    assert "só uso receita aprovada" in mod._comando("usar 1").texto


# ---------------------------------------------------------------- pelo motor: aprovar sempre pede ✅
@pytest.fixture
def m(cfg, relogio):
    cfg.dados["p2_autoaprovado"] = True
    return montar(cfg, relogio=relogio)


def _rodar(m):
    for _ in range(6):
        m.orquestrador.ciclo()


def test_aprovar_receita_pede_ok_e_usar_ainda_pede_ok_do_plano(m):
    mod = next(x for x in m.modulos if x.nome == "receitas")
    mod.livro.iniciar(m.relogio() - timedelta(days=1))
    mod.livro.observar(feito("REQ-20261202-0001", updated_at=m.relogio()))
    d = m.roteador.decidir("/receita aprovar 1")
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.RECEITA_APROVAR
    rid = m.estado.criar(d.task_type, d.payload, origem="telegram", quando=m.relogio()).request_id
    _rodar(m)
    req = m.estado.carregar(rid)
    assert req.status is Status.AWAITING_APPROVAL and "Plano: Checklist" in req.payload["texto"]
    assert mod.livro.receita(1).situacao == "rascunho"
    m.aprovacoes.decidir(req, True, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(req))
    _rodar(m)
    assert m.estado.carregar(rid).status is Status.COMPLETED
    assert mod.livro.receita(1).situacao == "aprovada"

    oferta = m.roteador.decidir("/maestro checklist de abertura da loja Vitale")
    assert isinstance(oferta, Responder) and "/receita usar 1" in oferta.texto
    usar = m.roteador.decidir("/receita usar 1")
    r2 = m.estado.criar(usar.task_type, usar.payload, origem="telegram", quando=m.relogio()).request_id
    _rodar(m)
    assert m.estado.carregar(r2).status is Status.AWAITING_APPROVAL  # o plano reaproveitado ainda pede ✅


def test_arquivar_pelo_motor(m):
    mod = next(x for x in m.modulos if x.nome == "receitas")
    mod.livro.iniciar(m.relogio() - timedelta(days=1))
    mod.livro.observar(feito("REQ-20261202-0001", updated_at=m.relogio()))
    d = m.roteador.decidir("/receita arquivar 1")
    rid = m.estado.criar(d.task_type, d.payload, origem="telegram", quando=m.relogio()).request_id
    _rodar(m)
    assert m.estado.carregar(rid).status is Status.COMPLETED
    assert "Ainda não há receitas" in m.roteador.decidir("/receitas").texto


# ---------------------------------------------------------------- ponta a ponta com o Maestro (Claude de mentira)
def test_ponta_a_ponta_com_o_maestro(cfg, relogio):
    from tests.test_maestro import ClaudeTresPapeis
    falso = ClaudeTresPapeis()
    (cfg.vault / "00_SISTEMA").mkdir(parents=True, exist_ok=True)
    (cfg.vault / "00_SISTEMA" / "INDEX.md").write_text("# índice", encoding="utf-8")
    m = montar(cfg, relogio=relogio, cli=falso)
    mod = next(x for x in m.modulos if x.nome == "receitas")
    avisos = []
    import threading
    mod.ligar(Ligacoes(avisar_dono=avisos.append, anotar_resultado=lambda *a: None, parar=threading.Event()))
    relogio_s = iter(range(0, 10000, 100))
    mod.rodada(agora_s=next(relogio_s))  # marca o começo do livro

    def criar(texto):
        d = m.roteador.decidir(texto)
        assert isinstance(d, NovoPedido), d
        return m.estado.criar(d.task_type, d.payload, origem="telegram", quando=m.relogio()).request_id

    def aprovar_e_rodar(rid):
        for _ in range(8):
            m.orquestrador.ciclo()
        req = m.estado.carregar(rid)
        assert req.status is Status.AWAITING_APPROVAL, (req.status, req.error)
        m.aprovacoes.decidir(req, True, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(req))
        for _ in range(8):
            m.orquestrador.ciclo()
        mod.rodada(agora_s=next(relogio_s))
        return m.estado.carregar(rid)

    # 1. primeira vez: planeja do zero, você aprova o plano, deu certo -> rascunho
    plan = criar("/maestro monte um checklist de abertura da loja")
    for _ in range(8):
        m.orquestrador.ciclo()
    exe = aprovar_e_rodar(m.estado.carregar(plan).result["execucao"])
    assert exe.status is Status.COMPLETED, exe.error
    [r] = mod.livro.receitas()
    assert r.situacao == "rascunho" and "receita 1" in avisos[-1]

    # 2. rascunho não é oferecido; você aprova a receita (sempre com ✅)
    assert isinstance(m.roteador.decidir("/maestro checklist de abertura da loja"), NovoPedido)
    assert aprovar_e_rodar(criar("/receita aprovar 1")).status is Status.COMPLETED
    assert mod.livro.receita(1).situacao == "aprovada"

    # 3. pedido parecido: oferece em vez de pensar do zero; reaproveitar ainda pede o ✅ do plano
    oferta = m.roteador.decidir("/maestro checklist de abertura da loja")
    assert isinstance(oferta, Responder) and "/receita usar 1" in oferta.texto
    planos_antes = sum(c["papel"] == "maestro_plano" for c in falso.chamadas)
    feito = aprovar_e_rodar(criar("/receita usar 1"))
    assert feito.status is Status.COMPLETED, feito.error
    assert sum(c["papel"] == "maestro_plano" for c in falso.chamadas) == planos_antes  # não pensou do zero
    assert mod.livro.receita(1).usos == 1

    # 4. a receita falha de verdade (o Haiku não entrega) -> volta para revisão e sai das ofertas
    falso.haiku_escreve = False
    falhou = aprovar_e_rodar(criar("/receita usar 1"))
    assert falhou.status is Status.FAILED
    assert mod.livro.receita(1).situacao == "revisao" and "revisão" in avisos[-1]
    assert isinstance(m.roteador.decidir("/maestro checklist de abertura da loja"), NovoPedido)
