"""P-56, Fase 2 (02/12/2026): metas (com alvo ou de "feita ou não"), pelo Telegram e pelo app (porta do motor)."""
from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api import porta as mod_porta
from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido, Responder
from app.metas.caderno import CadernoMetas, MetaErro, ler_numero, ler_prazo, linha_meta, num_txt
from app.modulos.metas import entender_nova

SENHA = "m" * 43
BR = datetime(2026, 11, 24, 21, 0).astimezone().tzinfo
QUANDO = datetime(2026, 11, 24, 21, 0, tzinfo=BR)
HOJE = date(2026, 11, 24)


def _rodar(m, tipo, payload, origem="cli"):
    req = m.estado.criar(tipo, payload, origem=origem, quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


# ---------------------------------------------------------------- números e datas em português (estritos)
@pytest.mark.parametrize("texto,valor", [
    ("3", "3.00"), ("+3", "3.00"), ("-2", "-2.00"), ("1.500", "1500.00"), ("1.500,50", "1500.50"),
    ("2.000,5", "2000.50"), ("2 mil", "2000.00"), ("R$ 300", "300.00"), ("R$ 1.234.567,89", "1234567.89"),
    ("0,1", "0.10"),
])
def test_ler_numero(texto, valor):
    assert ler_numero(texto) == Decimal(valor)


@pytest.mark.parametrize("texto", ["1.5", "1,500", "12.34.5", "abc", "", "3x", "1,234"])
def test_numero_ambiguo_e_recusado(texto):
    with pytest.raises(MetaErro):
        ler_numero(texto)


def test_ler_prazo():
    assert ler_prazo("até 31/12/2026", HOJE) == "2026-12-31"
    assert ler_prazo("31/12", HOJE) == "2026-12-31"
    assert ler_prazo("até 10/01", HOJE) == "2027-01-10"   # já passou neste ano: o próximo
    assert ler_prazo("até 2027", HOJE) == "2027-12-31"
    assert ler_prazo("30/06/27", HOJE) == "2027-06-30"
    with pytest.raises(MetaErro):
        ler_prazo("31/02/2027", HOJE)
    with pytest.raises(MetaErro):
        ler_prazo("semana que vem", HOJE)


def test_num_txt():
    assert num_txt(1500.5) == "1.500,50" and num_txt(12) == "12" and num_txt(Decimal("-3")) == "-3"


# ---------------------------------------------------------------- o caderno
def test_cria_avanca_sem_contar_duas_vezes(cfg):
    c = CadernoMetas(cfg.pasta_estado)
    m = c.criar("Ler livros", 12, "livros", "2026-12-31", "REQ-1", QUANDO)
    assert c.criar("outro nome", 5, "", "", "REQ-1", QUANDO) == m  # mesmo pedido: não cria outra
    c.avancar(m.id, 3, "", "REQ-2", QUANDO)
    c.avancar(m.id, 3, "", "REQ-2", QUANDO)  # repetido: não soma de novo
    m = c.avancar(m.id, Decimal("0.1"), "", "REQ-3", QUANDO)
    m = c.avancar(m.id, Decimal("0.2"), "", "REQ-4", QUANDO)
    assert m.progresso == Decimal("3.30")  # Decimal: nada de 3,3000000004
    assert m.percentual == 27 and not m.atingida
    assert len(c.metas()) == 1


def test_corrigir_com_negativo_sem_ficar_abaixo_de_zero(cfg):
    c = CadernoMetas(cfg.pasta_estado)
    m = c.criar("Correr", 100, "km", "", "REQ-1", QUANDO)
    c.avancar(m.id, 5, "", "REQ-2", QUANDO)
    assert c.avancar(m.id, -2, "lancei errado", "REQ-3", QUANDO).progresso == Decimal("3.00")
    with pytest.raises(MetaErro, match="abaixo de zero"):
        c.avancar(m.id, -10, "", "REQ-4", QUANDO)
    with pytest.raises(MetaErro, match="diferente de zero"):
        c.avancar(m.id, 0, "", "REQ-5", QUANDO)


def test_meta_sem_alvo_so_conclui_e_tudo_tem_volta(cfg):
    c = CadernoMetas(cfg.pasta_estado)
    m = c.criar("Migrar para Ciência de Dados", None, "ignorada", "2027-12-31", "REQ-1", QUANDO)
    assert m.alvo is None and m.unidade == "" and m.percentual is None
    with pytest.raises(MetaErro, match="não tem número"):
        c.avancar(m.id, 1, "", "REQ-2", QUANDO)
    m = c.mudar(m.id, "concluida", "REQ-3", QUANDO)
    assert m.situacao == "concluida" and m.encerrada_em
    assert c.mudar(m.id, "concluida", "REQ-3", QUANDO).situacao == "concluida"  # mesmo pedido: tudo bem
    with pytest.raises(MetaErro, match="já está concluída"):
        c.mudar(m.id, "concluida", "REQ-4", QUANDO)
    m = c.mudar(m.id, "ativa", "REQ-5", QUANDO)
    assert m.situacao == "ativa" and m.encerrada_em == ""
    m = c.mudar(m.id, "arquivada", "REQ-6", QUANDO)
    assert len(c.metas()) == 1 and len(m.mudancas) == 3  # nada é apagado


def test_meta_encerrada_nao_recebe_avanco(cfg):
    c = CadernoMetas(cfg.pasta_estado)
    m = c.criar("Juntar reserva", 5000, "R$", "", "REQ-1", QUANDO)
    c.mudar(m.id, "arquivada", "REQ-2", QUANDO)
    with pytest.raises(MetaErro, match="reabrir"):
        c.avancar(m.id, 100, "", "REQ-3", QUANDO)


def test_criar_recusa_o_que_nao_faz_sentido(cfg):
    c = CadernoMetas(cfg.pasta_estado)
    with pytest.raises(MetaErro):
        c.criar("   ", 10, "", "", "REQ-1", QUANDO)
    with pytest.raises(MetaErro):
        c.criar("x", 0, "", "", "REQ-2", QUANDO)
    with pytest.raises(MetaErro, match="já passou"):
        c.criar("x", 1, "", "2026-11-01", "REQ-3", QUANDO)
    with pytest.raises(MetaErro, match="Não achei"):
        c.avancar(99, 1, "", "REQ-4", QUANDO)
    assert c.metas() == []


def test_atingida_e_linha(cfg):
    c = CadernoMetas(cfg.pasta_estado)
    m = c.criar("Ler livros", 2, "livros", "2026-11-25", "REQ-1", QUANDO)
    m = c.avancar(m.id, 3, "", "REQ-2", QUANDO)
    assert m.atingida and m.percentual == 100
    assert linha_meta(m, HOJE) == "1. Ler livros: 3/2 livros (100%) 🎯 atingida · até 25/11/2026 (falta 1 dia)"
    assert "passou há 2 dias" in linha_meta(m, date(2026, 11, 27))


def test_ativas_pelo_prazo_mais_perto(cfg):
    c = CadernoMetas(cfg.pasta_estado)
    c.criar("sem prazo", None, "", "", "R1", QUANDO)
    c.criar("longe", None, "", "2027-12-31", "R2", QUANDO)
    c.criar("perto", None, "", "2026-12-01", "R3", QUANDO)
    assert [m.titulo for m in c.ativas()] == ["perto", "longe", "sem prazo"]


# ---------------------------------------------------------------- Telegram
def test_entender_nova():
    assert entender_nova("Ler livros | 12 livros | até 31/12/2026", HOJE) == {
        "titulo": "Ler livros", "alvo": 12.0, "unidade": "livros", "prazo": "2026-12-31"}
    assert entender_nova("Juntar reserva | R$ 5.000", HOJE) == {
        "titulo": "Juntar reserva", "alvo": 5000.0, "unidade": "R$", "prazo": ""}
    assert entender_nova("Migrar para Ciência de Dados | até 2027", HOJE)["alvo"] is None
    assert entender_nova("Correr | até 30/06 | 100 km", HOJE)["unidade"] == "km"  # qualquer ordem
    for ruim in ["", "x | banana", "x | 1 | 2", "x | 0 km", "x | até 31/12 | até 2027"]:
        with pytest.raises(MetaErro):
            entender_nova(ruim, HOJE)


def test_comandos(motor):
    d = motor.roteador.decidir("/meta nova Ler livros | 12 livros | até 31/12")
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.META_CRIAR and d.payload["alvo"] == 12.0
    assert isinstance(motor.roteador.decidir("/meta nova Ler | banana"), Responder)
    assert "Nenhuma meta ativa" in motor.roteador.decidir("/metas").texto
    assert "Nenhuma meta ativa" in motor.roteador.decidir("/meta").texto
    assert "Não achei a meta nº 7" in motor.roteador.decidir("/meta 7 +1").texto
    _rodar(motor, TaskType.META_CRIAR, {"titulo": "Ler livros", "alvo": 12, "unidade": "livros"})
    d = motor.roteador.decidir("/meta 1 +3 terminei o capítulo")
    assert d.task_type is TaskType.META_AVANCAR and d.payload == {"id": 1, "valor": 3.0, "nota": "terminei o capítulo"}
    assert motor.roteador.decidir("/meta 1 -1").payload["valor"] == -1.0
    assert motor.roteador.decidir("/meta 1 feita").payload == {"id": 1, "situacao": "concluida"}
    assert motor.roteador.decidir("/meta 1 arquivar").payload == {"id": 1, "situacao": "arquivada"}
    assert motor.roteador.decidir("/meta 1 reabrir").payload == {"id": 1, "situacao": "ativa"}
    assert isinstance(motor.roteador.decidir("/meta 1 banana"), Responder)
    assert "Somar: /meta 1 +1" in motor.roteador.decidir("/meta 1").texto


def test_frase_solta_com_meta_nao_vira_meta(motor):
    d = motor.roteador.decidir("adiciona tarefa bater a meta do mês")
    assert getattr(d, "task_type", None) not in (TaskType.META_CRIAR, TaskType.META_AVANCAR, TaskType.META_MUDAR)


def test_pelo_motor_com_prova(motor):
    r = _rodar(motor, TaskType.META_CRIAR, {"titulo": "Ler livros", "alvo": 12, "unidade": "livros",
                                            "prazo": "2026-12-31"})
    assert r.status is Status.COMPLETED and r.evidence.verified, r.error
    assert "🎯 Meta criada: 1. Ler livros: 0/12 livros (0%)" in r.result["message"]
    r = _rodar(motor, TaskType.META_AVANCAR, {"id": 1, "valor": 12, "nota": "fechei o ano"})
    assert r.status is Status.COMPLETED and r.evidence.verified, r.error
    assert "Meta atingida" in r.result["message"]
    r = _rodar(motor, TaskType.META_MUDAR, {"id": 1, "situacao": "concluida"})
    assert r.status is Status.COMPLETED and r.evidence.verified and "Parabéns" in r.result["message"]
    resumo = motor.roteador.decidir("/metas").texto
    assert "Nenhuma meta ativa (1 concluída)" in resumo
    r = _rodar(motor, TaskType.META_AVANCAR, {"id": 1, "valor": 1})
    assert r.status is Status.FAILED and "reabrir" in r.error.message


def test_segredo_nao_entra(motor):
    r = _rodar(motor, TaskType.META_CRIAR, {"titulo": "trocar a senha do banco"})
    assert r.status is Status.FAILED and "segredo" in r.error.message
    assert CadernoMetas(motor.cfg.pasta_estado).metas() == []


@pytest.mark.parametrize("tipo,payload", [
    (TaskType.META_CRIAR, {"titulo": ""}), (TaskType.META_CRIAR, {"titulo": "x", "alvo": -1}),
    (TaskType.META_CRIAR, {"titulo": "x", "prazo": "amanhã"}), (TaskType.META_CRIAR, {"titulo": "x", "extra": 1}),
    (TaskType.META_AVANCAR, {"id": 1}), (TaskType.META_MUDAR, {"id": 1, "situacao": "apagada"}),
])
def test_payload_fechado(motor, tipo, payload):
    assert _rodar(motor, tipo, payload).status is Status.FAILED


# ---------------------------------------------------------------- app (porta)
@pytest.fixture
def cliente(cfg, motor, monkeypatch):
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    monkeypatch.setattr(mod_porta, "agora", lambda fuso: motor.relogio())

    def girar(estado, rid, ate_s):
        for _ in range(8):
            motor.orquestrador.ciclo()
        return estado.carregar(rid)

    monkeypatch.setattr(mod_porta, "esperar_fim", girar)
    return TestClient(mod_porta.criar_app(cfg, 8766, SENHA), base_url="http://127.0.0.1:8766")


def _h(**extra):
    return {"Authorization": f"Bearer {SENHA}", **extra}


def test_app_cria_avanca_conclui_e_le(cliente, motor):
    r = cliente.post("/metas", headers=_h(), json={"titulo": "Ler livros", "alvo": 12, "unidade": "livros",
                                                   "prazo": "2026-12-31", "chave": "gesto-0001"})
    assert r.status_code == 200 and r.json()["ok"], r.text
    assert motor.estado.carregar(r.json()["pedido"]).from_ == "app"
    a = cliente.post("/metas/1/avancar", headers=_h(), json={"valor": 3, "nota": "bom ritmo", "chave": "gesto-0002"})
    assert a.json()["ok"], a.text
    # o mesmo gesto de novo (clique duplo, reenvio): não soma outra vez
    cliente.post("/metas/1/avancar", headers=_h(), json={"valor": 3, "nota": "bom ritmo", "chave": "gesto-0002"})
    lido = cliente.get("/metas", headers=_h()).json()
    m = lido["metas"][0]
    assert lido["hoje"] == "2026-11-24"
    assert m["progresso"] == 3.0 and m["percentual"] == 25 and m["dias_restantes"] == 37
    assert m["avancos"] == [{"quando": m["avancos"][0]["quando"], "valor": 3.0, "nota": "bom ritmo"}]
    assert "req" not in m
    c = cliente.post("/metas/1/situacao", headers=_h(), json={"situacao": "concluida", "chave": "gesto-0003"})
    assert c.json()["ok"]
    assert cliente.get("/metas", headers=_h()).json()["metas"][0]["situacao"] == "concluida"


def test_app_recusas_com_a_frase_certa(cliente, motor):
    assert cliente.post("/metas/9/avancar", headers=_h(), json={"valor": 1, "chave": "gesto-0001"}).status_code == 404
    _rodar(motor, TaskType.META_CRIAR, {"titulo": "Migrar para Ciência de Dados"})
    r = cliente.post("/metas/1/avancar", headers=_h(), json={"valor": 1, "chave": "gesto-0002"})
    assert r.status_code == 409 and "não tem número" in r.json()["detail"]
    r = cliente.post("/metas/1/situacao", headers=_h(), json={"situacao": "ativa", "chave": "gesto-0003"})
    assert r.status_code == 409
    _rodar(motor, TaskType.META_CRIAR, {"titulo": "Correr", "alvo": 10})
    assert cliente.post("/metas/2/avancar", headers=_h(), json={"valor": 0, "chave": "gesto-0004"}).status_code == 409
    _rodar(motor, TaskType.META_MUDAR, {"id": 2, "situacao": "arquivada"})
    r = cliente.post("/metas/2/avancar", headers=_h(), json={"valor": 1, "chave": "gesto-0005"})
    assert r.status_code == 409 and "Reabra" in r.json()["detail"]


def test_app_metas_pede_senha_json_e_corpo_fechado(cliente):
    assert cliente.get("/metas").status_code == 401
    assert cliente.post("/metas", json={"titulo": "x", "chave": "gesto-0001"}).status_code == 401
    assert cliente.post("/metas", headers=_h(), json={"titulo": "x", "chave": "gesto-0001",
                                                      "task_type": "pc_executar"}).status_code == 422
    assert cliente.post("/metas", headers=_h(), json={"titulo": "x", "alvo": 0, "chave": "gesto-0001"}).status_code == 422
    assert cliente.post("/metas/1/situacao", headers=_h(),
                        json={"situacao": "apagada", "chave": "gesto-0001"}).status_code == 422
    r = cliente.post("/metas", headers=_h(**{"Content-Type": "text/plain"}),
                     content='{"titulo": "x", "chave": "gesto-0001"}')
    assert r.status_code in (415, 422)


def test_app_metas_com_motor_desligado_nao_cria_pedido(cfg, cliente, monkeypatch):
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": False, "batida_ha_s": None})
    assert cliente.post("/metas", headers=_h(), json={"titulo": "x", "chave": "gesto-0001"}).status_code == 503
    assert not list((cfg.pasta_estado / "requests").glob("REQ-*.json"))


def test_metas_desligadas_no_config_a_porta_recusa(tmp_path):
    from app.config import carregar_config
    cfg = carregar_config(arquivo=tmp_path / "nao_existe.toml",
                          sobrescrever={"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"),
                                        "modulos_desligados": ["metas"]})
    c = TestClient(mod_porta.criar_app(cfg, 8766, SENHA), base_url="http://127.0.0.1:8766")
    r = c.get("/metas", headers=_h())
    assert r.status_code == 404 and "desligadas" in r.json()["detail"]
    assert c.post("/metas", headers=_h(), json={"titulo": "x", "chave": "gesto-0001"}).status_code == 404
