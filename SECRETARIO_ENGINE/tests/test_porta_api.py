"""P-56, Fase 0 (02/12/2026): porta do motor (FastAPI). Só leitura, só deste PC, dados com senha."""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.porta import arquivo_senha, coluna, criar_app, tarefas
from app.lista.lista_dia import ListaDia

PORTA = 8766
SENHA = "p" * 43
HOJE = date(2026, 12, 2)


@pytest.fixture
def lista(cfg):
    lst = ListaDia(cfg.pasta_estado)
    quando = datetime(2026, 12, 2, 8, 0)
    [atrasada] = lst.adicionar(["pagar boleto"], HOJE - timedelta(days=2), "REQ-1", quando)
    [hoje] = lst.adicionar(["ligar para o contador"], HOJE, "REQ-2", quando, hora="15:00", prioridades=["alta"],
                           etiquetas=[["casa"]])
    [espera] = lst.adicionar(["trocar pneu"], HOJE, "REQ-3", quando)
    lst.por_em_espera(espera.id, "esperando a oficina", "REQ-4")
    [feita] = lst.adicionar(["comprar pão"], HOJE, "REQ-5", quando)
    lst.concluir(feita.id, "REQ-6", datetime(2026, 12, 2, 9, 0))
    [velha] = lst.adicionar(["tarefa antiga"], HOJE - timedelta(days=30), "REQ-7", quando)
    lst.concluir(velha.id, "REQ-8", datetime(2026, 11, 1, 9, 0))
    [cancelada] = lst.adicionar(["coisa cancelada"], HOJE, "REQ-9", quando)
    lst.apagar(cancelada.id, "REQ-10")
    return {"atrasada": atrasada.id, "hoje": hoje.id, "espera": espera.id, "feita": feita.id, "velha": velha.id,
            "cancelada": cancelada.id}


@pytest.fixture
def cliente(cfg):
    return TestClient(criar_app(cfg, PORTA, SENHA), base_url=f"http://127.0.0.1:{PORTA}")


def com_senha(senha=SENHA):
    return {"Authorization": f"Bearer {senha}"}


# ---------------------------------------------------------------- dados
def test_tarefas_separa_nas_colunas_do_kanban(cfg, lista):
    d = tarefas(cfg, hoje=HOJE)
    assert d["colunas"]["a_fazer"] == [lista["atrasada"], lista["hoje"]]
    assert d["colunas"]["em_espera"] == [lista["espera"]]
    assert d["colunas"]["feito"] == [lista["feita"]]
    por_id = {t["id"]: t for t in d["tarefas"]}
    assert por_id[lista["atrasada"]]["atrasada"] is True
    assert por_id[lista["hoje"]]["atrasada"] is False
    assert por_id[lista["hoje"]]["hora"] == "15:00" and por_id[lista["hoje"]]["prioridade"] == "alta"
    assert por_id[lista["hoje"]]["etiquetas"] == ["casa"]
    assert por_id[lista["espera"]]["espera"] == "esperando a oficina"


def test_tarefas_esconde_canceladas_e_feitas_antigas(cfg, lista):
    ids = {t["id"] for t in tarefas(cfg, hoje=HOJE)["tarefas"]}
    assert lista["cancelada"] not in ids and lista["velha"] not in ids
    assert tarefas(cfg, hoje=HOJE)["total"] == 4


def test_tarefas_sem_lista_volta_vazio(cfg):
    d = tarefas(cfg, hoje=HOJE)
    assert d["total"] == 0 and d["colunas"] == {"a_fazer": [], "em_espera": [], "feito": []}


def test_tarefas_nao_mostra_campos_internos(cfg, lista):
    t = tarefas(cfg, hoje=HOJE)["tarefas"][0]
    assert not {"req", "ultimo_req", "avisado"} & set(t)


def test_coluna():
    from app.lista.lista_dia import Item
    assert coluna(Item(1, "x", "2026-12-02", "aberta", "")) == "a_fazer"
    assert coluna(Item(1, "x", "2026-12-02", "aberta", "", espera="motivo")) == "em_espera"
    assert coluna(Item(1, "x", "2026-12-02", "feita", "")) == "feito"


# ---------------------------------------------------------------- rotas
def test_vivo_responde_sem_senha(cliente):
    r = cliente.get("/vivo")
    assert r.status_code == 200
    d = r.json()
    assert d["porta"] == "ok" and d["motor_vivo"] is False  # sem sinal de vida no ambiente de teste


def test_vivo_diz_que_o_motor_esta_vivo_com_sinal_recente(cfg, cliente, monkeypatch):
    from app.api import porta
    monkeypatch.setattr(porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 12, "ultimo_backup": None})
    d = cliente.get("/vivo").json()
    assert d["motor_vivo"] is True and d["sinal_de_vida_ha_s"] == 12


def test_tarefas_pede_senha(cliente, lista, monkeypatch):
    # 09/12/2026: a rota lê o relógio de verdade; sem prender o "hoje", a tarefa feita em 02/12 sai da coluna
    # "feito" (últimos 7 dias) e o total cai para 3. Mesmo relógio da lista, como nos outros testes de rota.
    monkeypatch.setattr(mod_porta, "agora", lambda fuso: datetime(2026, 12, 2, 12, 0))
    assert cliente.get("/tarefas").status_code == 401
    assert cliente.get("/tarefas", headers=com_senha("errada")).status_code == 401
    r = cliente.get("/tarefas", headers=com_senha())
    assert r.status_code == 200 and r.json()["total"] == 4


@pytest.mark.parametrize("metodo", ["post", "put", "delete", "patch"])
def test_lista_inteira_so_se_le(cliente, metodo):
    """Fase 1 trouxe UM POST (mover o cartão). A lista em si continua sem escrita direta."""
    r = getattr(cliente, metodo)("/tarefas", headers=com_senha())
    assert r.status_code == 405


@pytest.mark.parametrize("metodo", ["get", "put", "delete", "patch"])
def test_mover_so_aceita_post(cliente, lista, metodo):
    r = getattr(cliente, metodo)(f"/tarefas/{lista['hoje']}/mover", headers=com_senha())
    assert r.status_code == 405


def test_host_de_fora_e_recusado(cliente):
    r = cliente.get("/vivo", headers={"Host": "site-mau.com"})
    assert r.status_code == 403
    r = cliente.get("/vivo", headers={"Host": "127.0.0.1:9999"})
    assert r.status_code == 403


def test_pedido_de_outro_site_e_recusado(cliente):
    assert cliente.get("/tarefas", headers={**com_senha(), "Origin": "https://site-mau.com"}).status_code == 403
    assert cliente.get("/tarefas", headers={**com_senha(), "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert cliente.get("/vivo", headers={"Origin": f"http://127.0.0.1:{PORTA}"}).status_code == 200


def test_sem_cors_para_sites_de_fora(cliente):
    r = cliente.options("/tarefas", headers={"Origin": f"http://127.0.0.1:{PORTA}",
                                             "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in r.headers


def test_cabecalhos_seguros(cliente):
    r = cliente.get("/vivo")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    assert r.headers["x-frame-options"] == "DENY"


def test_pagina_de_teste_existe(cliente):
    assert cliente.get("/docs").status_code == 200
    rotas = cliente.get("/openapi.json").json()["paths"]
    assert set(rotas) == {"/vivo", "/tarefas", "/tarefas/{id_}/mover", "/humor", "/metas", "/metas/{id_}/avancar",
                          "/metas/{id_}/situacao", "/financas", "/financas/notificacao", "/conversa",
                          "/spotify/agora", "/spotify/tecla", "/agenda"}
    assert set(rotas["/conversa"]) == {"get", "post"}
    assert set(rotas["/agenda"]) == {"get", "post"}
    assert set(rotas["/financas"]) == {"get"}
    assert set(rotas["/financas/notificacao"]) == {"post"}
    assert set(rotas["/humor"]) == {"get", "post"}
    assert set(rotas["/metas"]) == {"get", "post"}
    assert set(rotas["/metas/{id_}/avancar"]) == {"post"}
    assert set(rotas["/metas/{id_}/situacao"]) == {"post"}
    assert set(rotas["/tarefas"]) == {"get"}
    assert set(rotas["/tarefas/{id_}/mover"]) == {"post"}


def test_senha_fica_na_pasta_privada_e_nao_no_vault(cfg):
    from app.painel.servidor import nova_senha
    s = nova_senha(cfg, arquivo_senha(cfg))
    arq = arquivo_senha(cfg)
    assert arq.read_text(encoding="ascii") == s and len(s) >= 40
    assert cfg.pasta_privada in arq.parents and cfg.vault not in arq.parents


def test_ler_nao_escreve_no_estado(cfg, lista, cliente):
    antes = {p: p.stat().st_mtime_ns for p in cfg.pasta_estado.rglob("*") if p.is_file()}
    cliente.get("/tarefas", headers=com_senha())
    cliente.get("/vivo")
    depois = {p: p.stat().st_mtime_ns for p in cfg.pasta_estado.rglob("*") if p.is_file()}
    assert antes == depois


def test_config_tem_a_porta_8766(cfg):
    assert cfg.api_porta == 8766 and cfg.api_porta != cfg.painel_porta


# ---------------------------------------------------------------- mover o cartão (Fase 1)
from app.api import porta as mod_porta  # noqa: E402
from app.api.porta import MoverErro, pedido_de_mover  # noqa: E402
from app.core.contracts import Status, TaskType  # noqa: E402
from app.lista.lista_dia import Item  # noqa: E402


def _item(status="aberta", espera=""):
    return Item(7, "x", "2026-12-02", status, "", espera=espera)


@pytest.mark.parametrize("item,para,tipo,payload", [
    (_item(), "feito", TaskType.LISTA_CONCLUIR, {"ids": [7]}),
    (_item(espera="oficina"), "feito", TaskType.LISTA_CONCLUIR, {"ids": [7]}),
    (_item("feita"), "a_fazer", TaskType.LISTA_REABRIR, {"id": 7}),
    (_item(), "em_espera", TaskType.LISTA_ESPERA, {"id": 7, "motivo": "peça"}),
    (_item(espera="oficina"), "a_fazer", TaskType.LISTA_ESPERA, {"id": 7, "retomar": True}),
])
def test_qual_pedido_move_o_cartao(item, para, tipo, payload):
    motivo = "peça" if para == "em_espera" else ""
    assert pedido_de_mover(item, para, motivo) == (tipo, payload)


@pytest.mark.parametrize("item,para,status", [
    (_item(), "a_fazer", 409),
    (_item(espera="x"), "em_espera", 409),
    (_item("feita"), "feito", 409),
    (_item("feita"), "em_espera", 409),  # seriam dois pedidos: volta para "A fazer" antes
    (_item("cancelada"), "feito", 404),
    (None, "feito", 404),
])
def test_movimentos_recusados(item, para, status):
    with pytest.raises(MoverErro) as e:
        pedido_de_mover(item, para)
    assert e.value.status == status and e.value.mensagem


@pytest.fixture
def motor_ligado(motor, monkeypatch):
    """O motor de teste 'vivo' e rodando: esperar o pedido = girar o orquestrador até ele terminar."""
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    monkeypatch.setattr(mod_porta, "agora", lambda fuso: motor.relogio())  # porta e motor no mesmo relógio

    def girar(estado, rid, ate_s):
        for _ in range(8):
            motor.orquestrador.ciclo()
        return estado.carregar(rid)

    monkeypatch.setattr(mod_porta, "esperar_fim", girar)
    return motor


def _mover(cliente, id_, coluna, chave="chave-0001", **extra):
    return cliente.post(f"/tarefas/{id_}/mover", headers=com_senha(),
                        json={"coluna": coluna, "chave": chave, **extra})


def test_mover_pede_senha(cliente, lista):
    r = cliente.post(f"/tarefas/{lista['hoje']}/mover", json={"coluna": "feito", "chave": "chave-0001"})
    assert r.status_code == 401


def test_mover_com_motor_desligado_nao_cria_pedido(cfg, cliente, lista):
    r = _mover(cliente, lista["hoje"], "feito")
    assert r.status_code == 503 and "desligado" in r.json()["detail"]
    assert not list((cfg.pasta_estado / "requests").glob("REQ-*.json"))


@pytest.mark.parametrize("de,para,coluna_final", [
    ("hoje", "feito", "feito"),
    ("espera", "feito", "feito"),
    ("feita", "a_fazer", "a_fazer"),
    ("hoje", "em_espera", "em_espera"),
    ("espera", "a_fazer", "a_fazer"),
])
def test_mover_de_verdade_pelo_motor(cfg, cliente, lista, motor_ligado, de, para, coluna_final):
    r = _mover(cliente, lista[de], para, motivo="esperando o contador" if para == "em_espera" else "")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["terminado"] is True and d["status"] == "completed", d
    assert d["mensagem"]
    pedido = motor_ligado.estado.carregar(d["pedido"])
    assert pedido.from_ == "app" and pedido.evidence and pedido.evidence.verified
    assert coluna(ListaDia(cfg.pasta_estado).item(lista[de])) == coluna_final
    if para == "em_espera":
        assert ListaDia(cfg.pasta_estado).item(lista[de]).espera == "esperando o contador"


def test_reabrir_tarefa_feita_que_estava_em_espera_cai_em_a_fazer(cfg, cliente, lista, motor_ligado):
    assert _mover(cliente, lista["espera"], "feito", chave="chave-0001").json()["ok"]
    assert _mover(cliente, lista["espera"], "a_fazer", chave="chave-0002").json()["ok"]
    item = ListaDia(cfg.pasta_estado).item(lista["espera"])
    assert item.status == "aberta" and item.espera == "" and coluna(item) == "a_fazer"


def test_mesma_chave_nao_dobra_o_pedido(cfg, cliente, lista, monkeypatch):
    """Clique repetido (ou reenvio) com o motor ainda sem girar: a mesma chave devolve o MESMO pedido."""
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    monkeypatch.setattr(mod_porta, "ESPERA_PEDIDO_S", 0.1)
    a = _mover(cliente, lista["hoje"], "feito", chave="gesto-12345678").json()
    b = _mover(cliente, lista["hoje"], "feito", chave="gesto-12345678").json()
    assert a["pedido"] == b["pedido"]
    assert len(list((cfg.pasta_estado / "requests").glob("REQ-*.json"))) == 1
    c = _mover(cliente, lista["hoje"], "feito", chave="gesto-87654321").json()
    assert c["pedido"] != a["pedido"]  # gesto novo = pedido novo (o motor recusa o 2º sem mexer)


def test_mover_recusas_nao_criam_pedido(cfg, cliente, lista, motor_ligado):
    assert _mover(cliente, lista["feita"], "em_espera").status_code == 409
    assert _mover(cliente, lista["hoje"], "a_fazer").status_code == 409
    assert _mover(cliente, lista["cancelada"], "feito").status_code == 404
    assert _mover(cliente, 9999, "feito").status_code == 404
    assert not list((cfg.pasta_estado / "requests").glob("REQ-*.json"))


@pytest.mark.parametrize("corpo", [
    {"coluna": "lixo", "chave": "chave-0001"},
    {"coluna": "feito"},
    {"coluna": "feito", "chave": "curta"},
    {"coluna": "feito", "chave": "chave-0001", "task_type": "pc_executar"},
    {"coluna": "feito", "chave": "chave-0001", "motivo": "x" * 201},
])
def test_mover_corpo_fechado(cliente, lista, motor_ligado, corpo):
    r = cliente.post(f"/tarefas/{lista['hoje']}/mover", headers=com_senha(), json=corpo)
    assert r.status_code == 422


def test_mover_exige_json(cliente, lista, motor_ligado):
    r = cliente.post(f"/tarefas/{lista['hoje']}/mover",
                     headers={**com_senha(), "Content-Type": "text/plain"},
                     content='{"coluna": "feito", "chave": "chave-0001"}')
    assert r.status_code in (415, 422)


def test_mover_de_outro_site_e_recusado(cliente, lista, motor_ligado):
    r = cliente.post(f"/tarefas/{lista['hoje']}/mover",
                     headers={**com_senha(), "Origin": "https://site-mau.com"},
                     json={"coluna": "feito", "chave": "chave-0001"})
    assert r.status_code == 403


def test_mover_nao_mexe_na_lista_sem_o_motor(cfg, cliente, lista, monkeypatch):
    """A porta só cria o pedido: sem o motor girar, a lista fica igual e a resposta diz que ainda está fazendo."""
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    monkeypatch.setattr(mod_porta, "ESPERA_PEDIDO_S", 0.3)
    arq = cfg.pasta_estado / "lista_dia.json"
    antes = arq.read_bytes()
    d = _mover(cliente, lista["hoje"], "feito").json()
    assert d["terminado"] is False and d["ok"] is False and d["status"] == "received"
    assert arq.read_bytes() == antes


def test_pedido_que_falha_devolve_a_frase(cfg, cliente, lista, motor_ligado):
    """Entre o arrasto e o motor, o item mudou: o motor falha sem mexer e a frase volta para o app."""
    rid = motor_ligado.estado.criar(TaskType.LISTA_REABRIR, {"id": lista["hoje"]}, origem="app",
                                    quando=motor_ligado.relogio()).request_id
    for _ in range(8):
        motor_ligado.orquestrador.ciclo()
    d = mod_porta.resposta_do_pedido(motor_ligado.estado.carregar(rid))
    assert d["terminado"] and not d["ok"] and "não está feito" in d["mensagem"]
    assert ListaDia(cfg.pasta_estado).item(lista["hoje"]).status == "aberta"


def test_pedido_do_app_que_chega_tarde_e_descartado_sem_mexer(cfg, lista, motor):
    """Motor caiu sem avisar (ou ficou ocupado): o pedido do app espera na fila. Pegou depois de 1 min = descarta."""
    arq = cfg.pasta_estado / "lista_dia.json"
    antes = arq.read_bytes()
    velho = motor.estado.criar(TaskType.LISTA_CONCLUIR, {"ids": [lista["hoje"]]}, origem="app",
                               quando=motor.relogio()).request_id
    motor.relogio.andar(seconds=61)
    for _ in range(4):
        motor.orquestrador.ciclo()
    r = motor.estado.carregar(velho)
    assert r.status is Status.FAILED and r.error.code == "chegou_tarde" and "Nada foi mexido" in r.error.message
    assert arq.read_bytes() == antes
    # o mesmo pedido, digitado por você (cli), não tem prazo
    outro = motor.estado.criar(TaskType.LISTA_CONCLUIR, {"ids": [lista["hoje"]]}, origem="cli",
                               quando=motor.relogio()).request_id
    motor.relogio.andar(seconds=600)
    for _ in range(6):
        motor.orquestrador.ciclo()
    assert motor.estado.carregar(outro).status is Status.COMPLETED


def test_pedido_do_app_que_venceu_na_fila_nao_roda(cfg, lista, motor):
    """Já estava na fila (atrás de algo longo, ou voltou de uma queda) e passou de 1 min: falha sem mexer."""
    arq = cfg.pasta_estado / "lista_dia.json"
    antes = arq.read_bytes()
    req = motor.estado.criar(TaskType.LISTA_CONCLUIR, {"ids": [lista["hoje"]]}, origem="app", quando=motor.relogio())
    req = motor.orquestrador.passo(req)   # RECEIVED -> CLASSIFIED
    req = motor.orquestrador.passo(req)   # CLASSIFIED -> QUEUED
    assert req.status is Status.QUEUED
    motor.relogio.andar(seconds=61)
    motor.orquestrador.ciclo()
    r = motor.estado.carregar(req.request_id)
    assert r.status is Status.FAILED and r.error.code == "chegou_tarde"
    assert arq.read_bytes() == antes


def test_esperar_fim_aguenta_leitura_que_tropeca(cfg, motor, monkeypatch):
    """O motor regrava o pedido enquanto a porta lê: um tropeço do Windows é 'ainda não sei', nunca erro 500."""
    req = motor.estado.criar(TaskType.LISTA_VER, {}, origem="app", quando=motor.relogio())
    real = mod_porta.Estado.carregar
    vezes = {"n": 0}

    def tropeca(self, rid):
        vezes["n"] += 1
        if vezes["n"] <= 2:
            raise PermissionError("arquivo em uso")
        return real(self, rid)

    monkeypatch.setattr(mod_porta.Estado, "carregar", tropeca)
    r = mod_porta.esperar_fim(mod_porta.Estado(cfg.pasta_estado), req.request_id, 0.7)
    assert r is not None and r.request_id == req.request_id and vezes["n"] >= 3
    monkeypatch.setattr(mod_porta.Estado, "carregar", lambda self, rid: (_ for _ in ()).throw(OSError("fora")))
    assert mod_porta.esperar_fim(mod_porta.Estado(cfg.pasta_estado), req.request_id, 0.3) is None


def test_motor_desligado_com_calma_ja_conta_como_parado(cfg):
    from app.painel.servidor import estado_do_motor
    from app.utils.arquivos import gravar_atomico, para_json
    agora_ = datetime(2026, 12, 2, 10, 0, 30, tzinfo=mod_porta.agora(cfg.fuso).tzinfo)
    arq = cfg.pasta_estado / "system_status.json"
    arq.parent.mkdir(parents=True, exist_ok=True)

    def com(**motor):
        gravar_atomico(arq, para_json({"motor": motor}))
        return estado_do_motor(cfg, agora_)["vivo"]

    batida = "2026-12-02T10:00:00-03:00"
    assert com(batida=batida) is True
    assert com(batida=batida, desligado_em="2026-12-02T10:00:20-03:00") is False  # parou depois da batida
    assert com(batida=batida, desligado_em="2026-12-02T09:00:00-03:00") is True  # desligou ontem, já religou
    assert com(batida=batida, desligado_em=None) is True


def test_payload_por_numero_ou_por_busca_nunca_os_dois():
    from pydantic import ValidationError

    from app.workers.tarefas_lista import PayloadBusca, PayloadEspera
    assert PayloadBusca.model_validate({"id": 3}).id == 3
    assert PayloadBusca.model_validate({"busca": "pix"}).busca == "pix"
    for ruim in ({}, {"busca": " "}, {"busca": "pix", "id": 3}, {"id": -1}):
        with pytest.raises(ValidationError):
            PayloadBusca.model_validate(ruim)
    assert PayloadEspera.model_validate({"id": 3, "retomar": True}).retomar
    with pytest.raises(ValidationError):
        PayloadEspera.model_validate({"busca": "x", "id": 3})
