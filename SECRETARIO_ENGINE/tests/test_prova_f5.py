"""F5, Tarefa 8: prova ponta a ponta do Secretário, com o servidor montado igual ao Railway (montar_nuvem).

De mentira: Supabase, login e Google/Firebase (o mesmo `Internet` da prova da F3). O resto é de verdade:
API, motor, regras, rodada de avisos, push e Central de Atividades.
"""
import itertools
from datetime import datetime

from app.secretario.rodada_avisos import RodadaAvisos
from app.servidor_nuvem import montar_nuvem
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.nuvem_api import BR, ENV, HA, HB, A, LoginFalso, Relogio, cfg_nuvem, semear_espacos
from tests.test_prova_f3 import TOKEN_A, TOKEN_B, Internet, _conta_b64
from tests.test_secretario_boleto import montar_bancario

AVISO = ("💊", "💡", "⏰", "🎂")


def test_prova_secretario_ponta_a_ponta(tmp_path):
    from fastapi.testclient import TestClient
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    net = Internet(falso)
    env = {**ENV, "FIREBASE_CONTA_JSON_B64": _conta_b64()}
    motor, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=env, transporte=net, login=LoginFalso(), relogio=rel)
    rodada = next(r for r in laco.rodadas if isinstance(r, RodadaAvisos))
    rodada.monotonic = itertools.count(step=100).__next__     # cada volta já passou dos 30 s
    cli = TestClient(app)
    assert cli.put("/v1/dispositivos", json={"token": TOKEN_A}, headers=HA).status_code == 204
    assert cli.put("/v1/dispositivos", json={"token": TOKEN_B}, headers=HB).status_code == 204

    def em(dia, h, m=0):
        rel.agora = datetime(2026, 12, dia, h, m, tzinfo=BR)
        for _ in range(4):
            laco.volta()

    def avisos():
        return [(m["token"], m["notification"]["title"]) for m in net.push
                if m["notification"]["title"].startswith(AVISO)]

    # 22:30: A pede pelo app, em português comum
    rel.agora = datetime(2026, 12, 4, 22, 30, tzinfo=BR)
    assert cli.post("/v1/mensagens", json={"texto": "me lembra de tomar remédio às 23h"}, headers=HA).status_code == 202
    em(4, 22, 30)
    lem = falso.tabela("lembretes")
    assert len(lem) == 1 and lem[0]["tipo"] == "remedio" and lem[0]["dono"] == A
    assert avisos() == []                                          # nada ainda

    em(4, 22, 45)                                                  # fura o silêncio (22h às 6h)
    assert avisos() == [(TOKEN_A, "💊 Em 15 min: tomar remédio")]
    em(4, 23, 0)
    assert avisos()[-1] == (TOKEN_A, "💊 Agora: tomar remédio")

    # 23:10: conta com linha digitável, vence depois de amanhã (06/12)
    rel.agora = datetime(2026, 12, 4, 23, 10, tzinfo=BR)
    linha = montar_bancario(fator=1652, centavos=15990)
    previa = cli.post("/v1/contas/linha", json={"linha": linha}, headers=HA).json()
    assert previa["vencimento"] == "2026-12-06" and previa["centavos"] == 15990
    r = cli.post("/v1/contas", json={"descricao": "luz", "centavos": previa["centavos"],
                                     "vencimento": previa["vencimento"], "linha_digitavel": linha}, headers=HA)
    assert r.status_code == 202
    em(4, 23, 10)
    assert falso.tabela("contas")[0]["dono"] == A
    for hora in (23, 2, 5):                                        # silêncio: conta espera
        em(4 if hora == 23 else 5, hora, 50)
    assert len(avisos()) == 2
    em(5, 6, 0)
    assert avisos()[-1] == (TOKEN_A, "💡 Conta luz vence amanhã (06/12)")
    em(5, 6, 1)
    assert len(avisos()) == 3                                      # não repete

    # B não recebe nada; a Central de A mostra os 3 avisos "ok"
    assert all(tok == TOKEN_A for tok, _t in avisos())
    ativ = [x for x in cli.get("/v1/atividades", headers=HA).json() if x["op_id"].startswith("AVISO-")]
    assert len(ativ) == 3 and {x["situacao"] for x in ativ} == {"ok"}
    assert cli.get("/v1/atividades", headers=HB).json() == []
    assert falso.tabela("lembretes")[0]["ativo"] is False          # remédio de uma vez só: desligado
