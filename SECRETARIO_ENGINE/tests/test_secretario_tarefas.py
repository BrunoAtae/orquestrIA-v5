"""F5, Tarefa 4: tarefas do Secretário no motor da nuvem (gravam com o dono do pedido; a prova lê de volta)."""
from app.core.contracts import Status, TaskType
from app.core.permissions import REGRAS, Nivel
from tests.nuvem_api import HA, HB, A, B, E, E2, nuvem  # noqa: F401 - fixture

TIPOS_SEC = [t for t in TaskType if t.value.startswith("sec_")]


def _pedido(nuvem, tipo, payload, dono=A, espaco=E):  # noqa: F811
    req = nuvem.arm.estado.criar(tipo, payload, origem="app_nuvem", quando=nuvem.relogio(), dono=dono,
                                 espaco=espaco)
    nuvem.girar()
    return nuvem.arm.estado.carregar(req.request_id)


def test_todo_tipo_novo_tem_nivel():
    assert len(TIPOS_SEC) >= 9
    for t in TIPOS_SEC:
        nivel = REGRAS[t][0]
        assert nivel is (Nivel.P0 if t in (TaskType.SEC_VER, TaskType.SEC_FOTO_LER) else Nivel.P1), t


def test_tarefa_grava_com_dono_do_pedido_e_prova(nuvem):  # noqa: F811
    req = _pedido(nuvem, "sec_lembrete_criar", {"texto": "pagar a luz", "quando": "2026-12-05T09:00:00-03:00",
                                                "tipo": "lembrete", "repeticao": None})
    assert req.status is Status.COMPLETED, req.error
    linhas = nuvem.falso.tabela("lembretes")
    assert len(linhas) == 1 and linhas[0]["dono"] == A and linhas[0]["espaco"] == E
    assert linhas[0]["request_id"] == req.request_id
    assert "pagar a luz" in req.result["resposta"] and "05/12" in req.result["resposta"]
    assert req.evidence.verified


def test_mesmo_pedido_nao_duplica(nuvem):  # noqa: F811
    from app.secretario.tarefas_nuvem import TarefaSecretario
    req = _pedido(nuvem, "sec_compras_adicionar", {"itens": ["leite", "pão"]})
    assert len(nuvem.falso.tabela("compras")) == 2
    servicos = next(m for m in nuvem.motor.modulos if m.nome == "secretario_nuvem").servicos
    tarefa = TarefaSecretario(servicos, TaskType.SEC_COMPRAS_ADICIONAR)
    tarefa.executar(req, None)       # roda de novo (como numa recuperação): não duplica
    assert len(nuvem.falso.tabela("compras")) == 2
    assert {c["secao"] for c in nuvem.falso.tabela("compras")} == {"Frios e laticínios", "Padaria"}


def test_cada_tipo_grava_e_prova(nuvem):  # noqa: F811
    casos = [
        ("sec_aniversario_criar", {"nome": "mãe", "dia": 14, "mes": 3, "ano": None}, "aniversarios"),
        ("sec_conta_criar", {"descricao": "água", "centavos": 8990, "vencimento": "2026-12-15",
                             "linha_digitavel": None}, "contas"),
        ("sec_nota_anotar", {"assunto": "cardápio", "texto": "ideia do cardápio novo"}, "notas"),
    ]
    for tipo, payload, tabela in casos:
        req = _pedido(nuvem, tipo, payload)
        assert req.status is Status.COMPLETED, (tipo, req.error)
        assert len(nuvem.falso.tabela(tabela)) == 1, tipo


def test_conta_paga_comprei_e_parar(nuvem):  # noqa: F811
    _pedido(nuvem, "sec_conta_criar", {"descricao": "luz", "centavos": 15000, "vencimento": "2026-12-10",
                                       "linha_digitavel": None})
    req = _pedido(nuvem, "sec_conta_paga", {"descricao": "luz"})
    assert req.status is Status.COMPLETED and nuvem.falso.tabela("contas")[0]["paga"] is True
    _pedido(nuvem, "sec_compras_adicionar", {"itens": ["leite"]})
    req = _pedido(nuvem, "sec_compras_comprei", {"itens": ["Leite"]})
    assert req.status is Status.COMPLETED and nuvem.falso.tabela("compras")[0]["situacao"] == "tirado"
    _pedido(nuvem, "sec_lembrete_criar", {"texto": "academia", "quando": "2026-12-07T07:00:00-03:00",
                                          "tipo": "lembrete", "repeticao": {"hora": "07:00", "dias": [0]}})
    req = _pedido(nuvem, "sec_lembrete_parar", {"texto": "academia"})
    assert req.status is Status.COMPLETED and nuvem.falso.tabela("lembretes")[0]["ativo"] is False


def test_nao_mexe_no_item_de_outro(nuvem):  # noqa: F811
    _pedido(nuvem, "sec_conta_criar", {"descricao": "luz", "centavos": 15000, "vencimento": "2026-12-10",
                                       "linha_digitavel": None}, dono=B, espaco=E2)
    req = _pedido(nuvem, "sec_conta_paga", {"descricao": "luz"})          # A tenta pagar a conta de B
    assert req.status is Status.FAILED and "Não achei" in req.error.message
    assert nuvem.falso.tabela("contas")[0]["paga"] is False


def test_payload_invalido_falha_sem_gravar(nuvem):  # noqa: F811
    req = _pedido(nuvem, "sec_conta_criar", {"descricao": "x", "centavos": -5, "vencimento": "2026-12-10",
                                             "linha_digitavel": None})
    assert req.status is Status.FAILED and nuvem.falso.tabela("contas") == []


def test_ver_hoje(nuvem):  # noqa: F811
    _pedido(nuvem, "sec_lembrete_criar", {"texto": "dentista", "quando": "2026-12-04T15:00:00-03:00",
                                          "tipo": "lembrete", "repeticao": None})
    _pedido(nuvem, "sec_conta_criar", {"descricao": "luz", "centavos": 15000, "vencimento": "2026-12-04",
                                       "linha_digitavel": None})
    req = _pedido(nuvem, "sec_ver", {"o_que": "hoje"})
    assert "dentista" in req.result["resposta"] and "luz" in req.result["resposta"]
    assert "150,00" in req.result["resposta"]


# ---------------------------------------------------------------- a conversa do app
def _mensagem(nuvem, texto, cab=HA):  # noqa: F811
    r = nuvem.cli.post("/v1/mensagens", json={"texto": texto}, headers=cab)
    assert r.status_code == 202
    nuvem.girar()
    return nuvem.arm.estado.carregar(r.json()["request_id"])


def test_conversa_cria_pedido_filho_com_o_nivel_dele(nuvem):  # noqa: F811
    conversa = _mensagem(nuvem, "comprar leite e pão")
    assert conversa.status is Status.COMPLETED
    assert "leite" in conversa.result["resposta"]
    filhos = [r for r in nuvem.arm.estado.listar() if r.parent_id == conversa.request_id]
    assert [f.task_type.value for f in filhos] == ["sec_compras_adicionar"]
    assert filhos[0].status is Status.COMPLETED and filhos[0].context.dono == A
    assert [c["texto"] for c in nuvem.falso.tabela("compras")] == ["leite", "pão"]


def test_conversa_ver_responde_na_hora(nuvem):  # noqa: F811
    _mensagem(nuvem, "comprar café")
    conversa = _mensagem(nuvem, "lista de compras")
    assert "café" in conversa.result["resposta"]
    assert not [r for r in nuvem.arm.estado.listar() if r.parent_id == conversa.request_id]


def test_conversa_pergunta_quando_falta_hora(nuvem):  # noqa: F811
    conversa = _mensagem(nuvem, "me lembra de pagar a luz")
    assert conversa.result["resposta"].startswith("Para quando?")
    assert nuvem.falso.tabela("lembretes") == []


def test_conversa_de_b_grava_no_espaco_de_b(nuvem):  # noqa: F811
    _mensagem(nuvem, "anota: senha do wifi fica na geladeira", cab=HB)
    nota = nuvem.falso.tabela("notas")[0]
    assert (nota["dono"], nota["espaco"]) == (B, E2)


def test_conversa_que_nao_entende_pede_outro_jeito(nuvem):  # noqa: F811
    conversa = _mensagem(nuvem, "hmm aquilo lá sabe")
    assert conversa.status is Status.COMPLETED
    assert "outro jeito" in conversa.result["resposta"]
