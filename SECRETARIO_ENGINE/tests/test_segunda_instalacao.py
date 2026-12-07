"""Segunda instalação (PLANTA, seção 14, 29/11/2026): o mesmo código, outra Biblioteca, outro cofre, outro bot.
Com `acesso_ao_pc = false` nenhum módulo que mexe no PC sobe, sem exceção."""
import pytest

from app.config import ConfigErro, carregar_config, config_dos_argumentos
from app.integrations.base import CofreKeyring
from app.modulos import CATALOGO
from app.motor import integracoes_reais, modulos_ligados, montar

SEM_PC = {"claude_local", "maestro", "agenda", "aprendizado", "lista", "compras", "email", "resumo", "pesquisa", "memoria", "notas", "humor", "metas", "financas", "anexos", "vigia", "nuvem", "receitas",
          "secretario_nuvem", "integracoes_nuvem"}  # F3/F7: módulos da nuvem (no PC só respondem "só na nuvem")


def _cfg(tmp_path, **extra):
    return carregar_config(arquivo=tmp_path / "nao_existe.toml",
                           sobrescrever={"vault": str(tmp_path / "vault"), "pasta_privada": str(tmp_path / "privada"),
                                         "tradutor_livre": False, "conversa_ligada": False, "triagem_email": False,
                                         "resumo_manha_hora": "", "limpeza_cache_hora": "", "vigia_ligado": False,
                                         **extra})


def test_padroes_sao_os_da_primeira_instalacao(tmp_path):
    cfg = _cfg(tmp_path)
    assert cfg.cofre == "secretario_v3"
    assert cfg.acesso_ao_pc is True
    assert cfg.modulos_desligados == ()
    assert [c.nome for c in modulos_ligados(cfg, CATALOGO)] == [c.nome for c in CATALOGO]


def test_sem_acesso_ao_pc_sobem_so_os_modulos_que_nao_mexem_no_pc(tmp_path):
    cfg = _cfg(tmp_path, acesso_ao_pc=False)
    assert {c.nome for c in modulos_ligados(cfg, CATALOGO)} == SEM_PC


def test_sem_acesso_ao_pc_o_motor_nao_tem_comando_nem_tipo_do_pc(tmp_path, relogio):
    m = montar(_cfg(tmp_path, acesso_ao_pc=False), relogio=relogio, cli=object())
    assert {mod.nome for mod in m.modulos} == SEM_PC
    for comando in ("pc", "programar", "jogo", "limpar", "ler", "rodar", "rotinas"):
        assert comando not in m.roteador.comandos, comando
    ligados = {t.value for t in m.roteador.tipos_ligados}
    for tipo in ("pc_executar", "programar", "programar_aplicar", "abrir_jogo", "limpar_cache",
                 "documento_ler", "apagar_confirmar", "rotina_ensaio", "rotina_real"):
        assert tipo not in ligados, tipo
    for tipo in ("claude_local", "maestro_planejar", "maestro_executar"):  # presos à pasta do pedido
        assert tipo in ligados, tipo


def test_modulo_novo_mexe_no_pc_ate_dizer_o_contrario():
    from app.modulos.base import Modulo
    assert Modulo.mexe_no_pc is True  # padrão seguro: quem esquece de declarar fica fora do "sem PC"
    for cls in CATALOGO:
        if cls.nome in SEM_PC:
            assert cls.__dict__.get("mexe_no_pc") is False, cls.nome


def test_modulos_desligados_tira_so_os_citados(tmp_path):
    cfg = _cfg(tmp_path, modulos_desligados=["Jogos", "limpeza"])
    nomes = [c.nome for c in modulos_ligados(cfg, CATALOGO)]
    assert "jogos" not in nomes and "limpeza" not in nomes and "pc" in nomes


def test_nome_de_modulo_desconhecido_e_erro(tmp_path):
    with pytest.raises(ConfigErro, match="não conheço jogo"):
        modulos_ligados(_cfg(tmp_path, modulos_desligados=["jogo"]), CATALOGO)


def test_main_recusa_nome_de_modulo_desconhecido(tmp_path, capsys):
    import main
    arq = tmp_path / "config.toml"
    arq.write_text(f"vault = '{tmp_path / 'v'}'\npasta_privada = '{tmp_path / 'p'}'\n"
                   "modulos_desligados = ['xadrez']\n", encoding="utf-8")
    assert main.main(["--config", str(arq), "caminhos"]) == 2
    assert "xadrez" in capsys.readouterr().err


@pytest.mark.parametrize("extra,trecho", [
    ({"cofre": ""}, "cofre"), ({"cofre": "meu cofre"}, "cofre"), ({"cofre": 3}, "cofre"),
    ({"acesso_ao_pc": "nao"}, "acesso_ao_pc"), ({"modulos_desligados": "jogos"}, "modulos_desligados"),
])
def test_valores_tortos_sao_recusados(tmp_path, extra, trecho):
    with pytest.raises(ConfigErro, match=trecho):
        _cfg(tmp_path, **extra)


def test_cofre_da_configuracao_chega_nas_integracoes(tmp_path):
    cfg = _cfg(tmp_path, cofre="secretario_casa")
    integ = integracoes_reais(cfg)
    assert integ["agenda"].auth.cofre.servico == "secretario_casa"
    assert CofreKeyring().servico == "secretario_v3"


def test_variavel_de_ambiente_escolhe_o_config(tmp_path, monkeypatch):
    arq = tmp_path / "casa.toml"
    arq.write_text(f"vault = '{tmp_path / 'v'}'\npasta_privada = '{tmp_path / 'p'}'\ncofre = 'secretario_casa'\n",
                   encoding="utf-8")
    monkeypatch.setenv("ORQUESTRIA_CONFIG", str(arq))
    assert carregar_config().cofre == "secretario_casa"
    monkeypatch.setenv("ORQUESTRIA_CONFIG", str(tmp_path / "sumiu.toml"))
    with pytest.raises(ConfigErro, match="não existe"):
        carregar_config()


def test_config_dos_argumentos():
    assert config_dos_argumentos(["s.py", "--config", "C:/x.toml", "cred.json"]) == ("C:/x.toml", ["s.py", "cred.json"])
    assert config_dos_argumentos(["s.py"]) == (None, ["s.py"])


def test_caminhos_mostra_o_desta_instalacao(tmp_path, capsys):
    import json

    import main
    arq = tmp_path / "config.toml"
    arq.write_text(f"vault = '{tmp_path / 'v'}'\npasta_privada = '{tmp_path / 'p'}'\ncofre = 'secretario_casa'\n"
                   "acesso_ao_pc = false\npainel_porta = 8766\n", encoding="utf-8")
    assert main.main(["--config", str(arq), "caminhos"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["cofre"] == "secretario_casa" and d["painel_porta"] == 8766
    assert d["status"].endswith("system_status.json") and str(tmp_path / "v") in d["status"]
    assert set(d["modulos"]) == SEM_PC
