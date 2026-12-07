"""Modo demo de ponta a ponta, em processo: o MESMO roteiro guiado do `./demo.sh roteiro`, contra o servidor de
verdade montado pelo `montar_demo` (API v1 + motor + módulos da nuvem), com o Supabase falso em memória no lugar do
PostgREST e o motor girando na mesma thread (sem docker, sem rede, sem relógio real).

O CI ainda roda o roteiro contra o docker compose de verdade (job "modo-demo"); este teste pega a regressão antes.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.config import carregar_config
from app.demo.dados import semear
from app.demo.login import ALEX, RENATA
from app.demo.passe import MINIMO_SEGREDO
from app.demo.roteiro import Cliente, Roteiro
from app.demo.servidor import ARQUIVO_CONFIG, montar_demo
from app.demo.transporte import TransporteDemo
from tests.fakes.postgrest_falso import PostgrestFalso

SP = ZoneInfo("America/Sao_Paulo")
ENV = {"ORQUESTRIA_DEMO_JWT": "d" * MINIMO_SEGREDO, "ORQUESTRIA_DEMO_POSTGREST": "http://postgrest:3000"}


class Relogio:
    def __init__(self):
        self.agora = datetime(2026, 12, 4, 8, 0, tzinfo=SP)   # antes da reunião das 9h dos dados de exemplo

    def __call__(self):
        return self.agora


class ClienteEmProcesso(Cliente):
    """O Cliente do roteiro, mas falando com o TestClient; depois de cada chamada o motor gira até ficar ocioso."""

    def __init__(self, tc: TestClient, laco):
        super().__init__("http://demo.teste", espera_s=0.0)
        self.tc = tc
        self.laco = laco

    def girar(self) -> None:
        for _ in range(200):
            if not self.laco.volta():
                return
        raise AssertionError("o motor não ficou ocioso em 200 voltas")

    def pedir(self, metodo, caminho, passe=ALEX.passe, corpo=None, cabecalhos=None):
        cab = dict(cabecalhos or {})
        if passe:
            cab["Authorization"] = f"Bearer {passe}"
        r = self.tc.request(metodo, caminho, headers=cab, json=corpo)
        self.girar()
        return r.status_code, (r.json() if r.content else None)


@pytest.fixture
def demo(tmp_path):
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    cabecalhos = []

    def postgrest_local(metodo, url, cab, corpo):   # o PostgREST "na raiz": devolve o prefixo que o falso espera
        cabecalhos.append(cab)
        return falso(metodo, url.replace("://postgrest:3000/", "://postgrest:3000/rest/v1/", 1), cab, corpo)

    transporte = TransporteDemo(ENV["ORQUESTRIA_DEMO_POSTGREST"], interno=postgrest_local)
    cfg = carregar_config(ARQUIVO_CONFIG, sobrescrever={"vault": str(tmp_path / "vault"),
                                                        "pasta_privada": str(tmp_path / "privada")})
    motor, app, laco = montar_demo(ENV, cfg=cfg, transporte=transporte, relogio=rel)
    criados = semear(app.state.ctx.armazem, rel, SP)

    class D:
        pass

    d = D()
    d.motor, d.app, d.laco, d.falso, d.criados, d.rel = motor, app, laco, falso, criados, rel
    d.transporte, d.cabecalhos = transporte, cabecalhos
    d.tc = TestClient(app)
    d.cliente = ClienteEmProcesso(d.tc, laco)
    d.cliente.girar()
    return d


def test_semear_cria_os_exemplos_e_o_p2_para_no_freio(demo):
    estados = {r.request_id: demo.motor.estado.carregar(r.request_id) for r in demo.criados}
    p2 = [r for r in estados.values() if r.task_type == "test_approval"]
    assert len(p2) == 1 and p2[0].status.value == "awaiting_approval"
    assert all(r.status.value == "completed" for r in estados.values() if r.task_type != "test_approval")
    assert {r.context.dono for r in estados.values()} == {ALEX.usuario_id, RENATA.usuario_id}


def test_semear_de_novo_nao_duplica(demo):
    de_novo = semear(demo.app.state.ctx.armazem, demo.rel, SP)
    assert [r.request_id for r in de_novo] == [r.request_id for r in demo.criados]
    assert len(demo.falso.tabela("pedidos")) == len(demo.criados)


def test_rotas_do_painel_sem_login(demo):
    r = demo.tc.get("/demo")
    assert r.status_code == 200 and "modo demo" in r.text
    info = demo.tc.get("/demo/info").json()
    assert info["modo"] == "demo" and [p["passe"] for p in info["pessoas"]] == ["demo-alex", "demo-renata"]
    assert demo.app.state.demo is True


def test_google_aparece_conectado_com_a_conta_de_exemplo(demo):
    r = demo.tc.get("/v1/integracoes", headers={"Authorization": "Bearer demo-alex"})
    assert r.status_code == 200
    assert "conta de exemplo" in r.text


def test_roteiro_guiado_inteiro_passa(demo):
    saida = []
    roteiro = Roteiro(demo.cliente, escrever=saida.append, dormir=lambda _s: demo.cliente.girar())
    assert roteiro.rodar() == 0
    assert roteiro.conferidas >= 17
    texto = "\n".join(saida)
    for passo in ("P0", "P1", "Contrato de evidência", "P2", "Quarentena", "Isolamento", "Idempotência"):
        assert passo in texto


def test_nada_tentou_sair_da_maquina_e_o_banco_ve_o_passe_de_servico(demo):
    import base64
    import json
    Roteiro(demo.cliente, escrever=lambda _t: None, dormir=lambda _s: None).rodar()
    assert demo.transporte.recusados == [] and demo.laco.erros == 0
    passes = {c.get("Authorization", "") for c in demo.cabecalhos}
    assert len(passes) == 1
    corpo = passes.pop().removeprefix("Bearer ").split(".")[1]
    assert json.loads(base64.urlsafe_b64decode(corpo + "=" * (-len(corpo) % 4)))["role"] == "service_role"
