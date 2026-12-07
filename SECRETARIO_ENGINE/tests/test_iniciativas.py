"""Iniciativas aprovadas que o Secretário faz sozinho, no horário (05/12/2026). Supabase e celular de mentira."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.aprendizado.aprendiz import agenda_valida, descrever_agenda, ler_resposta
from app.aprendizado.iniciativas import RodadaIniciativas
from tests.nuvem_api import A, E, nuvem  # noqa: F401 - fixture

SP = ZoneInfo("America/Sao_Paulo")
SEGUNDA_8H05 = datetime(2026, 12, 7, 8, 5, tzinfo=SP)       # 07/12/2026 é segunda-feira
AGENDA = {"hora": "08:00", "dias": [0], "mostrar": "compras"}


class Celular:
    def __init__(self, qtd=1):
        self.qtd, self.recebidos = qtd, []

    def avisar(self, dono, titulo, texto, dados=None):
        self.recebidos.append({"dono": dono, "titulo": titulo, "texto": texto, "dados": dados})
        return self.qtd


def _iniciativa(n, pid=7, agenda=AGENDA, situacao="aprovada", texto="Mostrar a lista de compras"):
    n.falso.tabela("aprendizado_propostas").append({
        "id": pid, "dono": A, "espaco": E, "tipo": "iniciativa", "chave": f"k{pid}", "resumo": texto,
        "dados": {"texto": texto, "agenda": agenda}, "situacao": situacao})


def _rodada(n, celular):
    return RodadaIniciativas(n.arm.cliente, lambda: celular, n.arm.registros, lambda: SEGUNDA_8H05)


@pytest.mark.parametrize("entrada,saida", [
    ({"hora": "08:00", "dias": [0, 0, 2], "mostrar": "compras"}, {"hora": "08:00", "dias": [0, 2], "mostrar": "compras"}),
    ({"hora": "21:30", "dias": [], "mostrar": ""}, {"hora": "21:30", "dias": list(range(7)), "mostrar": ""}),
    ({"hora": "", "dias": [0]}, None),
    ({"hora": "25:00"}, None),
    ({"hora": "08:00", "dias": [7]}, None),
    ({"hora": "08:00", "dias": [True]}, None),
    ({"hora": "08:00", "mostrar": "apagar_tudo"}, None),
    ("08:00", None),
])
def test_agenda_e_conferida_pelo_python(entrada, saida):
    assert agenda_valida(entrada) == saida


def test_ia_sugere_com_horario_e_a_pessoa_le_o_horario():
    a = ler_resposta(json.dumps({"perfil": "", "preferencias": [], "fatos": [], "iniciativas": [
        {"texto": "Mostrar a lista de compras", "por_que": "pede toda segunda", "hora": "08:00", "dias": [0],
         "mostrar": "compras"},
        {"texto": "Mandar o resumo", "por_que": "x", "hora": "8h"}]}))
    assert a.agendas == {"Mostrar a lista de compras": AGENDA}        # hora torta = sem horário (só combinado)
    assert descrever_agenda(AGENDA) == " (seg, 08:00)"
    assert descrever_agenda({"hora": "07:00", "dias": list(range(7)), "mostrar": ""}) == " (todo dia, 07:00)"


def test_na_hora_manda_uma_vez_so_com_o_que_tem(nuvem):  # noqa: F811
    nuvem.falso.tabela("compras").append({"id": 1, "dono": A, "espaco": E, "texto": "pão", "situacao": "lista",
                                          "request_id": "R1", "ordem": 0, "secao": "outros"})
    _iniciativa(nuvem)
    cel = Celular()
    r = _rodada(nuvem, cel)
    assert r.rodar(SEGUNDA_8H05) == 1
    [msg] = cel.recebidos
    assert msg["titulo"] == "Mostrar a lista de compras" and "pão" in msg["texto"]
    assert msg["dados"] == {"item_tipo": "iniciativa", "item_id": "7"}
    assert r.rodar(SEGUNDA_8H05) == 0 and len(cel.recebidos) == 1                 # uma vez por dia
    [env] = nuvem.falso.tabela("avisos_enviados")
    assert (env["item_tipo"], env["alvo"]) == ("iniciativa", "2026-12-07")
    [reg] = [x for x in nuvem.falso.tabela("registro_operacao") if x["tipo"] == "iniciativa"]
    assert reg["situacao"] == "ok" and reg["resumo"].startswith("Fiz sozinho")


@pytest.mark.parametrize("quando", [
    datetime(2026, 12, 7, 7, 59, tzinfo=SP),     # antes da hora
    datetime(2026, 12, 7, 9, 0, tzinfo=SP),      # passou a janela de 60 min
    datetime(2026, 12, 8, 8, 5, tzinfo=SP),      # terça: não é dia
])
def test_fora_da_hora_nao_manda(nuvem, quando):  # noqa: F811
    _iniciativa(nuvem)
    cel = Celular()
    assert _rodada(nuvem, cel).rodar(quando) == 0 and cel.recebidos == []
    assert nuvem.falso.tabela("avisos_enviados") == []


def test_so_aprovada_com_horario_e_respeita_o_silencio(nuvem):  # noqa: F811
    _iniciativa(nuvem, pid=1, situacao="pendente")
    _iniciativa(nuvem, pid=2, agenda=None)                                  # sem horário: só combinado
    _iniciativa(nuvem, pid=3, agenda={"hora": "08:00", "dias": [0], "mostrar": "apagar"})   # torta: pulada
    cel = Celular()
    assert _rodada(nuvem, cel).rodar(SEGUNDA_8H05) == 0
    _iniciativa(nuvem, pid=4, agenda={"hora": "08:00", "dias": [], "mostrar": ""}, texto="Beber água")
    nuvem.falso.tabela("preferencias_avisos").append({"dono": A, "fuso": "America/Sao_Paulo",
                                                      "silencio_inicio": "22:00", "silencio_fim": "09:00"})
    assert _rodada(nuvem, cel).rodar(SEGUNDA_8H05) == 0 and cel.recebidos == []   # 08:05 ainda é silêncio


def test_sem_celular_anota_que_falhou_e_nao_repete(nuvem):  # noqa: F811
    _iniciativa(nuvem, agenda={"hora": "08:00", "dias": [0], "mostrar": ""})
    r = _rodada(nuvem, Celular(qtd=0))
    assert r.rodar(SEGUNDA_8H05) == 0 and r.rodar(SEGUNDA_8H05) == 0
    regs = [x for x in nuvem.falso.tabela("registro_operacao") if x["tipo"] == "iniciativa"]
    assert len(regs) == 1 and regs[0]["situacao"] == "falhou"


def test_volta_espera_um_minuto(nuvem):  # noqa: F811
    _iniciativa(nuvem)
    cel, t = Celular(), [0.0]
    r = RodadaIniciativas(nuvem.arm.cliente, lambda: cel, nuvem.arm.registros, lambda: SEGUNDA_8H05,
                          monotonic=lambda: t[0])
    assert r() == 1
    nuvem.falso.tabela("avisos_enviados").clear()
    t[0] = 30.0
    assert r() == 0                    # ainda não deu um minuto
    t[0] = 61.0
    assert r() == 1


def test_pessoa_para_a_iniciativa_pelo_app(nuvem):  # noqa: F811
    from app.api.aprendizado_nuvem import rotas_aprendizado
    from tests.nuvem_api import HA, HB
    nuvem.app.include_router(rotas_aprendizado(nuvem.app.state.ctx))
    _iniciativa(nuvem)
    assert nuvem.cli.post("/v1/aprendizado/7/parar", headers=HB).status_code == 404     # de outra pessoa
    r = nuvem.cli.post("/v1/aprendizado/7/parar", headers=HA)
    assert r.status_code == 200 and r.json()["situacao"] == "recusada"
    assert nuvem.cli.post("/v1/aprendizado/7/parar", headers=HA).status_code == 404     # já parada
    cel = Celular()
    assert _rodada(nuvem, cel).rodar(SEGUNDA_8H05) == 0 and cel.recebidos == []
