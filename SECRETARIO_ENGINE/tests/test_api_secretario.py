"""F5, Tarefa 8: rotas do Secretário na API da nuvem. Todo POST vira pedido; o dono vem só do login."""
from app.core.contracts import Status
from tests.nuvem_api import HA, HB, A, B, E, E2, nuvem  # noqa: F401 - fixture
from tests.test_secretario_boleto import montar_bancario
from tests.test_secretario_ia import GatewayFalso

IMG = b"\xff\xd8\xff" + b"0" * 1000


def _post(nuvem, caminho, corpo=None, cab=HA, **kw):  # noqa: F811
    r = nuvem.cli.post(caminho, json=corpo, headers=cab, **kw)
    nuvem.girar()
    return r


def _pedido(nuvem, r):  # noqa: F811
    assert r.status_code == 202, r.text
    return nuvem.arm.estado.carregar(r.json()["request_id"])


def test_sem_login_401(nuvem):  # noqa: F811
    for metodo, caminho in (("get", "/v1/lembretes"), ("post", "/v1/compras"), ("put", "/v1/preferencias/avisos"),
                            ("post", "/v1/fotos?finalidade=receita"), ("post", "/v1/contas/linha")):
        assert getattr(nuvem.cli, metodo)(caminho).status_code == 401, caminho


def test_criar_vira_pedido_e_listar(nuvem):  # noqa: F811
    r = _post(nuvem, "/v1/lembretes", {"texto": "dentista", "quando": "2026-12-05T09:00:00-03:00"})
    req = _pedido(nuvem, r)
    assert req.task_type.value == "sec_lembrete_criar" and req.context.dono == A and req.from_ == "app_nuvem"
    assert req.status is Status.COMPLETED
    lista = nuvem.cli.get("/v1/lembretes", headers=HA).json()
    assert [x["texto"] for x in lista] == ["dentista"] and "dono" not in lista[0]
    assert nuvem.cli.get("/v1/lembretes", headers=HB).json() == []          # B não vê o de A


def test_cada_lista(nuvem):  # noqa: F811
    _pedido(nuvem, _post(nuvem, "/v1/compras", {"itens": ["leite", "pão"]}))
    _pedido(nuvem, _post(nuvem, "/v1/contas", {"descricao": "luz", "centavos": 15000, "vencimento": "2026-12-10"}))
    _pedido(nuvem, _post(nuvem, "/v1/aniversarios", {"nome": "mãe", "dia": 14, "mes": 3}))
    _pedido(nuvem, _post(nuvem, "/v1/notas", {"assunto": "wifi", "texto": "senha na geladeira"}))
    assert [x["texto"] for x in nuvem.cli.get("/v1/compras", headers=HA).json()] == ["leite", "pão"]
    assert nuvem.cli.get("/v1/contas", headers=HA).json()[0]["centavos"] == 15000
    assert nuvem.cli.get("/v1/aniversarios", headers=HA).json()[0]["nome"] == "mãe"
    assert nuvem.cli.get("/v1/notas", headers=HA).json()[0]["assunto"] == "wifi"


def test_corpo_invalido_400_sem_pedido(nuvem):  # noqa: F811
    antes = len(nuvem.arm.estado.listar())
    for caminho, corpo in (("/v1/contas", {"descricao": "x", "centavos": -1, "vencimento": "2026-12-10"}),
                           ("/v1/lembretes", {"texto": "x", "quando": "2026-12-05T09:00:00"}),       # sem fuso
                           ("/v1/compras", {"itens": ["leite"], "dono": B})):                         # campo a mais
        r = _post(nuvem, caminho, corpo)
        assert r.status_code == 400 and r.json()["codigo"] == "entrada_invalida", caminho
    assert len(nuvem.arm.estado.listar()) == antes


def test_acoes_por_id_e_404_para_item_de_outro(nuvem):  # noqa: F811
    _pedido(nuvem, _post(nuvem, "/v1/contas", {"descricao": "luz", "centavos": 15000, "vencimento": "2026-12-10"},
                         cab=HB))
    id_b = nuvem.falso.tabela("contas")[0]["id"]
    r = _post(nuvem, f"/v1/contas/{id_b}/paga")                      # A tenta pagar a conta de B
    assert r.status_code == 404 and r.json()["codigo"] == "nao_existe"
    req = _pedido(nuvem, _post(nuvem, f"/v1/contas/{id_b}/paga", cab=HB))
    assert req.status is Status.COMPLETED and nuvem.falso.tabela("contas")[0]["paga"] is True
    _pedido(nuvem, _post(nuvem, "/v1/compras", {"itens": ["leite"]}))
    id_c = nuvem.falso.tabela("compras")[0]["id"]
    assert _pedido(nuvem, _post(nuvem, f"/v1/compras/{id_c}/comprei")).status is Status.COMPLETED
    assert nuvem.cli.get("/v1/compras", headers=HA).json() == []
    _pedido(nuvem, _post(nuvem, "/v1/lembretes", {"texto": "a", "quando": "2026-12-05T09:00:00-03:00"}))
    id_l = nuvem.falso.tabela("lembretes")[0]["id"]
    assert _post(nuvem, f"/v1/lembretes/{id_l}/parar", cab=HB).status_code == 404
    assert _pedido(nuvem, _post(nuvem, f"/v1/lembretes/{id_l}/parar")).status is Status.COMPLETED


def test_linha_digitavel_previa_sem_gravar(nuvem):  # noqa: F811
    linha = montar_bancario(fator=1656, centavos=15990)
    r = nuvem.cli.post("/v1/contas/linha", json={"linha": linha}, headers=HA)
    assert r.status_code == 200
    assert r.json() == {"linha_digitavel": linha, "centavos": 15990, "vencimento": "2026-12-10", "tipo": "bancario"}
    errada = linha[:40] + str((int(linha[40]) + 1) % 10) + linha[41:]
    r = nuvem.cli.post("/v1/contas/linha", json={"linha": errada}, headers=HA)
    assert r.status_code == 400 and r.json()["codigo"] == "linha_invalida" and "confer" in r.json()["erro"]
    assert nuvem.falso.tabela("contas") == [] and nuvem.arm.estado.listar() == []


def test_preferencias(nuvem):  # noqa: F811
    r = nuvem.cli.get("/v1/preferencias/avisos", headers=HA)
    assert r.json() == {"fuso": "America/Sao_Paulo", "silencio_inicio": "22:00", "silencio_fim": "06:00",
                        "desligados": []}
    novo = {"fuso": "America/Manaus", "silencio_inicio": "23:00", "silencio_fim": "07:00", "desligados": ["conta"]}
    assert nuvem.cli.put("/v1/preferencias/avisos", json=novo, headers=HA).status_code == 200
    assert nuvem.cli.get("/v1/preferencias/avisos", headers=HA).json() == novo
    assert nuvem.cli.get("/v1/preferencias/avisos", headers=HB).json()["fuso"] == "America/Sao_Paulo"
    for ruim in ({**novo, "fuso": "Lua/Cratera"}, {**novo, "silencio_inicio": "25:00"},
                 {**novo, "desligados": ["spam"]}, {**novo, "dono": B}):
        r = nuvem.cli.put("/v1/preferencias/avisos", json=ruim, headers=HA)
        assert r.status_code == 400, ruim
    assert any(x["acao"] == "preferencias_avisos" for x in nuvem.falso.tabela("registro_auditoria"))


def _ligar_gateway(nuvem, gw):  # noqa: F811
    mod = next(m for m in nuvem.motor.modulos if m.nome == "secretario_nuvem")
    mod.servicos.gateway = gw


def test_foto_le_e_cria_pedido_de_leitura(nuvem):  # noqa: F811
    _ligar_gateway(nuvem, GatewayFalso({"itens": [{"remedio": "Dipirona", "texto_literal": "às 08:00",
                                                   "horarios_escritos": ["08:00"]}]}))
    r = nuvem.cli.post("/v1/fotos?finalidade=receita", content=IMG, headers={**HA, "Content-Type": "image/jpeg"})
    assert r.status_code == 202, r.text
    assert "Está certo?" in r.json()["mensagem"]
    nuvem.girar()
    req = nuvem.arm.estado.carregar(r.json()["request_id"])
    assert req.task_type.value == "sec_foto_ler" and req.status is Status.COMPLETED and req.context.dono == A
    assert nuvem.falso.tabela("lembretes") == []          # nada gravado antes do "sim"


def test_foto_erros(nuvem):  # noqa: F811
    r = nuvem.cli.post("/v1/fotos?finalidade=receita", content=IMG, headers={**HA, "Content-Type": "image/jpeg"})
    assert r.status_code == 503 and r.json()["codigo"] == "ia_indisponivel"      # sem Gateway ligado
    _ligar_gateway(nuvem, GatewayFalso({"itens": []}))
    r = nuvem.cli.post("/v1/fotos?finalidade=receita", content=b"GIF89a", headers={**HA, "Content-Type": "image/gif"})
    assert r.status_code == 400 and r.json()["codigo"] == "foto_invalida"
    r = nuvem.cli.post("/v1/fotos?finalidade=outra", content=IMG, headers={**HA, "Content-Type": "image/jpeg"})
    assert r.status_code == 400
    r = nuvem.cli.post("/v1/fotos?finalidade=receita", content=b"0" * (5 * 1024 * 1024 + 1),
                       headers={**HA, "Content-Type": "image/jpeg"})
    assert r.status_code == 413


def test_confirmar_foto_pela_api(nuvem):  # noqa: F811
    _ligar_gateway(nuvem, GatewayFalso({"itens": [{"remedio": "Dipirona", "texto_literal": "às 08:00",
                                                   "horarios_escritos": ["08:00"]}]}))
    r = nuvem.cli.post("/v1/fotos?finalidade=receita", content=IMG, headers={**HA, "Content-Type": "image/jpeg"})
    nuvem.girar()
    req = _pedido(nuvem, _post(nuvem, "/v1/fotos/confirmar", {"leitura": r.json()["request_id"]}))
    assert req.status is Status.COMPLETED and nuvem.falso.tabela("lembretes")[0]["texto"] == "Dipirona"


def test_rotinas_e_integracoes_continuam_501(nuvem):  # noqa: F811
    assert nuvem.cli.get("/v1/rotinas", headers=HA).status_code == 501
    assert nuvem.cli.get("/v1/integracoes", headers=HA).status_code == 501



def test_foto_grande_sem_tamanho_cortada_no_caminho(nuvem):  # noqa: F811
    """Envio em partes (sem Content-Length): o servidor para de ler logo depois de 5 MB, sem guardar tudo."""
    import asyncio
    _ligar_gateway(nuvem, GatewayFalso({"itens": []}))
    lidos, respostas = [0], []

    async def receive():
        lidos[0] += 1
        return {"type": "http.request", "body": b"0" * (1024 * 1024), "more_body": lidos[0] < 50}

    async def send(msg):
        respostas.append(msg)

    escopo = {"type": "http", "method": "POST", "path": "/v1/fotos", "raw_path": b"/v1/fotos",
              "query_string": b"finalidade=receita", "root_path": "", "scheme": "http", "http_version": "1.1",
              "headers": [(b"authorization", b"Bearer tok-a"), (b"content-type", b"image/jpeg")],
              "client": ("t", 1), "server": ("t", 80)}
    asyncio.run(nuvem.app(escopo, receive, send))
    assert respostas[0]["status"] == 413
    assert lidos[0] <= 7          # 50 MB oferecidos; leu só o bastante para passar de 5 MB
