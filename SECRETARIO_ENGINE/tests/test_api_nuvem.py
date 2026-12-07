"""F3 Tarefa 3: API da nuvem — mensagens, pedidos, aprovações, atividades."""
from app.core.contracts import Status
from tests.armazens import A, B, E2
from tests.nuvem_api import HA, HB, nuvem  # noqa: F401


def test_vivo_sem_login(nuvem):
    r = nuvem.cli.get("/vivo")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_eu(nuvem):
    assert nuvem.cli.get("/v1/eu", headers=HA).json() == {"usuario_id": A, "espaco_pessoal":
                                                          nuvem.falso.tabela("membros")[0]["espaco"], "admin": True}
    assert nuvem.cli.get("/v1/eu", headers=HB).json()["admin"] is False


def test_sem_login_401(nuvem):
    r = nuvem.cli.get("/v1/pedidos")
    assert r.status_code == 401 and r.json()["codigo"] == "sem_login"


def test_token_vencido_401(nuvem):
    r = nuvem.cli.get("/v1/pedidos", headers={"Authorization": "Bearer velho"})
    assert r.status_code == 401 and r.json()["codigo"] == "login_vencido"


def test_login_fora_503(nuvem):
    nuvem.login.fora = True
    r = nuvem.cli.get("/v1/pedidos", headers=HA)
    assert r.status_code == 503 and r.json()["codigo"] == "login_indisponivel"


def test_mensagem_cria_pedido_do_dono(nuvem):
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA)
    assert r.status_code == 202
    req = nuvem.arm.estado.carregar(r.json()["request_id"])
    assert (req.context.dono, req.from_, req.task_type.value) == (A, "app_nuvem", "conversa_nuvem")


def test_dono_no_corpo_recusado(nuvem):
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "oi", "dono": B}, headers=HA)
    assert r.status_code == 400 and r.json()["codigo"] == "entrada_invalida"
    assert nuvem.falso.tabela("pedidos") == []


def test_texto_vazio_400(nuvem):
    assert nuvem.cli.post("/v1/mensagens", json={"texto": ""}, headers=HA).status_code == 400


def test_pedido_de_outro_e_404(nuvem):
    rid = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HB).json()["request_id"]
    r = nuvem.cli.get(f"/v1/pedidos/{rid}", headers=HA)
    assert r.status_code == 404 and r.json()["codigo"] == "nao_existe"
    assert nuvem.cli.get("/v1/pedidos/REQ-20261204-9999", headers=HA).json() == r.json()


def test_mesma_idempotency_key_nao_duplica(nuvem):
    h = {**HA, "Idempotency-Key": "6f1c5e0a-aaaa-4bbb-8ccc-000000000001"}
    r1 = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=h).json()
    r2 = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=h).json()
    assert r1 == r2 and len(nuvem.falso.tabela("pedidos")) == 1


def test_listar_meus_pedidos_e_detalhe(nuvem):
    rid = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA).json()["request_id"]
    nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HB)
    nuvem.girar()
    lista = nuvem.cli.get("/v1/pedidos", headers=HA).json()
    assert [p["request_id"] for p in lista] == [rid] and lista[0]["status"] == "completed"
    det = nuvem.cli.get(f"/v1/pedidos/{rid}", headers=HA).json()
    assert det["resultado"] and det["historico"][-1]["para"] == "completed"
    assert nuvem.cli.get("/v1/pedidos?status=queued", headers=HA).json() == []


def _p2_esperando(nuvem):
    est = nuvem.arm.estado
    req = est.criar("test_approval", {"texto": "x"}, "app_nuvem", nuvem.relogio(), dono=A,
                    espaco=nuvem.falso.tabela("membros")[0]["espaco"])
    nuvem.girar()
    req = est.carregar(req.request_id)
    assert req.status is Status.AWAITING_APPROVAL
    return req.request_id


def test_aprovar(nuvem):
    rid = _p2_esperando(nuvem)
    resumo = nuvem.cli.get("/v1/pedidos", headers=HA).json()[0]
    assert resumo["precisa_ok"] is True and resumo["motivo_ok"]
    r = nuvem.cli.post(f"/v1/pedidos/{rid}/aprovar", json={}, headers=HA)
    assert r.status_code == 200
    nuvem.girar()
    assert nuvem.arm.estado.carregar(rid).status is Status.COMPLETED
    assert nuvem.falso.tabela("registro_auditoria")[-1]["acao"] == "aprovou"


def test_recusar(nuvem):
    rid = _p2_esperando(nuvem)
    assert nuvem.cli.post(f"/v1/pedidos/{rid}/recusar", json={"motivo": "não"}, headers=HA).status_code == 200
    nuvem.girar()
    assert nuvem.arm.estado.carregar(rid).status is Status.FAILED


def test_aprovar_pedido_de_outro_404(nuvem):
    rid = _p2_esperando(nuvem)
    assert nuvem.cli.post(f"/v1/pedidos/{rid}/aprovar", json={}, headers=HB).status_code == 404


def test_aprovar_quem_nao_espera_ok_409(nuvem):
    rid = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA).json()["request_id"]
    r = nuvem.cli.post(f"/v1/pedidos/{rid}/aprovar", json={}, headers=HA)
    assert r.status_code == 409 and r.json()["codigo"] == "ja_decidido"


def test_atividades_so_minhas_e_paginadas(nuvem):
    for _ in range(3):
        nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA)
    nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HB)
    nuvem.girar(8)
    todas = nuvem.cli.get("/v1/atividades", headers=HA).json()
    assert len(todas) == 3 and all(a["situacao"] == "ok" for a in todas)
    pag = nuvem.cli.get("/v1/atividades?limite=2", headers=HA).json()
    resto = nuvem.cli.get(f"/v1/atividades?limite=2&antes_de_id={pag[-1]['id']}", headers=HA).json()
    assert len(pag) == 2 and len(resto) == 1
    det = nuvem.cli.get(f"/v1/atividades/{todas[0]['id']}/detalhes", headers=HA)
    assert det.status_code == 200 and "detalhes" in det.json()
    assert nuvem.cli.get(f"/v1/atividades/{todas[0]['id']}/detalhes", headers=HB).status_code == 404


def test_rotas_reservadas_respondem_501(nuvem):
    for rota in ("/v1/rotinas", "/v1/integracoes/google/conectar"):
        r = nuvem.cli.post(rota, json={}, headers=HA)
        assert r.status_code == 501 and r.json()["codigo"] == "ainda_nao", rota


def test_31_pedidos_no_minuto_429(nuvem):
    for _ in range(30):
        assert nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA).status_code == 202
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA)
    assert r.status_code == 429 and r.json()["codigo"] == "devagar"
    assert nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HB).status_code == 202
    nuvem.relogio.andar(seconds=61)
    assert nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HA).status_code == 202


def test_banco_fora_503_sem_rastro(nuvem):
    nuvem.cli.get("/v1/eu", headers=HA)  # espaço já em cache
    nuvem.falso.fora_do_ar = True
    r = nuvem.cli.get("/v1/pedidos", headers=HA)
    assert r.status_code == 503 and r.json()["codigo"] == "banco_indisponivel" and "Traceback" not in r.text


def test_usuario_sem_espaco_503_claro(nuvem):
    nuvem.falso.tabelas["membros"] = [m for m in nuvem.falso.tabela("membros") if m["usuario"] != B]
    r = nuvem.cli.post("/v1/mensagens", json={"texto": "oi"}, headers=HB)
    assert r.status_code == 503 and "espaço" in r.json()["erro"]


def test_aprovar_quem_tem_espaco_de_outro_nao_vaza(nuvem):
    assert E2 not in nuvem.cli.get("/v1/eu", headers=HA).text
