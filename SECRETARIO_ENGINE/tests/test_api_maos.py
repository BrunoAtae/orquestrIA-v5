"""F3, Tarefa 6: mãos locais (cadastro de PC, chave geral do admin e fila de trabalho do PC).

A é o admin (ORQUESTRIA_ADMIN_ID). B é um usuário comum.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from app.api.maos_nuvem import MaosErro, maos_de
from tests.nuvem_api import HA, HB, A, B, E, E2, nuvem  # noqa: F401 - fixture


def _pc(nuvem, cab, nome="PC da sala", permitir=True):  # noqa: F811
    r = nuvem.cli.post("/v1/pcs", json={"nome": nome}, headers=cab)
    assert r.status_code == 201, r.text
    pc = r.json()
    assert pc["permitido"] is False and pc["habilitado"] is False
    if permitir:
        r = nuvem.cli.put(f"/v1/pcs/{pc['pc_id']}/permissao", json={"permitido": True}, headers=cab)
        assert r.status_code == 200, r.text
        pc = r.json()
    return pc


def _trabalho(nuvem, pc_id, cab):  # noqa: F811
    r = nuvem.cli.get(f"/v1/pcs/{pc_id}/trabalho", headers=cab)
    assert r.status_code == 200, r.text
    return r.json()


def _chave_geral(nuvem, ligada):  # noqa: F811
    r = nuvem.cli.put("/v1/admin/config", json={"maos_locais_todos": ligada}, headers=HA)
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------- quem recebe trabalho
def test_pc_de_outro_nao_recebe(nuvem):  # noqa: F811
    _chave_geral(nuvem, True)
    pc_a = _pc(nuvem, HA)
    pc_b = _pc(nuvem, HB)
    maos = maos_de(nuvem.app)
    maos.criar_trabalho_pc(A, E, "REQ-20261204-0001", "abrir_app", {"app": "planilha"})
    # B pedindo pelo PC de A: igual a "não existe"
    r = nuvem.cli.get(f"/v1/pcs/{pc_a['pc_id']}/trabalho", headers=HB)
    assert r.status_code == 404 and r.json()["codigo"] == "nao_existe"
    assert nuvem.cli.put(f"/v1/pcs/{pc_a['pc_id']}/permissao", json={"permitido": False},
                         headers=HB).status_code == 404
    # O PC de B não recebe trabalho de A
    assert _trabalho(nuvem, pc_b["pc_id"], HB) is None
    assert _trabalho(nuvem, pc_a["pc_id"], HA)["tipo"] == "abrir_app"


def test_chave_geral_desligada_so_admin(nuvem):  # noqa: F811
    pc_a = _pc(nuvem, HA)
    pc_b = _pc(nuvem, HB)
    assert pc_a["habilitado"] is True       # admin: permitido basta
    assert pc_b["habilitado"] is False      # comum: precisa da chave geral
    maos = maos_de(nuvem.app)
    with pytest.raises(MaosErro):
        maos.criar_trabalho_pc(B, E2, "REQ-20261204-0002", "abrir_app", {"app": "x"})
    nuvem.falso.tabela("trabalhos_pc").append({"id": 99, "pc_id": pc_b["pc_id"], "dono": B, "espaco": E2,
                                               "request_id": None, "tipo": "abrir_app", "payload": {},
                                               "estado": "aguardando", "criado_em": nuvem.relogio().isoformat()})
    assert _trabalho(nuvem, pc_b["pc_id"], HB) is None
    _chave_geral(nuvem, True)
    r = nuvem.cli.put(f"/v1/pcs/{pc_b['pc_id']}/permissao", json={"permitido": True}, headers=HB)
    assert r.json()["habilitado"] is True
    assert _trabalho(nuvem, pc_b["pc_id"], HB)["id"] == 99


def test_pc_sem_permissao_nao_recebe(nuvem):  # noqa: F811
    pc = _pc(nuvem, HA, permitir=False)
    maos = maos_de(nuvem.app)
    with pytest.raises(MaosErro):
        maos.criar_trabalho_pc(A, E, "REQ-20261204-0003", "abrir_app", {"app": "x"})
    nuvem.falso.tabela("trabalhos_pc").append({"id": 50, "pc_id": pc["pc_id"], "dono": A, "espaco": E,
                                               "request_id": None, "tipo": "abrir_app", "payload": {},
                                               "estado": "aguardando", "criado_em": nuvem.relogio().isoformat()})
    assert _trabalho(nuvem, pc["pc_id"], HA) is None
    assert nuvem.falso.tabela("trabalhos_pc")[0]["estado"] == "aguardando"


def test_entrega_um_por_vez(nuvem):  # noqa: F811
    pc = _pc(nuvem, HA)
    maos = maos_de(nuvem.app)
    t1 = maos.criar_trabalho_pc(A, E, "REQ-20261204-0004", "abrir_app", {"app": "um"})
    t2 = maos.criar_trabalho_pc(A, E, "REQ-20261204-0005", "abrir_app", {"app": "dois"})
    primeiro = _trabalho(nuvem, pc["pc_id"], HA)
    assert primeiro == {"id": t1, "request_id": "REQ-20261204-0004", "tipo": "abrir_app", "payload": {"app": "um"}}
    assert _trabalho(nuvem, pc["pc_id"], HA)["id"] == t2
    assert _trabalho(nuvem, pc["pc_id"], HA) is None
    linha_pc = nuvem.falso.tabela("pcs")[0]
    assert linha_pc.get("visto_em")
    # resultado
    r = nuvem.cli.post(f"/v1/pcs/{pc['pc_id']}/trabalho/{t1}/resultado",
                       json={"ok": True, "resumo": "Abri o programa.", "detalhes": {"programa": "um"}}, headers=HA)
    assert r.status_code == 204
    t = next(x for x in nuvem.falso.tabela("trabalhos_pc") if x["id"] == t1)
    assert t["estado"] == "feito" and t["resumo"] == "Abri o programa."
    op = nuvem.falso.tabela("registro_operacao")[-1]
    assert op["tipo"] == "maos_locais" and op["situacao"] == "ok" and op["dono"] == A
    assert nuvem.falso.tabela("registro_auditoria")[-1]["acao"] == "maos_locais"
    # devolver de novo, ou de trabalho de outro: não existe
    assert nuvem.cli.post(f"/v1/pcs/{pc['pc_id']}/trabalho/{t1}/resultado",
                          json={"ok": True, "resumo": "de novo"}, headers=HA).status_code == 404
    assert nuvem.cli.post(f"/v1/pcs/{pc['pc_id']}/trabalho/{t2}/resultado",
                          json={"ok": False, "resumo": "x"}, headers=HB).status_code == 404


def test_payload_grande_recusado(nuvem):  # noqa: F811
    _pc(nuvem, HA)
    with pytest.raises(MaosErro):
        maos_de(nuvem.app).criar_trabalho_pc(A, E, "REQ-20261204-0006", "abrir_app", {"x": "y" * 17000})


# ---------------------------------------------------------------- admin
def test_admin_config_so_admin_403(nuvem):  # noqa: F811
    for metodo, corpo in (("get", None), ("put", {"maos_locais_todos": True})):
        r = nuvem.cli.request(metodo.upper(), "/v1/admin/config", json=corpo, headers=HB)
        assert r.status_code == 403 and r.json()["codigo"] == "sem_permissao"
    assert nuvem.cli.get("/v1/admin/config", headers=HA).json() == {"maos_locais_todos": False}
    _chave_geral(nuvem, True)
    assert nuvem.cli.get("/v1/admin/config", headers=HA).json() == {"maos_locais_todos": True}
    aud = nuvem.falso.tabela("registro_auditoria")[-1]
    assert aud["acao"] == "config_admin" and aud["dono"] == A
    assert nuvem.cli.put("/v1/admin/config", json={"maos_locais_todos": True, "outra": 1},
                         headers=HA).status_code == 400


# ---------------------------------------------------------------- PC desligado
def test_aviso_pc_desligado_uma_vez(nuvem):  # noqa: F811
    avisos = []

    class Avisador:
        def avisar(self, dono, titulo, texto, dados=None):
            avisos.append((dono, titulo, texto))
            return 1

    _pc(nuvem, HA)
    maos = maos_de(nuvem.app)
    maos.criar_trabalho_pc(A, E, "REQ-20261204-0007", "abrir_app", {"app": "x"})
    maos.rodada_pc_desligado(Avisador())
    assert avisos == []                         # recém-criado: ainda não
    nuvem.relogio.andar(minutes=11)
    maos.rodada_pc_desligado(Avisador())
    maos.rodada_pc_desligado(Avisador())
    assert len(avisos) == 1
    assert avisos[0][0] == A and "PC parece desligado" in avisos[0][1] + avisos[0][2]
    assert "desligado" in nuvem.falso.tabela("registro_operacao")[-1]["resumo"]


def test_aviso_pc_desligado_sem_push_ainda_anota(nuvem):  # noqa: F811
    _pc(nuvem, HA)
    maos = maos_de(nuvem.app)
    maos.criar_trabalho_pc(A, E, "REQ-20261204-0008", "abrir_app", {"app": "x"})
    nuvem.relogio.andar(minutes=11)
    maos.rodada_pc_desligado(None)
    assert "desligado" in nuvem.falso.tabela("registro_operacao")[-1]["resumo"]
