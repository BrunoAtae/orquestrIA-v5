"""Abrir jogo da Riot (28/11/2026): a Riot não abre o jogo sozinha; o motor aperta Jogar e só conclui com o
processo do jogo rodando. Aqui o PowerShell é de mentira (nenhum jogo abre durante os testes)."""
from types import SimpleNamespace

import pytest

from app.core.contracts import TaskType
from app.modulos.jogos import comando_jogo as cmd_jogo
from app.core.permissions import Nivel, nivel
from app.core.router import NovoPedido, Responder
from app.workers.jogos import JOGOS, JogoNaoAbriu, TarefaAbrirJogo, montar_script, qual_jogo


@pytest.mark.parametrize("texto,esperado", [
    ("tft", "tft"), ("TFT", "tft"), ("o TFT", None), ("teamfight tactics", "tft"), ("lol", "lol"),
    ("League of Legends", "lol"), ("valorant", "valorant"), ("minecraft", None), ("", None),
    ("tft; Remove-Item x", None), ("runeterra", "runeterra"), ("LoR", "runeterra"),
    ("Legends of Runeterra", "runeterra"), ("val", "valorant"),
])
def test_so_jogos_da_lista(texto, esperado):
    assert qual_jogo(texto) == esperado


def test_comando_jogo():
    d = cmd_jogo(" tft ")
    assert isinstance(d, NovoPedido) and d.task_type is TaskType.ABRIR_JOGO and d.payload == {"jogo": "tft"}
    assert isinstance(cmd_jogo("minecraft"), Responder)
    assert nivel(TaskType.ABRIR_JOGO) is Nivel.P1


def test_script_usa_so_os_valores_fixos():
    s = montar_script(JOGOS["tft"], 5, 7)
    assert "--launch-product=$produto" in s and "'teamfighttactics'" in s and "'TFTClient'" in s
    assert "__" not in s  # nada ficou sem trocar
    assert "AddSeconds(5)" in s and "AddSeconds(7)" in s


def _req(jogo="tft"):
    return SimpleNamespace(payload={"jogo": jogo}, request_id="REQ-20261128-0099")


def test_abriu_conclui_com_prova():
    t = TarefaAbrirJogo(rodar=lambda s, to: {"clicou": True, "abriu": True, "botoes": ["Jogar"]})
    r = t.executar(_req(), None)
    assert "TFT" in r["message"] and "rodando" in r["message"]
    prova = t.verificar(_req(), r, None)
    assert prova.verified and prova.verification_method == "processo_do_jogo_rodando"


def test_ja_aberto_so_avisa():
    t = TarefaAbrirJogo(rodar=lambda s, to: {"ja_aberto": True, "abriu": True})
    assert "já está aberto" in t.executar(_req(), None)["message"]


@pytest.mark.parametrize("saida,trecho", [
    ({"clicou": False, "abriu": False, "botoes": ["Entrar"]}, "login"),
    ({"clicou": True, "abriu": False}, "não apareceu"),
    ({"erro": "riot_nao_instalado"}, "Não achei o Riot Client"),
])
def test_sem_prova_nao_conclui_e_diz_o_que_falta(saida, trecho):
    t = TarefaAbrirJogo(rodar=lambda s, to: saida)
    with pytest.raises(JogoNaoAbriu) as e:
        t.executar(_req(), None)
    assert trecho in str(e.value)


def test_jogo_fora_da_lista_e_recusado():
    with pytest.raises(ValueError):
        TarefaAbrirJogo(rodar=lambda s, to: {}).executar(_req("minecraft"), None)


# ---------------------------------------------------------------- Atualizar/Instalar (28/11/2026): aperta e o vigia segue
def test_script_aperta_jogar_antes_e_atualizar_so_uma_vez():
    s = montar_script(JOGOS["tft"], 5, 7, parar_ao_preparar=False)
    assert "'Atualizar'" in s and "'Instalar'" in s and "'Retomar'" in s and "$pararAoPreparar = $false" in s
    assert s.index("if ($bJogar)") < s.index("if ($bPreparar -and $cliquesPreparar -lt 2)")
    assert '"$br" -ne $jaApertado' in s  # o 2º clique é sempre em OUTRO botão (o de confirmar)
    assert "$pararAoPreparar = $true" in montar_script(JOGOS["tft"])


class Roteiro:
    """PowerShell de mentira que devolve uma saída por chamada (a última se repete)."""

    def __init__(self, *saidas):
        self.saidas, self.scripts = list(saidas), []

    def __call__(self, script, timeout):
        self.scripts.append(script)
        return self.saidas.pop(0) if len(self.saidas) > 1 else self.saidas[0]


def _tarefa(roteiro, **kw):
    vigias = []
    t = TarefaAbrirJogo(rodar=roteiro, iniciar=vigias.append, **kw)
    avisos = []
    t.avisar = lambda rid, texto: avisos.append((rid, texto))
    return t, vigias, avisos


def test_atualizar_responde_na_hora_e_o_vigia_aperta_jogar_e_avisa():
    roteiro = Roteiro({"preparou": "Atualizar", "abriu": False},
                      {"preparou": "", "abriu": False},          # ainda atualizando
                      {"clicou": True, "abriu": True})            # apareceu Jogar: apertou e abriu
    t, vigias, avisos = _tarefa(roteiro)
    r = t.executar(_req(), None)
    assert "Atualizar" in r["message"] and "aperto Jogar sozinho" in r["message"]
    prova = t.verificar(_req(), r, None)
    assert prova.verified and prova.verification_method == "atualizacao_iniciada"
    assert len(vigias) == 1 and avisos == []          # o motor não fica esperando a atualização
    assert "$pararAoPreparar = $true" in roteiro.scripts[0]
    vigias[0]()                                       # roda o vigia aqui mesmo
    assert "$pararAoPreparar = $false" in roteiro.scripts[1]
    assert avisos == [("REQ-20261128-0099", "🎮 Pronto: terminou de preparar, apertei Jogar e o TFT "
                                            "(Teamfight Tactics) está aberto.")]


def test_um_vigia_por_jogo():
    t, vigias, _ = _tarefa(Roteiro({"preparou": "Instalar", "abriu": False}))
    t.executar(_req(), None)
    t.executar(_req(), None)
    assert len(vigias) == 1


def test_vigia_desiste_depois_do_limite_e_avisa():
    t, vigias, avisos = _tarefa(Roteiro({"preparou": "Atualizar", "abriu": False}), vigia_max_s=0)
    t.executar(_req(), None)
    vigias[0]()
    assert len(avisos) == 1 and "não apareceu" in avisos[0][1]
    t.executar(_req(), None)                         # acabou: um pedido novo pode ligar outro vigia
    assert len(vigias) == 2


def test_vigia_para_quando_o_motor_desliga():
    import threading
    t, vigias, avisos = _tarefa(Roteiro({"preparou": "Atualizar", "abriu": False}))
    t.parar = threading.Event()
    t.executar(_req(), None)
    t.parar.set()
    vigias[0]()
    assert avisos == []


def test_sem_telegram_nao_liga_vigia_e_diz_para_clicar():
    t = TarefaAbrirJogo(rodar=Roteiro({"preparou": "Atualizar", "abriu": False}), iniciar=lambda f: 1 / 0)
    r = t.executar(_req(), None)
    assert "clique em Jogar" in r["message"]


def test_ja_instalando_so_liga_o_vigia_sem_apertar_nada():
    t, vigias, _ = _tarefa(Roteiro({"abriu": False, "botoes": ["Pausar", "Fechar janela"]}))
    r = t.executar(_req(), None)
    assert "já está instalando" in r["message"] and len(vigias) == 1
    prova = t.verificar(_req(), r, None)
    assert prova.verified and prova.verification_method == "atualizacao_em_andamento_vista"
    assert r["preparou"] in ("", None) and r["em_andamento"] == "Pausar"  # nada apertado: só o que foi visto


def test_sem_nada_visto_nao_tem_prova():
    t = TarefaAbrirJogo(rodar=lambda s, to: {})
    prova = t.verificar(_req(), {"jogo": "tft", "botoes": ["Fechar janela"]}, None)
    assert not prova.verified and prova.verification_method == "sem_prova"


def test_texto_do_agente_do_pc_vem_do_modulo():
    from app.workers.jogos import texto_para_o_pc
    from app.workers.tarefas_jarvis import SISTEMA_PC
    t = texto_para_o_pc()
    assert t in SISTEMA_PC
    assert "C:/Riot Games/Riot Client/RiotClientServices.exe" in t and "\\" not in t  # barra normal (Bash e porteiro)
    assert "C:/ProgramData/Riot Games/Metadata" in t and "teamfighttactics" in t and "/jogo tft" in t


@pytest.mark.parametrize("texto", ["2xko", "jogo de luta", "luta", "2XKO"])
def test_jogo_de_luta(texto):
    assert qual_jogo(texto) == "2xko" and JOGOS["2xko"].produto == "lion"
