"""Etapa 4 (27/11/2026): painel local só de leitura. Protegido contra sites de fora (Host, Origin, Sec-Fetch-Site,
senha no cabeçalho) e sem nenhum caminho que altere dados."""
import http.client
import json
import threading

import pytest

from app.core.contracts import Status
from app.painel import servidor
from app.painel.servidor import PASTA_PAGINA, arquivo_senha, coletar, criar_servidor

SENHA = "s" * 43


@pytest.fixture
def com_pedidos(motor, cfg):
    eco = motor.estado.criar("test_echo", {"texto": "<script>alert(1)</script>"}, origem="cli", quando=motor.relogio())
    espera = motor.estado.criar("test_approval", {"texto": "aprovar isto"}, origem="agendador", quando=motor.relogio())
    for _ in range(4):
        motor.orquestrador.ciclo()
    assert motor.estado.carregar(espera.request_id).status is Status.AWAITING_APPROVAL
    return motor, eco, espera


@pytest.fixture
def painel(cfg, com_pedidos):
    srv = criar_servidor(cfg, porta=0, senha=SENHA)
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def pedir(porta, metodo="GET", caminho="/api/estado", host=None, senha=SENHA, **cab):
    c = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
    h = {"Host": host or f"127.0.0.1:{porta}"}
    if senha:
        h["Authorization"] = f"Bearer {senha}"
    h.update({k.replace("_", "-"): v for k, v in cab.items()})
    c.request(metodo, caminho, headers=h)
    r = c.getresponse()
    corpo = r.read()
    c.close()
    return r, corpo


# ---------------------------------------------------------------- dados
def test_coleta_mostra_o_que_espera_voce_com_o_motivo(cfg, com_pedidos):
    _, eco, espera = com_pedidos
    d = coletar(cfg)
    [e] = d["esperando"]
    assert e["id"] == espera.request_id and e["motivo"] and e["resumo"] == "aprovar isto"
    assert any(r["id"] == eco.request_id and r["status"] == "completed" for r in d["recentes"])
    assert set(d) >= {"motor", "contagem", "esperando", "andamento", "recentes", "porteiro", "anomalias"}


def test_coleta_nao_escreve_no_estado_nem_mexe_na_trava(cfg, com_pedidos, monkeypatch):
    from app.lifecycle import TravaInstancia

    def nao_pode(*a, **k):
        raise AssertionError("o painel não pode mexer na trava do motor")
    monkeypatch.setattr(TravaInstancia, "adquirir", nao_pode)
    antes = {p: p.stat().st_mtime_ns for p in cfg.pasta_estado.rglob("*") if p.is_file()}
    coletar(cfg)
    depois = {p: p.stat().st_mtime_ns for p in cfg.pasta_estado.rglob("*") if p.is_file()}
    assert antes == depois


def test_coleta_traz_o_que_o_porteiro_barrou(cfg, com_pedidos):
    pasta = cfg.pasta_trabalho / "pc"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "REQ-20261127-0009.porteiro.jsonl").write_text(
        json.dumps({"quando": "2026-11-27T13:00:00", "decisao": "liberado", "motivo": None, "alvo": "ls"}) + "\n"
        + json.dumps({"quando": "2026-11-27T13:01:00", "decisao": "barrado", "motivo": "apagar é só pelo Secretário",
                      "alvo": "rm x"}) + "\n", encoding="utf-8")
    [b] = coletar(cfg)["porteiro"]
    assert b["pedido"] == "REQ-20261127-0009" and b["alvo"] == "rm x"


def test_motor_sem_sinal_de_vida_aparece_parado(cfg, com_pedidos):
    assert coletar(cfg)["motor"]["vivo"] is False  # nos testes o motor não grava batida


# ---------------------------------------------------------------- HTTP: o que pode
def test_pagina_e_dados_com_senha(painel):
    r, corpo = pedir(painel, caminho="/", senha=None)
    assert r.status == 200 and b"Painel do Maestro" in corpo
    assert "default-src 'none'" in r.getheader("Content-Security-Policy")
    assert r.getheader("X-Frame-Options") == "DENY" and r.getheader("Access-Control-Allow-Origin") is None
    r, corpo = pedir(painel, host=f"localhost:{painel}")
    assert r.status == 200 and "esperando" in json.loads(corpo)
    assert r.getheader("Cache-Control") == "no-store"
    r, _ = pedir(painel, Origin=f"http://127.0.0.1:{painel}", Sec_Fetch_Site="same-origin")
    assert r.status == 200
    for arq in ("/painel.js", "/painel.css"):
        assert pedir(painel, caminho=arq, senha=None)[0].status == 200


def test_escuta_so_neste_computador(cfg):
    srv = criar_servidor(cfg, porta=0, senha=SENHA)
    try:
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()


# ---------------------------------------------------------------- HTTP: o que não pode
def test_sem_senha_ou_senha_errada(painel):
    assert pedir(painel, senha=None)[0].status == 401
    assert pedir(painel, senha="x" * 43)[0].status == 401
    assert pedir(painel, senha=SENHA[:-1])[0].status == 401


@pytest.mark.parametrize("host", ["evil.example:{p}", "127.0.0.1.evil.example:{p}", "127.0.0.1", "localhost",
                                  "127.0.0.1:1", "[::1]:{p}", "0.0.0.0:{p}"])
def test_dns_rebinding_e_host_estranho_sao_recusados(painel, host):
    r, _ = pedir(painel, host=host.format(p=painel))  # mesmo com a senha certa
    assert r.status == 403


@pytest.mark.parametrize("cab", [{"Origin": "http://evil.example"}, {"Origin": "null"},
                                 {"Origin": "http://127.0.0.1:1"}, {"Sec_Fetch_Site": "cross-site"}])
def test_pedido_de_outro_site_e_recusado(painel, cab):
    assert pedir(painel, **cab)[0].status == 403
    assert pedir(painel, caminho="/", senha=None, **cab)[0].status == 403


@pytest.mark.parametrize("metodo", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"])
def test_nada_altera_dados(painel, metodo):
    r, _ = pedir(painel, metodo=metodo)
    assert r.status == 405 and r.getheader("Access-Control-Allow-Origin") is None


@pytest.mark.parametrize("caminho", ["/../config.json", "/pagina/../servidor.py", "/api/aprovar", "/painel.js/../x"])
def test_caminhos_desconhecidos(painel, caminho):
    assert pedir(painel, caminho=caminho)[0].status == 404


def test_senha_nova_a_cada_vez_que_liga(cfg):
    s1 = servidor.nova_senha(cfg)
    s2 = servidor.nova_senha(cfg)
    assert s1 != s2 and len(s1) >= 40 and arquivo_senha(cfg).read_text(encoding="ascii") == s2
    assert str(cfg.pasta_privada) in str(arquivo_senha(cfg))  # fora do Vault e do Git


# ---------------------------------------------------------------- página
def test_pagina_nunca_interpreta_texto_como_html():
    js = (PASTA_PAGINA / "painel.js").read_text(encoding="utf-8")
    for proibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert proibido not in js
    html = (PASTA_PAGINA / "index.html").read_text(encoding="utf-8")
    assert "<script>" not in html.replace('<script src="/painel.js"></script>', "")  # nada de script embutido
    assert "http" not in html  # nada carregado de fora
