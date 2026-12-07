"""Tela Agenda do app do PC (06/12/2026): GET /agenda junta Google + tarefas com hora + prazos de metas;
POST /agenda marca um compromisso pelo pedido de lembrete (P1). O Google é sempre o falso dos testes."""
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

import app.api.porta as mod_porta
from app.api.porta import NovoCompromisso, MoverErro, agenda, criar_app, criar_compromisso
from app.core.contracts import TaskType
from app.integrations.base import IntegracaoErro
from app.lista.lista_dia import ListaDia
from app.metas.caderno import CadernoMetas
from app.motor import montar
from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas

PORTA = 8766
SENHA = "p" * 43
HOJE = date(2026, 12, 7)
QUANDO = datetime(2026, 12, 7, 8, 0)


def _google(cfg, conectado=True):
    servidor = ServidorFalso()
    integ, _ = integracoes_falsas(servidor, conectado=conectado, fuso_nome=cfg.fuso_nome)
    return servidor, integ["agenda"]


def _evento(servidor, id_, titulo, inicio, fim):
    campo = (lambda v: {"date": v}) if len(inicio) == 10 else (lambda v: {"dateTime": v})
    servidor.eventos[id_] = {"id": id_, "summary": titulo, "start": campo(inicio), "end": campo(fim),
                             "status": "confirmed"}


# ---------------------------------------------------------------- leitura
def test_junta_google_tarefas_com_hora_e_prazos_de_metas(cfg):
    servidor, google = _google(cfg)
    _evento(servidor, "ev1", "Reunião com o contador", "2026-12-08T14:00:00-03:00", "2026-12-08T15:00:00-03:00")
    _evento(servidor, "ev2", "Viagem", "2026-12-09", "2026-12-11")  # dia inteiro, 2 dias (fim exclusivo)
    lista = ListaDia(cfg.pasta_estado)
    lista.adicionar(["ligar para o banco"], date(2026, 12, 8), "REQ-1", QUANDO, hora="09:30")
    lista.adicionar(["tarefa sem hora"], date(2026, 12, 8), "REQ-2", QUANDO)
    [feita] = lista.adicionar(["já feita"], date(2026, 12, 8), "REQ-3", QUANDO, hora="10:00")
    lista.concluir(feita.id, "REQ-4", QUANDO)
    CadernoMetas(cfg.pasta_estado).criar("Ler 12 livros", 12, "livros", "2026-12-10", "REQ-5", QUANDO)

    d = agenda(cfg, "2026-12-07", 7, google=google, hoje=HOJE)

    assert d["de"] == "2026-12-07" and d["ate"] == "2026-12-13" and d["google"]["situacao"] == "ok"
    resumo = [(x["dia"], x["hora"], x["origem"], x["titulo"]) for x in d["itens"]]
    assert resumo == [
        ("2026-12-08", "09:30", "tarefa", "ligar para o banco"),
        ("2026-12-08", "14:00", "google", "Reunião com o contador"),
        ("2026-12-09", "", "google", "Viagem"),
        ("2026-12-10", "", "meta", "Prazo da meta: Ler 12 livros"),
        ("2026-12-10", "", "google", "Viagem"),
    ]
    reuniao = d["itens"][1]
    assert reuniao["ate"] == "15:00" and reuniao["dia_todo"] is False


def test_fora_da_janela_nao_aparece(cfg):
    servidor, google = _google(cfg)
    _evento(servidor, "ev1", "Semana que vem", "2026-12-20T10:00:00-03:00", "2026-12-20T11:00:00-03:00")
    ListaDia(cfg.pasta_estado).adicionar(["depois"], date(2026, 12, 20), "REQ-1", QUANDO, hora="08:00")
    assert agenda(cfg, "2026-12-07", 7, google=google, hoje=HOJE)["itens"] == []


def test_sem_google_conectado_mostra_o_resto_e_avisa(cfg):
    _servidor, google = _google(cfg, conectado=False)
    ListaDia(cfg.pasta_estado).adicionar(["dentista"], HOJE, "REQ-1", QUANDO, hora="16:00")
    d = agenda(cfg, None, 1, google=google, hoje=HOJE)
    assert d["google"]["situacao"] == "desconectado" and "Conecte" in d["google"]["frase"]
    assert [x["titulo"] for x in d["itens"]] == ["dentista"]


class GoogleQuebrado:
    def conectada(self):
        return True

    def eventos(self, *a, **k):
        raise IntegracaoErro("rede", "caiu")


def test_google_com_erro_nao_derruba_a_tela(cfg):
    ListaDia(cfg.pasta_estado).adicionar(["dentista"], HOJE, "REQ-1", QUANDO, hora="16:00")
    d = agenda(cfg, None, 1, google=GoogleQuebrado(), hoje=HOJE)
    assert d["google"]["situacao"] == "erro"
    assert [x["titulo"] for x in d["itens"]] == ["dentista"]


@pytest.mark.parametrize("de,dias", [("2026-13-01", 7), ("amanha", 7), (None, 0), (None, 43)])
def test_entrada_invalida(cfg, de, dias):
    with pytest.raises(MoverErro) as e:
        agenda(cfg, de, dias, google=GoogleQuebrado(), hoje=HOJE)
    assert e.value.status == 422


# ---------------------------------------------------------------- criar
def _corpo(**k):
    return NovoCompromisso(**{"titulo": "Dentista", "dia": "2026-12-08", "hora": "16:00", "chave": "gesto-1234",
                              **k})


def test_criar_vira_pedido_de_lembrete(cfg):
    pedidos = []
    r = criar_compromisso(cfg, _corpo(titulo="  Dentista   do Pedro "),
                          fazer=lambda c, t, p, k: pedidos.append((t, p, k)) or {"ok": True}, hoje=HOJE)
    assert r == {"ok": True}
    assert pedidos == [(TaskType.CREATE_REMINDER, {"description": "Dentista do Pedro", "date": "2026-12-08",
                                                    "time": "16:00"}, "app-agenda-gesto-1234")]


def test_criar_em_dia_que_ja_passou_e_recusado(cfg):
    with pytest.raises(MoverErro) as e:
        criar_compromisso(cfg, _corpo(dia="2026-12-06"), fazer=lambda *a: {}, hoje=HOJE)
    assert e.value.status == 409


@pytest.mark.parametrize("campo", [{"hora": "25:00"}, {"dia": "08/12/2026"}, {"titulo": ""}, {"chave": "x"}])
def test_criar_com_campo_errado_e_recusado(campo):
    with pytest.raises(ValueError):
        _corpo(**campo)


# ---------------------------------------------------------------- de ponta a ponta (porta + motor + Google falso)
@pytest.fixture
def mundo(cfg, relogio, monkeypatch):
    """Motor e porta com o MESMO Google falso conectado; o motor gira quando a porta espera o pedido."""
    servidor = ServidorFalso()
    integ, _ = integracoes_falsas(servidor, conectado=True, fuso_nome=cfg.fuso_nome)
    motor = montar(cfg, relogio=relogio, integracoes=integ)
    monkeypatch.setattr(mod_porta, "estado_do_motor", lambda c: {"vivo": True, "batida_ha_s": 1})
    monkeypatch.setattr(mod_porta, "agora", lambda fuso: motor.relogio())

    def girar(estado, rid, ate_s):
        for _ in range(8):
            motor.orquestrador.ciclo()
        return estado.carregar(rid)

    monkeypatch.setattr(mod_porta, "esperar_fim", girar)
    cliente = TestClient(criar_app(cfg, PORTA, SENHA, google=integ["agenda"]), base_url=f"http://127.0.0.1:{PORTA}")
    return cliente, servidor, motor


def _com_senha():
    return {"Authorization": f"Bearer {SENHA}"}


def test_marcar_pela_tela_cria_no_google_e_aparece_uma_vez(mundo):
    cliente, servidor, motor = mundo
    amanha = (motor.relogio().date().toordinal() + 1)
    dia = date.fromordinal(amanha).isoformat()
    corpo = {"titulo": "Dentista", "dia": dia, "hora": "16:00", "chave": "gesto-abcdef12"}
    r = cliente.post("/agenda", json=corpo, headers=_com_senha())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["status"] == "completed", d
    assert motor.estado.carregar(d["pedido"]).evidence.verified
    assert [e["summary"] for e in servidor.eventos.values()] == ["Dentista"]

    # tocar de novo (mesma chave) não cria outro
    assert cliente.post("/agenda", json=corpo, headers=_com_senha()).json()["pedido"] == d["pedido"]
    assert len(servidor.eventos) == 1

    lida = cliente.get(f"/agenda?de={dia}&dias=1", headers=_com_senha())
    assert lida.status_code == 200, lida.text
    itens = lida.json()["itens"]
    assert [(x["origem"], x["titulo"], x["hora"]) for x in itens] == [("google", "Dentista", "16:00")]


def test_rotas_pedem_a_senha(mundo):
    cliente, _servidor, _motor = mundo
    assert cliente.get("/agenda").status_code == 401
    assert cliente.post("/agenda", json={}).status_code == 401


def test_post_sem_json_e_recusado(mundo):
    cliente, _servidor, _motor = mundo
    r = cliente.post("/agenda", content="titulo=x", headers={**_com_senha(), "Content-Type": "text/plain"})
    assert r.status_code in (415, 422)
