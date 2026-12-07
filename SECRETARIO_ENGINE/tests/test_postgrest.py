"""F1 Tarefa 3: cliente PostgREST e o Supabase falso dos testes."""
import json

import pytest

from app.nuvem.postgrest import ClientePostgrest, NuvemErro
from tests.fakes.postgrest_falso import PostgrestFalso

URL = "https://teste.supabase.co"


class Gravador:
    def __init__(self, status=200, corpo=b"[]"):
        self.status, self.corpo, self.urls, self.chamadas = status, corpo, [], []

    def __call__(self, metodo, url, cab, corpo):
        self.urls.append(url)
        self.chamadas.append((metodo, url, cab, corpo))
        return self.status, self.corpo


def test_selecionar_monta_filtro_e_ordem():
    t = Gravador()
    ClientePostgrest(URL, "x", t).selecionar("pedidos", {"dono": "u1"}, ordem="created_at.asc", limite=5)
    assert t.urls[-1].endswith("/rest/v1/pedidos?dono=eq.u1&order=created_at.asc&limit=5")


def test_filtro_in_e_operadores():
    t = Gravador()
    ClientePostgrest(URL, "x", t).selecionar("pedidos", {"status": ("in", ["queued", "running"]),
                                                        "id": ("lt", 10), "arquivado": False})
    assert 'status=in.("queued","running")' in t.urls[-1]
    assert "id=lt.10" in t.urls[-1] and "arquivado=eq.false" in t.urls[-1]


def test_erro_nao_vaza_chave():
    t = Gravador(status=400, corpo=b'{"message":"boom sk_live_123"}')
    with pytest.raises(NuvemErro) as e:
        ClientePostgrest(URL, "sk_live_123", t).selecionar("pedidos", {})
    assert "sk_live_123" not in str(e.value)


def test_5xx_e_rede_viram_fora_do_ar():
    with pytest.raises(NuvemErro, match="fora do ar"):
        ClientePostgrest(URL, "x", Gravador(status=503)).selecionar("pedidos", {})

    def quebrado(*_):
        raise OSError("sem rede")
    with pytest.raises(NuvemErro, match="fora do ar"):
        ClientePostgrest(URL, "x", quebrado).rpc("novo_request_id", {"dia": "2026-12-04"})


def test_atualizar_e_apagar_sem_filtro_recusados():
    c = ClientePostgrest(URL, "x", Gravador())
    with pytest.raises(ValueError):
        c.atualizar("pedidos", {}, {"a": 1})
    with pytest.raises(ValueError):
        c.apagar("pedidos", {})


def test_repr_sem_chave():
    assert "segredo" not in repr(ClientePostgrest(URL, "segredo", Gravador()))


def test_falso_conflito_de_chave_vira_409():
    f = PostgrestFalso()
    c = ClientePostgrest(URL, "x", f)
    c.inserir("pedidos", {"request_id": "REQ-20261204-0001"})
    with pytest.raises(NuvemErro, match="conflito"):
        c.inserir("pedidos", {"request_id": "REQ-20261204-0001"})
    assert c.inserir("pedidos", {"request_id": "REQ-20261204-0001"}, conflito_ignorar=True) == []


def test_falso_filtra_ordena_limita_e_atualiza():
    f = PostgrestFalso()
    c = ClientePostgrest(URL, "x", f)
    c.inserir("efeitos", [{"request_id": "R", "passo": str(i), "estado": "iniciado", "tentativas": i}
                          for i in range(5)])
    linhas = c.selecionar("efeitos", {"request_id": "R", "tentativas": ("gte", 2)}, ordem="tentativas.desc", limite=2)
    assert [x["passo"] for x in linhas] == ["4", "3"]
    mudou = c.atualizar("efeitos", {"request_id": "R", "passo": "1"}, {"estado": "confirmado"})
    assert mudou[0]["estado"] == "confirmado"
    assert c.atualizar("efeitos", {"request_id": "R", "passo": "99"}, {"estado": "x"}) == []
    assert c.apagar("efeitos", {"request_id": "R", "passo": ("in", ["0", "1"])}) == 2


def test_falso_identidade_e_rpc_novo_request_id():
    f = PostgrestFalso()
    c = ClientePostgrest(URL, "x", f)
    a = c.inserir("registro_operacao", {"op_id": "1", "resumo": "a"})[0]
    b = c.inserir("registro_operacao", {"op_id": "2", "resumo": "b"})[0]
    assert b["id"] == a["id"] + 1
    assert c.rpc("novo_request_id", {"dia": "2026-12-04"}) == "REQ-20261204-0001"
    assert c.rpc("novo_request_id", {"dia": "2026-12-04"}) == "REQ-20261204-0002"


def test_falso_fora_do_ar():
    f = PostgrestFalso()
    f.fora_do_ar = True
    with pytest.raises(NuvemErro, match="fora do ar"):
        ClientePostgrest(URL, "x", f).selecionar("pedidos", {})


def test_falso_guarda_json_como_o_banco():
    f = PostgrestFalso()
    c = ClientePostgrest(URL, "x", f)
    c.inserir("pedidos", {"request_id": "REQ-20261204-0001", "dados": {"a": [1, 2]}})
    assert f.tabela("pedidos")[0]["dados"] == {"a": [1, 2]}
    assert json.loads(json.dumps(c.selecionar("pedidos", {})))  # o que volta é JSON puro
