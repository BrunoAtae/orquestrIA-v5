"""scripts/painel_nuvem.py: o painel do PC (Conversa + Aprovações + Saúde) contra o servidor montado igual ao Railway."""
import importlib.util
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.contracts import Status
from app.maestro.entregas import EntregasMemoria
from app.servidor_nuvem import montar_nuvem
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.nuvem_api import ENV, LoginFalso, Relogio, cfg_nuvem, semear_espacos
from tests.test_juncao_frente_b import _gateway
from tests.test_maestro_equipe_fluxo import Roteiro, parte

CAMINHO = Path(__file__).resolve().parents[2] / "scripts" / "painel_nuvem.py"
spec = importlib.util.spec_from_file_location("painel_nuvem", CAMINHO)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

SERV, SUPA = "https://orq.up.railway.app", "https://abc.supabase.co"


class Mundo:
    """Servidor da nuvem de verdade (TestClient) + Supabase de login de mentira + o painel rodando de verdade."""

    def __init__(self, tmp_path):
        rel = Relogio()
        falso = PostgrestFalso(agora=rel)
        semear_espacos(falso)
        self.roteiro = Roteiro({"resumo": "Checklist da loja", "partes": [parte(0)]})
        cfg = cfg_nuvem(tmp_path, modulos_desligados=[c for c in cfg_nuvem(tmp_path).modulos_desligados
                                                      if c != "maestro"])
        self.motor, app, self.laco = montar_nuvem(cfg, env=ENV, transporte=falso, login=LoginFalso(), relogio=rel,
                                                  gateway=_gateway(rel, self.roteiro))
        next(m for m in self.motor.modulos if m.nome == "maestro").equipe.entregas = EntregasMemoria()
        self.cli = TestClient(app)
        self.vistos, self.supa = [], []
        self.passe_atual = "tok-a"
        self.agora = 1000.0
        self.conta = mod.Conta(tmp_path / "painel.json", pedir=self.pedir, relogio=lambda: self.agora)
        self.http, self.chave = mod.criar_servidor(self.conta, mod.Historico(tmp_path / "conversa.json"), porta=0)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.porta = self.http.server_address[1]

    def pedir(self, metodo, url, cab, corpo):
        if url.startswith(SUPA):
            dados = json.loads(corpo)
            self.supa.append((url.split("grant_type=")[1], dados))
            if dados.get("password") == "errada":
                return 400, b'{"error":"invalid_grant","error_description":"Invalid login credentials"}'
            return 200, json.dumps({"access_token": self.passe_atual, "refresh_token": "renovar-1",
                                    "expires_in": 3600}).encode()
        self.vistos.append((metodo, url.removeprefix(SERV)))
        r = self.cli.request(metodo, url.removeprefix(SERV), headers=cab, content=corpo)
        return r.status_code, r.content

    def local(self, caminho, corpo=None, chave=None, host=None):
        cab = {"X-Chave": self.chave if chave is None else chave, "Content-Type": "application/json"}
        if host:
            cab["Host"] = host
        req = urllib.request.Request(f"http://127.0.0.1:{self.porta}{caminho}", method="POST" if corpo is not None else "GET",
                                     headers=cab, data=json.dumps(corpo).encode() if corpo is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read() or b"null") if "json" in r.headers["Content-Type"] else r.read()
        except urllib.error.HTTPError as e:
            return e.code, None

    def entrar(self, senha="certa"):
        return self.local("/local/entrar", {"servidor": SERV + "/vivo", "supabase": SUPA + "/rest/v1/",
                                            "chave_publica": "publica", "email": "eu@x.com", "senha": senha})

    def api(self, metodo, caminho, corpo=None):
        return self.local("/local/api", {"metodo": metodo, "caminho": caminho, "corpo": corpo or {}})[1]

    def girar(self, n=10):
        for _ in range(n):
            self.laco.volta()


@pytest.fixture
def mundo(tmp_path):
    m = Mundo(tmp_path)
    yield m
    m.http.shutdown()
    m.http.server_close()


def test_pagina_e_trava_da_chave(mundo):
    st, html = mundo.local("/")
    assert st == 200 and b"Aprova" in html
    assert mundo.local("/local/estado", chave="errada")[0] == 403
    assert mundo.local("/local/estado", host="ataque.com")[0] == 403        # página de fora apontando para cá
    assert mundo.local("/", host="ataque.com")[0] == 403


def test_entrada_guarda_sessao_sem_senha_e_abre_direto_depois(mundo, tmp_path):
    st, r = mundo.entrar(senha="errada")
    assert "E-mail ou senha errados" in r["erro"] and r["precisa_entrar"]
    st, r = mundo.entrar()
    assert r["logado"] is True and r["servidor"] == SERV and r["supabase"] == SUPA
    salvo = (tmp_path / "painel.json").read_text(encoding="utf-8")
    assert "certa" not in salvo and "renovar-1" in salvo
    # abrindo o painel de novo (outra Conta, mesmo arquivo): já entra sem perguntar nada
    nova = mod.Conta(tmp_path / "painel.json", pedir=mundo.pedir, relogio=lambda: mundo.agora)
    assert nova.publico()["logado"] is True and nova.passe() == "tok-a"


def test_conversa_e_caminho_fora_da_lista(mundo):
    mundo.entrar()
    r = mundo.api("POST", "/v1/mensagens", {"texto": "comprar leite e pão"})
    assert r["status"] == 202
    rid = r["dados"]["request_id"]
    mundo.girar()
    p = mundo.api("GET", f"/v1/pedidos/{rid}")["dados"]
    assert p["status"] == Status.COMPLETED.value and "leite" in p["resultado"].lower()
    assert mundo.api("GET", "/v1/admin/config")["status"] == 403         # fora da lista: nem sai do PC
    assert mundo.api("POST", "/v1/pcs")["status"] == 403
    assert ("GET", "/v1/admin/config") not in mundo.vistos


def test_maestro_aparece_em_aprovacoes_e_aprova_pelo_painel(mundo):
    mundo.entrar()
    assert mundo.api("POST", "/v1/mensagens", {"texto": "/maestro monte o checklist da loja"})["status"] == 202
    mundo.girar()
    esperando = mundo.api("GET", "/v1/pedidos?status=awaiting_approval&limite=50")["dados"]
    assert len(esperando) == 1 and esperando[0]["tipo"] == "maestro_executar"
    rid = esperando[0]["request_id"]
    det = mundo.api("GET", f"/v1/pedidos/{rid}")["dados"]
    assert det["plano"]["resumo"] == "Checklist da loja" and isinstance(det["cota"]["custo_pct"], int)
    assert mundo.api("POST", f"/v1/pedidos/{rid}/aprovar")["status"] == 200
    mundo.girar(12)
    assert mundo.api("GET", f"/v1/pedidos/{rid}")["dados"]["status"] == Status.COMPLETED.value
    entregas = mundo.api("GET", f"/v1/pedidos/{rid}/entregas")["dados"]
    assert [e["nome"] for e in entregas] == ["p0.md"]
    assert mundo.api("GET", "/v1/pedidos?status=awaiting_approval")["dados"] == []


def test_passe_vencido_renova_sozinho(mundo):
    mundo.entrar()
    mundo.agora += 4000                                  # passou 1 h: renova antes de pedir
    assert mundo.api("GET", "/v1/eu")["status"] == 200
    assert mundo.supa[-1] == ("refresh_token", {"refresh_token": "renovar-1"})
    mundo.passe_atual = "tok-a"
    mundo.conta.dados["access_token"] = "tok-velho"      # o servidor recusa (login_vencido): renova e tenta 1 vez
    assert mundo.api("GET", "/v1/eu")["status"] == 200
    assert mundo.conta.dados["access_token"] == "tok-a"


def test_sair_apaga_a_sessao(mundo, tmp_path):
    mundo.entrar()
    st, r = mundo.local("/local/sair", {})
    assert r["logado"] is False and "renovar-1" not in (tmp_path / "painel.json").read_text(encoding="utf-8")
    st, r = mundo.local("/local/api", {"metodo": "GET", "caminho": "/v1/eu"})
    assert r["precisa_entrar"] is True


def test_saude_e_historico(mundo):
    mundo.entrar()
    s = mundo.api("GET", "/v1/admin/saude")
    assert s["status"] == 200 and s["dados"]["gateway"] is True
    mundo.local("/local/historico", {"itens": [{"de": "eu", "texto": "oi"}, "lixo"]})
    assert mundo.local("/local/historico")[1] == [{"de": "eu", "texto": "oi"}]
