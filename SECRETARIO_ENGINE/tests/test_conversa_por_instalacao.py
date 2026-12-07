"""Segunda instalação (30/11/2026): as instruções da conversa servem para mais de um dono.
Quem é a pessoa vem do PERFIL do Vault dela; o /programar só aparece onde o módulo está ligado."""
from datetime import datetime

from app.agents.conversa import SISTEMA, SISTEMA_CODE, Conversa


def _conversa(tmp_path, aceitos, sistema=SISTEMA):
    return Conversa(object(), tmp_path / "vault", tmp_path / "conv", "/ajuda — esta lista",
                    lambda: datetime(2026, 11, 30, 9, 0), aceitos=aceitos, sistema=sistema)


def test_sem_programar_a_ia_nem_ouve_falar_dele(tmp_path):
    for sistema in (SISTEMA, SISTEMA_CODE):
        c = _conversa(tmp_path, {"lista", "fiz", "maestro"}, sistema)
        assert "/programar" not in c.sistema
        assert "{" not in c.sistema  # nenhum espaço reservado sobrou sem preencher


def test_com_programar_ele_continua_explicado(tmp_path):
    for sistema in (SISTEMA, SISTEMA_CODE):
        assert "/programar" in _conversa(tmp_path, {"lista", "programar"}, sistema).sistema
        assert "/programar" in _conversa(tmp_path, None, sistema).sistema


def test_nao_supoe_quem_e_o_dono_e_manda_ler_o_perfil(tmp_path):
    for sistema in (SISTEMA, SISTEMA_CODE):
        texto = _conversa(tmp_path, None, sistema).sistema
        assert "empresário" not in texto
        assert "01_MEMORIA/PERFIL.md" in texto and "01_MEMORIA/PREFERENCIAS.md" in texto


def test_regra_das_duas_listas_so_onde_ha_compras(tmp_path):
    for sistema in (SISTEMA, SISTEMA_CODE):
        assert "lista de COMPRAS" not in _conversa(tmp_path, {"lista"}, sistema).sistema
        com = _conversa(tmp_path, {"lista", "compras"}, sistema).sistema
        assert "/compras shoyu; vela" in com and "{" not in com


def test_ligar_ou_desligar_o_programar_comeca_sessao_nova(tmp_path):
    assert _conversa(tmp_path, {"lista"}).versao != _conversa(tmp_path, {"lista", "programar"}).versao
