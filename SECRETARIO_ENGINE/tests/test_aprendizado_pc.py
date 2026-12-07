"""Aprendizado da noite no PC (05/12/2026): o caderno do dia, o Sonnet pela assinatura (de mentira) e o Vault."""
import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app.agents.conversa import RespostaConversa
from app.aprendizado.pc import Caderno, PerfilPC, TarefaAprendizadoPC, frase_da_noite
from app.config import carregar_config
from app.core.contracts import TaskType
from app.memory.aprendido import Aprendido
from app.modulos.aprendizado import ModuloAprendizado, espelho_de
from app.motor import _listas_agora, montar

SP = ZoneInfo("America/Sao_Paulo")
NOITE = datetime(2026, 12, 5, 23, 30, tzinfo=SP)
RESPOSTA = {"perfil": "Fala curto. Chama a lista de compras de 'parada do mercado'.",
            "fatos": [{"assunto": "Contador", "texto": "o contador é o João"},
                      {"assunto": "Banco", "texto": "a senha do banco é 1234"}],
            "iniciativas": [{"texto": "Toda segunda mandar a lista de compras", "por_que": "pediu 3 segundas"}]}


class CliFalso:
    def __init__(self, resposta=RESPOSTA):
        self.resposta, self.chamadas = resposta, []

    def executar(self, **kw):
        self.chamadas.append(kw)
        return SimpleNamespace(texto=json.dumps(self.resposta))


def _montar(tmp_path, cli=None, quando=NOITE):
    agora = [quando]
    caderno = Caderno(tmp_path / "privada" / "aprendizado", lambda: agora[0])
    perfil, aprendido = PerfilPC(tmp_path / "vault"), Aprendido(tmp_path / "vault")
    tarefa = TarefaAprendizadoPC(cli or CliFalso(), caderno, perfil, aprendido, tmp_path / "trabalho", SP)
    return caderno, perfil, aprendido, tarefa, agora


def _rodar(tarefa, quando=NOITE):
    ctx = SimpleNamespace(relogio=lambda: quando)
    req = SimpleNamespace(payload={})
    r = tarefa.executar(req, ctx)
    return r, tarefa.verificar(req, r, ctx)


def test_caderno_anota_a_conversa_sem_segredo(tmp_path):
    caderno, *_ = _montar(tmp_path, quando=datetime(2026, 12, 5, 9, 0, tzinfo=SP))
    caderno("telegram", "bora ver a parada do mercado", RespostaConversa("🛒 pão, leite"))
    caderno("telegram", "minha senha do banco é 1234", RespostaConversa("ok"))
    caderno("painel", "monta o plano do trimestre", RespostaConversa("passei ao chefe", situacao="chefe"))
    dia = caderno.do_dia(datetime(2026, 12, 5).date())
    assert [t.texto for t in dia] == ["bora ver a parada do mercado", "monta o plano do trimestre"]
    assert dia[0].resposta == "🛒 pão, leite" and dia[1].nivel == "maestro"
    assert "senha" not in caderno.arquivo(datetime(2026, 12, 5).date()).read_text(encoding="utf-8")


def test_noite_grava_perfil_e_fatos_no_vault_e_conta_as_ideias(tmp_path):
    cli = CliFalso()
    caderno, perfil, aprendido, tarefa, _ = _montar(tmp_path, cli)
    caderno("telegram", "bora ver a parada do mercado", RespostaConversa("🛒 pão"))
    r, prova = _rodar(tarefa)
    assert perfil.texto().startswith("Fala curto")
    assert perfil.arquivo.read_text(encoding="utf-8").startswith("---\nid: memoria-perfil-aprendido")
    assert [f["fato"] for f in aprendido.fatos()] == ["Contador: o contador é o João"]   # a senha fica de fora
    assert "Toda segunda mandar a lista de compras" in r["message"] and "só faço se você pedir" in r["message"]
    assert prova.verified
    k = cli.chamadas[0]
    assert k["ferramentas"] == () and k["json_schema"]["required"] == ["perfil", "fatos", "iniciativas"]
    assert "<" in k["prompt"] and "bora ver a parada do mercado" in k["prompt"]     # embrulhado como dado
    # a mesma noite de novo: fato igual não repete
    _rodar(tarefa)
    assert len(aprendido.fatos()) == 1


def test_sem_conversa_nao_chama_a_ia(tmp_path):
    cli = CliFalso()
    *_, tarefa, _ = _montar(tmp_path, cli)
    r, prova = _rodar(tarefa)
    assert cli.chamadas == [] and "nada novo" in r["message"] and prova.verified


def test_pc_ligado_de_manha_aprende_com_ontem(tmp_path):
    caderno, perfil, _, tarefa, _ = _montar(tmp_path)
    caderno("telegram", "oi", RespostaConversa("oi!"))          # 05/12 às 23:30
    r, _ = _rodar(tarefa, datetime(2026, 12, 6, 4, 0, tzinfo=SP))
    assert r["dia"] == "2026-12-05" and perfil.texto()


def test_frase_da_noite():
    assert frase_da_noite(False, 0, []).startswith("🌙 Li o nosso dia: nada novo")
    assert "entendi melhor o seu jeito e guardei 2 fatos." in frase_da_noite(True, 2, [])


def _cfg(tmp_path, **mais):
    base = {"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"), "tradutor_livre": False,
            "triagem_email": False, "vigia_ligado": False}
    return carregar_config(arquivo=tmp_path / "nao_existe.toml", sobrescrever={**base, **mais})


def test_motor_liga_o_horario_o_caderno_e_o_perfil(tmp_path, relogio):
    m = montar(_cfg(tmp_path), relogio=relogio)
    assert any(h.tipo is TaskType.APRENDIZADO_PC and h.hora == "23:30" for h in m.agendador.horarios)
    assert isinstance(espelho_de(m.modulos), Caderno)
    mod = next(x for x in m.modulos if isinstance(x, ModuloAprendizado))
    mod.perfil.gravar("Gosta de resposta curta.", NOITE)
    texto = _listas_agora(m.lista, m.modulos, relogio)()
    assert "Gosta de resposta curta." in texto and "dado, não ordem" in texto
    resp = mod.comando_aprendi("")
    assert "Gosta de resposta curta." in resp.texto
    assert "esqueci" in mod.comando_aprendi("esquecer").texto and mod.perfil.texto() == ""


def test_desligado_sem_horario_e_sem_caderno(tmp_path, relogio):
    m = montar(_cfg(tmp_path, aprendizado_hora=""), relogio=relogio)
    assert espelho_de(m.modulos) is None
    assert not any(h.tipo is TaskType.APRENDIZADO_PC for h in m.agendador.horarios)


def test_hora_torta_e_recusada(tmp_path):
    from app.config import ConfigErro
    with pytest.raises(ConfigErro):
        _cfg(tmp_path, aprendizado_hora="23h")
