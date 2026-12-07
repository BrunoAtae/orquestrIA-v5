"""P-55 etapa 2 (pedido da Renata, 30/11/2026): ⏸️ em espera (com motivo) e prioridade 🔴🟡🟢."""
import threading

import pytest

from app.core.contracts import Status, TaskType
from app.core.router import NovoPedido
from app.lista.prioridade import entender, extrair
from app.modulos.base import Ligacoes


def _pedir(m, frase, ok=True):
    d = m.roteador.decidir(frase)
    assert isinstance(d, NovoPedido), (frase, d)
    req = m.estado.criar(d.task_type, d.payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    r = m.estado.carregar(req.request_id)
    if ok:
        assert r.status is Status.COMPLETED, (frase, r.error)
    return r


def _item(m, palavra):
    return next(i for i in m.lista.itens() if palavra in i.texto)


@pytest.mark.parametrize("texto,esperado", [
    ("urgente pagar boleto", ("pagar boleto", "alta")),
    ("pagar boleto urgente", ("pagar boleto", "alta")),
    ("🔴 ligar pro médico", ("ligar pro médico", "alta")),
    ("organizar o armário sem pressa", ("organizar o armário", "baixa")),
    ("🟡 lavar o quintal", ("lavar o quintal", "media")),
    ("lavar as toalhas", ("lavar as toalhas", "")),
])
def test_marca_de_prioridade_no_texto(texto, esperado):
    assert extrair(texto) == esperado


def test_palavras_de_prioridade():
    assert entender("Alta") == "alta" and entender("urgente") == "alta" and entender("🟢") == "baixa"
    assert entender("média") == "media" and entender("nenhuma") == "" and entender("xpto") is None


@pytest.mark.parametrize("frase,tipo,payload", [
    ("deixa consertar a máquina em espera esperando o técnico", TaskType.LISTA_ESPERA,
     {"busca": "consertar a máquina", "motivo": "esperando o técnico"}),
    ("a costura tá em espera porque falta linha", TaskType.LISTA_ESPERA,
     {"busca": "costura", "motivo": "porque falta linha"}),
    ("pausa o bolo em espera", TaskType.LISTA_ESPERA, {"busca": "bolo", "motivo": ""}),
    ("retoma consertar a máquina", TaskType.LISTA_ESPERA, {"busca": "consertar a máquina", "retomar": True}),
    ("tira a costura da espera", TaskType.LISTA_ESPERA, {"busca": "costura", "retomar": True}),
    ("pagar o boleto é urgente", TaskType.LISTA_PRIORIDADE, {"busca": "pagar o boleto", "prioridade": "alta"}),
    ("organizar o armário pode esperar", TaskType.LISTA_PRIORIDADE, {"busca": "organizar o armário", "prioridade": "baixa"}),
    ("/prioridade boleto | média", TaskType.LISTA_PRIORIDADE, {"busca": "boleto", "prioridade": "media"}),
    ("/urgente boleto", TaskType.LISTA_PRIORIDADE, {"busca": "boleto", "prioridade": "alta"}),
])
def test_frases_e_comandos(motor, frase, tipo, payload):
    d = motor.roteador.decidir(frase)
    assert isinstance(d, NovoPedido) and d.task_type is tipo and d.payload == payload, d


def test_anota_com_sem_pressa_e_tarefa_nova_com_prioridade(motor):
    r = _pedir(motor, "anota lavar as toalhas; urgente pagar o boleto; organizar o armário sem pressa")
    assert r.result["message"] == "Anotei na lista (hoje): lavar as toalhas; 🔴 pagar o boleto; 🟢 organizar o armário"
    assert [i.prioridade for i in motor.lista.abertos()] == ["", "alta", "baixa"]


def test_hoje_mostra_espera_e_prioridade(motor):
    _pedir(motor, "anota lavar as toalhas; organizar o armário sem pressa; consertar a máquina")
    _pedir(motor, "lavar as toalhas é urgente")
    _pedir(motor, "deixa consertar a máquina em espera esperando o técnico")
    t = motor.roteador.decidir("hoje").texto
    assert "☐ PENDENTES DE HOJE · 2\n   ☐ 🔴 lavar as toalhas\n   ☐ 🟢 organizar o armário" in t  # 🔴 primeiro
    assert "⏸️ EM ESPERA · 1\n   ⏸️ consertar a máquina  ‹esperando o técnico›" in t
    _pedir(motor, "retoma consertar a máquina")
    t = motor.roteador.decidir("hoje").texto
    assert "EM ESPERA" not in t and "☐ consertar a máquina" in t
    assert _item(motor, "máquina").espera == ""


def test_retomar_o_que_nao_estava_em_espera_falha_sem_mexer(motor):
    _pedir(motor, "anota consertar a máquina")
    r = _pedir(motor, "retoma consertar a máquina", ok=False)
    assert r.status is Status.FAILED and "não estava em espera" in r.error.message


def test_em_espera_nao_toca_aviso_de_hora(tmp_path, relogio):
    from app.config import carregar_config
    from app.motor import montar
    cfg = carregar_config(arquivo=tmp_path / "x.toml", sobrescrever={
        "vault": str(tmp_path / "v"), "pasta_privada": str(tmp_path / "p"), "tradutor_livre": False,
        "conversa_ligada": False, "triagem_email": False, "resumo_manha_hora": "", "limpeza_cache_hora": "",
        "vigia_ligado": False, "modulos_desligados": ["agenda", "vigia"]})
    m = montar(cfg, relogio=relogio)
    avisos = []
    mod = next(x for x in m.modulos if x.nome == "lista")
    mod.ligar(Ligacoes(avisar_dono=avisos.append, anotar_resultado=lambda *a: None, parar=threading.Event()))
    _pedir(m, "/lembrete 22h ligar pro pintor")
    _pedir(m, "/espera pintor | esperando ele mandar o orçamento")
    relogio.andar(hours=1)
    mod.rodada()
    assert avisos == []


def test_fiz_vale_para_item_em_espera(motor):
    _pedir(motor, "anota consertar a máquina")
    _pedir(motor, "/espera máquina | técnico")
    _pedir(motor, "fiz a máquina")
    assert motor.lista.abertos() == []
