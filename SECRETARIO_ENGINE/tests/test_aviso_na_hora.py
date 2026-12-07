"""P-53 (30/11/2026): lembrete com hora sem Google Agenda (instalação da Renata).
Com o módulo agenda desligado, nada vai ao Google: o item fica na lista com a hora, e o módulo lista avisa no
Telegram quando a hora chega, uma vez só. Com a agenda ligada (a sua instalação), nada muda."""
import threading
from datetime import date

import pytest

from app.config import carregar_config
from app.core.contracts import Status, TaskType
from app.lista.lista_dia import ListaDia
from app.modulos.base import Ligacoes
from app.motor import montar
from tests.fakes.servicos_falsos import ServidorFalso, integracoes_falsas


def _cfg(tmp_path, **extra):
    return carregar_config(arquivo=tmp_path / "nao_existe.toml",
                           sobrescrever={"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"),
                                         "intervalo_ciclo_s": 0.05, "p2_autoaprovado": False,
                                         "tradutor_livre": False, "conversa_ligada": False, "triagem_email": False,
                                         "resumo_manha_hora": "", "limpeza_cache_hora": "", "vigia_ligado": False,
                                         **extra})


def _pedir(m, tipo, payload):
    req = m.estado.criar(tipo, payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    return m.estado.carregar(req.request_id)


def _ligar_lista(m):
    avisos: list[str] = []
    mod = next(x for x in m.modulos if x.nome == "lista")
    mod.ligar(Ligacoes(avisar_dono=avisos.append, anotar_resultado=lambda *a: None, parar=threading.Event()))
    return mod, avisos


@pytest.fixture
def sem_agenda(tmp_path, relogio):  # relógio: 24/11/2026 21:00
    srv = ServidorFalso()
    integ, _ = integracoes_falsas(srv)
    m = montar(_cfg(tmp_path, modulos_desligados=["agenda", "vigia"]), relogio=relogio, integracoes=integ)
    return m, srv


def test_lembrete_com_hora_sem_agenda_nao_vai_ao_google_e_avisa_na_hora(sem_agenda, relogio):
    m, srv = sem_agenda
    mod, avisos = _ligar_lista(m)
    d = m.roteador.decidir("/lembrete 22h dar comida pro cachorro")
    r = _pedir(m, d.task_type, d.payload)
    assert r.status is Status.COMPLETED, r.error
    assert srv.eventos == {}  # nada no Google
    assert r.result["message"] == "Anotei pra hoje às 22:00: dar comida pro cachorro. Te aviso aqui no Telegram na hora"
    [item] = m.lista.abertos()
    assert item.hora == "22:00" and item.texto == "dar comida pro cachorro (às 22:00)"

    mod.rodada()  # 21:00: ainda não
    assert avisos == []
    relogio.andar(minutes=60)  # 22:00
    mod.rodada()
    assert avisos == ["⏰ Lembrete: dar comida pro cachorro (às 22:00)\nQuando fizer, me diga \"fiz\"."]
    mod.rodada()  # nunca repete
    assert len(avisos) == 1
    assert m.lista.abertos()[0].avisado  # o item continua na lista, só marcado como avisado


def test_motor_desligado_na_hora_avisa_ao_voltar_dizendo_a_hora_certa(sem_agenda, relogio):
    m, _ = sem_agenda
    mod, avisos = _ligar_lista(m)
    _pedir(m, TaskType.CREATE_REMINDER, {"description": "ligar pra mãe", "date": "2026-11-24", "time": "21:30"})
    relogio.andar(hours=1)  # 22:00, meia hora depois
    mod.rodada()
    assert avisos == ["⏰ Lembrete (era às 21:30): ligar pra mãe (às 21:30)\nQuando fizer, me diga \"fiz\"."]


def test_atrasado_de_outro_dia_nao_toca(sem_agenda, relogio):
    m, _ = sem_agenda
    mod, avisos = _ligar_lista(m)
    _pedir(m, TaskType.CREATE_REMINDER, {"description": "pagar boleto", "date": "2026-11-24", "time": "23:00"})
    relogio.andar(days=1, hours=3)  # 26/11 00:00... já é outro dia
    mod.rodada()
    assert avisos == []


def test_feito_ou_apagado_antes_da_hora_nao_toca(sem_agenda, relogio):
    m, _ = sem_agenda
    mod, avisos = _ligar_lista(m)
    _pedir(m, TaskType.CREATE_REMINDER, {"description": "tirar o lixo", "date": "2026-11-24", "time": "21:30"})
    _pedir(m, TaskType.LISTA_CONCLUIR, {"buscas": ["lixo"]})
    relogio.andar(hours=1)
    mod.rodada()
    assert avisos == []


def test_repetir_sem_agenda_avisa_todo_dia(sem_agenda, relogio):
    m, srv = sem_agenda
    mod, avisos = _ligar_lista(m)
    d = m.roteador.decidir("tomar remédio todo dia às 22h")
    r = _pedir(m, d.task_type, d.payload)
    assert r.status is Status.COMPLETED, r.error
    assert srv.eventos == {}
    assert r.result["message"] == ("🔁 todo dia às 22:00: tomar remédio. Entra sozinho na lista. "
                                   "Te aviso aqui no Telegram na hora.")
    relogio.andar(hours=1)
    mod.rodada()
    assert len(avisos) == 1 and "tomar remédio" in avisos[0]
    relogio.andar(days=1)  # dia seguinte, 22:00: entra na lista e toca de novo
    mod.rodada()
    assert len(avisos) == 2


def test_ajuda_fala_do_aviso_e_nao_do_google(sem_agenda):
    m, _ = sem_agenda
    mod = next(x for x in m.modulos if x.nome == "lista")
    linhas = " ".join(c.ajuda for c in mod.comandos)
    assert "Google" not in linhas and "aviso aqui no Telegram na hora" in linhas


def test_com_agenda_nada_muda(cfg, relogio):
    srv = ServidorFalso()
    integ, _ = integracoes_falsas(srv)
    m = montar(cfg, relogio=relogio, integracoes=integ)
    mod, avisos = _ligar_lista(m)
    r = _pedir(m, TaskType.CREATE_REMINDER, {"description": "x", "date": "2026-11-24", "time": "21:30"})
    assert r.status is Status.COMPLETED and len(srv.eventos) == 1  # o alarme é o do Google
    relogio.andar(hours=1)
    mod.rodada()
    assert avisos == []


def test_adiar_faz_o_aviso_valer_no_dia_novo(tmp_path, relogio):
    lista = ListaDia(tmp_path)
    agora = relogio()
    [i] = lista.adicionar(["consulta"], agora.date(), "REQ-1", agora, hora="20:00")
    assert [x.id for x in lista.para_avisar(agora)] == [i.id]
    lista.marcar_avisado(i.id, agora)
    assert lista.para_avisar(agora) == []
    lista.adiar(i.id, date(2026, 11, 25), "REQ-2")
    relogio.andar(days=1)
    assert [x.id for x in lista.para_avisar(relogio())] == [i.id]


def test_item_antigo_sem_hora_continua_abrindo(tmp_path):
    lista = ListaDia(tmp_path)
    (tmp_path / "lista_dia.json").write_text(
        '{"proximo_id": 2, "itens": [{"id": 1, "texto": "pão", "dia": "2026-11-24", "status": "aberta", '
        '"criada": "2026-11-24T08:00:00-03:00", "feita_em": null, "req": "R", "ultimo_req": "R"}]}', encoding="utf-8")
    [i] = lista.abertos()
    assert i.hora == "" and i.avisado == ""
