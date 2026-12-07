"""F7, Tarefa 6: prova ponta a ponta das integrações, com o servidor montado igual ao Railway (montar_nuvem).

De mentira: Supabase, login, Google e Spotify (WebFalsa). O resto é de verdade: API, motor, conversa do Secretário,
cofre cifrado, OAuth web, Agenda e Spotify.
"""
from tests.armazens import B
from tests.nuvem_f7 import conectar, srv  # noqa: F401 - fixture
from tests.nuvem_api import HA, HB, A

EVENTO = {"id": "ev1", "summary": "Dentista", "status": "confirmed",
          "start": {"dateTime": "2026-12-05T09:00:00-03:00"}, "end": {"dateTime": "2026-12-05T10:00:00-03:00"}}


def test_prova_integracoes_ponta_a_ponta(srv):  # noqa: F811
    # A conecta o Google pelo navegador
    assert "Pronto" in conectar(srv, HA).text
    assert srv.cli.get("/v1/integracoes", headers=HA).json()[0]["provedor"] == "google"
    srv.web.agenda[A] = [EVENTO]

    # "o que tenho amanhã?" lê a agenda DE A
    assert "09:00 Dentista" in srv.mensagem("o que tenho amanhã?").result["resposta"]
    # B, sem conexão, recebe "conecte sua conta"
    assert "Conecte sua conta Google" in srv.mensagem("o que tenho amanhã?", cab=HB).result["resposta"]

    # A desconecta: cofre de A vazio e auditoria
    assert srv.cli.delete("/v1/integracoes/google", headers=HA).status_code == 204
    assert [x for x in srv.falso.tabela("credenciais_integracao") if x["dono"] == A] == []
    assert any(x["acao"] == "desconectou" and x["dono"] == A for x in srv.falso.tabela("registro_auditoria"))
    assert "Conecte sua conta Google" in srv.mensagem("o que tenho amanhã?").result["resposta"]

    # A conecta o Spotify e pede a playlist em português comum
    assert "Pronto" in conectar(srv, HA, "spotify").text
    srv.web.playlists[A] = [{"name": "Esquenta Sertanejo", "uri": "spotify:playlist:sert"}]
    srv.web.playlists[B] = [{"name": "Esquenta Sertanejo de B", "uri": "spotify:playlist:b"}]
    srv.web.aparelhos[A] = [{"id": "cel-a", "name": "Celular", "is_active": True}]
    assert "Vou tocar" in srv.mensagem("toca esquenta sertanejo").result["resposta"]
    srv.girar()
    assert srv.web.tocando[A]["context_uri"] == "spotify:playlist:sert" and B not in srv.web.tocando

    # nenhum token em lugar nenhum que o app ou a Central mostram
    import json
    tudo = json.dumps([srv.falso.tabela("registro_operacao"), srv.falso.tabela("registro_auditoria"),
                       srv.falso.tabela("conexoes"), srv.cli.get("/v1/integracoes", headers=HA).json()], default=str)
    assert not any(t in tudo for t in [*srv.web.refresh, *srv.web.acesso, "gsegredo", "ssegredo"])
