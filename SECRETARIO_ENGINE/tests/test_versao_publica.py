"""Etapa 7 da planta (29/11/2026): versão pública com os nomes mascarados e conferida."""
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import gerar_versao_publica as g  # noqa: E402

TROCAR = {"Acme": "Empresa A", "Grupo Xpto": "Grupo da Empresa A", "Xpto": "Familia A", "Fulano": "Cliente1"}


def test_troca_mantendo_a_caixa_e_o_mais_longo_primeiro():
    assert g.mascarar("Acme, ACME e acme", TROCAR) == "Empresa A, EMPRESA A e empresa a"
    assert g.mascarar("o Grupo Xpto e a Xpto", TROCAR) == "o Grupo da Empresa A e a Familia A"
    assert g.mascarar("relatorio_fulano_x = 'Fulano'", TROCAR) == "relatorio_cliente1_x = 'Cliente1'"
    assert g.mascarar("ID acme_dados", TROCAR) == "ID empresa_a_dados"
    assert g._nome_arquivo("app/rotinas/relatorio_fulano.py", TROCAR) == "app/rotinas/relatorio_cliente1.py"


def _repo(tmp_path):
    raiz = tmp_path / "repo"
    (raiz / "app").mkdir(parents=True)
    (raiz / "app" / "relatorio_fulano.py").write_text("NOME = 'Acme'  # da Xpto\n", encoding="utf-8")
    (raiz / "LEIA.md").write_text("Sobre a Acme.\n", encoding="utf-8")
    return raiz, ["app/relatorio_fulano.py", "LEIA.md"]


def test_gera_e_confere_sem_sobrar_nome(tmp_path):
    raiz, arqs = _repo(tmp_path)
    saida = tmp_path / "publica"
    assert g.gerar(saida, TROCAR, raiz=raiz, arquivos=arqs) == 2
    assert (saida / "app" / "relatorio_cliente1.py").read_text(encoding="utf-8") == \
        "NOME = 'Empresa A'  # da Familia A\n"
    assert g.conferir(saida, list(TROCAR)) == []
    g.gerar(saida, TROCAR, raiz=raiz, arquivos=arqs)  # gerar de novo na pasta que ele mesmo criou: pode


def test_conferencia_acusa_o_que_sobrou_ignorando_acento_e_caixa(tmp_path):
    saida = tmp_path / "publica"
    saida.mkdir()
    (saida / "a.md").write_text("ok\nfalou com o FÚLANO\n", encoding="utf-8")
    (saida / "acme.png").write_bytes(b"\x89PNG\x00\xff")
    (saida / "b.bin").write_bytes(b"\xff\xfe xpto \x00")
    achados = g.conferir(saida, ["Fulano", "Acme", "Xpto"])
    assert any(a.startswith("a.md:2:") for a in achados)
    assert any(a.startswith("nome do arquivo: acme.png") for a in achados)
    assert any(a.startswith("binário: b.bin") for a in achados)


def test_protecoes(tmp_path, monkeypatch):
    raiz, arqs = _repo(tmp_path)
    with pytest.raises(g.Erro, match="dentro do repositório"):
        g.gerar(raiz / "saida", TROCAR, raiz=raiz, arquivos=arqs)
    alheia = tmp_path / "alheia"
    alheia.mkdir()
    (alheia / "meu.txt").write_text("x", encoding="utf-8")
    with pytest.raises(g.Erro, match="não fui eu"):
        g.gerar(alheia, TROCAR, raiz=raiz, arquivos=arqs)
    assert (alheia / "meu.txt").exists()
    mapa = tmp_path / "m.toml"
    mapa.write_text('[trocar]\n"Acme" = "Acme S.A."\n', encoding="utf-8")
    with pytest.raises(g.Erro, match="próprio nome"):
        g.ler_mapa(mapa)
    monkeypatch.setattr(g, "RAIZ", tmp_path)
    with pytest.raises(g.Erro, match="dentro do repositório"):
        g.ler_mapa(mapa)
