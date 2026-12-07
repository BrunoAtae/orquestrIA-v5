"""Encaixe de módulos (29/11/2026): toda função nova entra num arquivo de app/modulos/. Estes testes conferem que
nenhum pedaço ficou faltando, para qualquer tipo de pedido, e que o encaixe recusa repetição."""
import threading

import pytest

from app.config import carregar_config
from app.core.contracts import TaskType
from app.core.permissions import REGRAS
from app.core.router import NovoPedido, Roteador
from app.modulos import CATALOGO, Comando, Horario, Ligacoes, Modulo, Tipo, horarios, instalar, ligar, rodadas
from app.motor import montar
from app.telegram.textos import nomes_dos_tipos, tipos_simples
from app.workers.apagador import Apagador, Item, motivo_protegido


# ---------------------------------------------------------------- completude: cada tipo tem tudo
def test_todo_tipo_tem_tarefa_nivel_e_nome(motor):
    tarefas = motor.orquestrador.executor.tarefas
    for tipo in TaskType:
        assert tipo in tarefas, f"{tipo.value}: sem tarefa no motor"
        assert tipo in REGRAS, f"{tipo.value}: sem nível em permissions.py"
        assert tipo.value in nomes_dos_tipos(), f"{tipo.value}: sem nome legível em textos.py ou no módulo"


def test_todo_tipo_de_modulo_esta_declarado_uma_vez_so():
    vistos = [t.tipo for cls in CATALOGO for t in cls.tipos]
    assert len(vistos) == len(set(vistos))
    nomes = [c.nome for cls in CATALOGO for c in cls.comandos]
    assert len(nomes) == len(set(nomes))


def test_comandos_dos_modulos_entram_no_roteador_e_na_ajuda(motor):
    ajuda = motor.roteador.texto_ajuda()
    for cls in CATALOGO:
        for c in cls.comandos:
            assert c.nome in motor.roteador.comandos
            if c.ajuda:
                assert c.ajuda in ajuda
            for a in c.atalhos:
                assert isinstance(motor.roteador.decidir(a), NovoPedido), f"palavra '{a}' não levou a pedido"
        for t in cls.tipos:
            assert (t.tipo.value in tipos_simples()) is t.simples


def test_conversa_aceita_e_conhece_os_comandos_dos_modulos(tmp_path, relogio):
    cfg = carregar_config(arquivo=tmp_path / "nao_existe.toml",
                          sobrescrever={"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"),
                                        "tradutor_livre": False, "triagem_email": False, "vigia_ligado": False,
                                        "conversa_ligada": True, "porta_palpite": False,
                                        "resumo_manha_hora": "", "limpeza_cache_hora": ""})
    m = montar(cfg, relogio=relogio, cli=object())  # o Claude não é chamado ao montar
    for cls in CATALOGO:
        for c in cls.comandos:
            assert c.nome in m.conversa.aceitos, f"/{c.nome}: a IA sugeriria e o motor descartaria"
            if c.ajuda:  # um apelido sem linha de ajuda (ex.: /pesquisar) não aparece no texto da IA
                assert f"/{c.nome}" in m.conversa.sistema


# ---------------------------------------------------------------- o encaixe recusa o que está errado
class _Falso(Modulo):
    nome = "falso"
    tipos = (Tipo(TaskType.TEST_READ, "teste"),)
    comandos = (Comando("falso", lambda r: NovoPedido(TaskType.TEST_READ, {})),)

    def tarefas(self):
        return {TaskType.TEST_READ: object()}


def test_tipo_que_ja_tem_tarefa_e_recusado():
    with pytest.raises(ValueError, match="já tem tarefa"):
        instalar([_Falso()], {TaskType.TEST_READ: object()}, Roteador())


def test_comando_repetido_e_recusado():
    r = Roteador()
    instalar([_Falso()], {}, r)
    with pytest.raises(ValueError, match="já existe"):
        instalar([_Falso()], {}, r)


def test_tarefa_fora_da_ficha_e_recusada():
    class Torto(_Falso):
        def tarefas(self):
            return {TaskType.TEST_ECHO: object()}
    with pytest.raises(ValueError, match="não está em `tipos`"):
        instalar([Torto()], {}, Roteador())


def test_palavra_solta_que_ja_leva_a_outro_comando_e_recusada():
    with pytest.raises(ValueError, match="já leva para"):
        Roteador().registrar("outro", lambda r: None, atalhos=("ajuda",))  # "ajuda" é atalho do núcleo


def test_ligar_entrega_o_telegram_ao_vigia_do_jogo(motor):
    jogos = next(m for m in motor.modulos if m.nome == "jogos")
    avisos, notas = [], []
    ligar(motor.modulos, Ligacoes(avisar_dono=avisos.append, anotar_resultado=lambda rid, t: notas.append(rid),
                                  parar=threading.Event()))
    jogos.tarefa.avisar("REQ-20261129-0001", "oi")
    assert avisos == ["oi"] and notas == ["REQ-20261129-0001 (vigia do jogo)"]


# ---------------------------------------------------------------- apagador: as pastas da configuração
def test_pasta_da_configuracao_fica_protegida(tmp_path):
    vault = tmp_path / "MeuVault"
    (vault / "01_MEMORIA").mkdir(parents=True)
    assert motivo_protegido((vault / "01_MEMORIA").resolve()) is None          # sem a configuração: nada
    assert motivo_protegido((vault / "01_MEMORIA").resolve(), [vault])          # com ela: protegida
    r = Apagador(popup=False, protegidas=[vault], rodar=lambda *a, **k: 1 / 0).executar(
        [Item("pasta", str(vault / "01_MEMORIA"))])
    assert (vault / "01_MEMORIA").exists() and r["apagados"] == [] and "protegido" in r["nao_apagados"][0]


def test_motor_protege_o_vault_da_configuracao(motor, cfg):
    assert motor.apagador.protegidas and cfg.vault in motor.apagador.protegidas


# ---------------------------------------------------------------- horários (o Agendador lê das fichas)
def test_horario_de_tipo_fora_da_ficha_e_recusado():
    class Fora(_Falso):
        def horarios(self):
            return (Horario("x", TaskType.TEST_ECHO, "05:00"),)
    with pytest.raises(ValueError, match="não está em `tipos`"):
        horarios([Fora()])


def test_horario_com_chave_repetida_e_recusado():
    class Dois(_Falso):
        def horarios(self):
            return (Horario("x", TaskType.TEST_READ, "05:00"),)
    with pytest.raises(ValueError, match="chave repetida"):
        horarios([Dois()], [Horario("x", TaskType.TEST_READ, "06:00")])


def _cfg(tmp_path, **mais):
    base = {"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"), "tradutor_livre": False,
            "triagem_email": False, "vigia_ligado": False}
    return carregar_config(arquivo=tmp_path / "nao_existe.toml", sobrescrever={**base, **mais})


def test_agendador_le_resumo_e_limpeza_mesmo_com_rotinas_desligadas(tmp_path, relogio):
    m = montar(_cfg(tmp_path, rotinas_agendadas=False, resumo_manha_hora="05:00", limpeza_cache_hora="10:00"),
               relogio=relogio)
    por_chave = {h.chave: h for h in m.agendador.horarios}
    assert por_chave["resumo"].tipo is TaskType.RESUMO_DIA and por_chave["resumo"].hora == "05:00"
    assert por_chave["cache"].tipo is TaskType.LIMPAR_CACHE and por_chave["cache"].dia_semana == 0
    assert next(x for x in m.modulos if x.nome == "rotinas").ligadas is False


def test_horario_vazio_na_config_desliga(tmp_path, relogio):
    m = montar(_cfg(tmp_path, resumo_manha_hora="", limpeza_cache_hora="", aprendizado_hora=""), relogio=relogio)
    assert m.agendador.horarios == ()


# ---------------------------------------------------------------- vigia: módulo sem tipo, roda a cada volta
class _Gmail:
    def __init__(self):
        self.lista = []

    def caixa(self, q, n):
        return self.lista


def test_vigia_e_modulo_e_avisa_pela_rodada(tmp_path):
    from datetime import datetime
    from app.modulos.vigia import ModuloVigia
    from app.workers.vigia import Vigia
    gmail = _Gmail()
    hora = {"t": datetime(2026, 11, 30, 9, 0)}
    mod = ModuloVigia(Vigia(tmp_path, lambda: hora["t"], gmail=gmail, a_cada_min=0))
    avisos = []
    mod.rodada()                                   # sem Telegram ligado: não olha nada
    ligar([mod], Ligacoes(avisar_dono=avisos.append, anotar_resultado=lambda r, t: None, parar=threading.Event()))
    rodadas([mod])                                 # primeira olhada: só marca
    gmail.lista = [{"id": "1", "de": "Ana <a@x.com>", "assunto": "Contrato"}]
    rodadas([mod])
    assert len(avisos) == 1 and "Contrato" in avisos[0]


def test_vigia_desligado_na_config(tmp_path, relogio):
    m = montar(_cfg(tmp_path, vigia_ligado=False), relogio=relogio)
    assert next(x for x in m.modulos if x.nome == "vigia").vigia is None


def test_rodada_com_erro_nao_para_os_outros():
    vistos = []

    class Quebra(Modulo):
        nome = "quebra"

        def tarefas(self):
            return {}

        def rodada(self):
            raise RuntimeError("x")

    class Ok(Quebra):
        nome = "ok"

        def rodada(self):
            vistos.append(1)
    rodadas([Quebra(), Ok()])
    assert vistos == [1]


@pytest.mark.parametrize("hora,dia", [("5h", None), ("25:00", None), ("05:00", 7)])
def test_horario_torto_e_recusado_na_montagem(hora, dia):
    class Torto(_Falso):
        def horarios(self):
            return (Horario("x", TaskType.TEST_READ, hora, dia_semana=dia),)
    with pytest.raises(ValueError, match="horário x"):
        horarios([Torto()])


def test_vigia_ligado_na_config_usa_o_gmail_e_a_agenda_do_motor(tmp_path, relogio):
    integ = {"gmail": object(), "agenda": object()}
    m = montar(_cfg(tmp_path, vigia_ligado=True), relogio=relogio, integracoes=integ)
    v = next(x for x in m.modulos if x.nome == "vigia").vigia
    assert v is not None and v.gmail is integ["gmail"] and v.agenda is integ["agenda"]
    assert v.a_cada.total_seconds() == 600 and v.antes.total_seconds() == 1800


# ---------------------------------------------------------------- sem nenhum módulo: só o núcleo e a conversa
def test_sem_modulos_o_motor_sobe_so_com_o_nucleo_e_o_texto_livre_vai_para_a_conversa(tmp_path, relogio):
    from app.core.router import Consultar, Conversar, Responder
    m = montar(_cfg(tmp_path, porta_unica=False), relogio=relogio, catalogo=())
    r = m.roteador
    assert m.modulos == [] and m.agendador.horarios == ()
    assert set(r.comandos) == {"status", "pedidos", "ajuda", "help", "start", "teste", "teste_aprovacao",
                               "autonomia", "novaconversa"}
    for frase in ("hoje", "fiz o pix", "tomar remédio todo dia às 20h", "anota pagar boleto", "como está a faculdade?"):
        assert r.decidir(frase) == Conversar(frase)
    assert r.decidir("status") == Consultar("status")
    assert r.decidir("/hoje") == Responder("Não conheço o comando /hoje. Mande /ajuda.")
    tarefas = {t.value for t in m.orquestrador.executor.tarefas}
    assert tarefas == {"test_echo", "test_read", "test_approval", "autonomia_subir", "autonomia_baixar"}


def test_menu_e_ajuda_mostram_so_o_que_esta_ligado(tmp_path, relogio):
    """P-47: sem o módulo, o botão dele some do menu; a última linha da ajuda diz quem responde o texto livre."""
    from app.core.router import MENU
    vazio = montar(_cfg(tmp_path / "a", porta_unica=False), relogio=relogio, catalogo=()).roteador
    assert vazio.menu() == [["📊 Status"], ["❓ Ajuda"]]
    cheio = montar(_cfg(tmp_path / "b", porta_unica=False), relogio=relogio).roteador
    assert cheio.menu() == MENU
    cheio.conversa_ligada = True
    assert "vai para a conversa" in cheio.texto_ajuda() and "Haiku" not in cheio.texto_ajuda()
    cheio.conversa_ligada = False
    assert "o Haiku traduz" in cheio.texto_ajuda()


def test_sem_modulos_pedido_de_funcao_desligada_nao_vira_pedido(tmp_path, relogio):
    from app.core.router import NovoPedido as Novo, Responder, SEM_FUNCAO
    m = montar(_cfg(tmp_path, porta_unica=False), relogio=relogio, catalogo=())
    m.roteador.conversa_ligada = False
    m.roteador.interpretar_livre = lambda t: Novo(TaskType.LISTA_VER, {})  # ex.: o Haiku escolheu a lista
    assert m.roteador.decidir("o que falta?") == Responder(SEM_FUNCAO)
