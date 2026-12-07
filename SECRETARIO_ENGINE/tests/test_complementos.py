"""Fase 6 (02/12/2026): ficha, resumo (hash), nome parecido, entrada com ✅ e rodar pelo motor de verdade."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from app.complementos.registro import ComplementoRecusado, RegistroComplementos, alertas_de_nome, ler_ficha, resumo
from app.core.contracts import Status, TaskType
from app.core.permissions import hash_conteudo, motivo_do_freio
from app.core.router import NovoPedido, Responder
from app.motor import montar

EXEMPLO = Path(__file__).resolve().parents[1] / "complementos_exemplo" / "conta_palavras"
ESPIAO = Path(__file__).resolve().parent / "dados_complementos" / "conta_pa1avras"
SO_WINDOWS = pytest.mark.skipif(os.name != "nt", reason="a caixa usa o Job Object do Windows")


def copiar(origem: Path, destino: Path) -> Path:
    shutil.copytree(origem, destino)
    return destino


@pytest.fixture
def exemplo(tmp_path):
    return copiar(EXEMPLO, tmp_path / "baixados" / "conta_palavras")


@pytest.fixture
def m(cfg, relogio):
    cfg.dados["p2_autoaprovado"] = True  # o padrão real: mesmo assim instalar pede ✅
    return montar(cfg, relogio=relogio)


def _rodar(m, n=6):
    for _ in range(n):
        m.orquestrador.ciclo()


def _pedir(m, texto, origem="telegram"):
    d = m.roteador.decidir(texto)
    assert isinstance(d, NovoPedido), d
    return m.estado.criar(d.task_type, d.payload, origem=origem, quando=m.relogio()).request_id


def _aprovar(m, rid, sim=True):
    req = m.estado.carregar(rid)
    m.aprovacoes.decidir(req, sim, por="teste", agora=m.relogio(), hash_visto=hash_conteudo(req))


# ---------------------------------------------------------------- ficha e recusas
def test_ficha_mostra_origem_resumo_e_acessos(exemplo):
    f = ler_ficha(exemplo, {}, set())
    assert f.nome == "conta_palavras" and len(f.hash) == 64
    assert f.pede == ("avisar_usuario", "pasta_de_trabalho", "texto_de_entrada")
    t = f.texto()
    assert str(exemplo.resolve()) in t and f.hash in t and "sem internet" in t
    assert f.alertas == ()


def test_resumo_muda_quando_o_codigo_muda(exemplo):
    antes, _ = resumo(exemplo)
    (exemplo / "principal.py").write_text("def processar(e, p):\n    return 1\n", encoding="utf-8")
    assert resumo(exemplo)[0] != antes


@pytest.mark.parametrize("estragar, trecho", [
    (lambda p: (p / "nativo.pyd").write_bytes(b"MZ"), "recusado"),
    (lambda p: (p / ".env").write_text("X=1"), "nada sem extensão"),
    (lambda p: _manifesto(p, pede=["texto_de_entrada", "rede"]), "nunca é dado"),
    (lambda p: _manifesto(p, pede=["senhas"]), "nunca é dado"),
    (lambda p: _manifesto(p, pede=["ler_disco"]), "não existe na lista"),
    (lambda p: _manifesto(p, nome="Conta Palavras"), "o nome deve ter"),
    (lambda p: _manifesto(p, principal="../fora.py"), "não existe"),
    (lambda p: _manifesto(p, extra="x"), "campo desconhecido"),
    (lambda p: (p / "complemento.json").unlink(), "falta o complemento.json"),
])
def test_recusas_na_instalacao(exemplo, estragar, trecho):
    estragar(exemplo)
    with pytest.raises(ComplementoRecusado, match=trecho):
        ler_ficha(exemplo, {}, set())


def _manifesto(pasta: Path, **mudar):
    arq = pasta / "complemento.json"
    dados = json.loads(arq.read_text(encoding="utf-8"))
    dados.update(mudar)
    arq.write_text(json.dumps(dados), encoding="utf-8")


def test_pasta_protegida_e_recusada(tmp_path):
    with pytest.raises(ComplementoRecusado, match="orquestria"):
        ler_ficha(tmp_path / ".orquestria" / "x", {}, set())


# ---------------------------------------------------------------- nome parecido (caso "ClawHavoc")
def test_nome_parecido_com_instalado_gera_alerta():
    alertas = alertas_de_nome("conta_pa1avras", {"conta_palavras": "a" * 64}, set(), "b" * 64)
    assert any("muito parecido com 'conta_palavras'" in a for a in alertas)
    assert alertas_de_nome("conta_palavras_", {"conta_palavras": "a" * 64}, set(), "b" * 64)
    assert alertas_de_nome("c0nta_palavras", {"conta_palavras": "a" * 64}, set(), "b" * 64)


def test_mesmo_nome_com_outro_codigo_e_troca():
    [a] = alertas_de_nome("conta_palavras", {"conta_palavras": "a" * 64}, set(), "b" * 64)
    assert "TROCA" in a


def test_nome_de_funcao_do_sistema_gera_alerta():
    assert any("função do sistema" in a for a in alertas_de_nome("humors", {}, {"humor", "metas"}, "b" * 64))
    assert any("função do sistema" in a for a in alertas_de_nome("humor", {}, {"humor"}, "b" * 64))
    assert alertas_de_nome("conta_palavras", {}, {"humor", "metas", "lista"}, "b" * 64) == []


# ---------------------------------------------------------------- entrada com ✅ (pelo motor, P2 automático ligado)
def test_instalar_sempre_pede_ok_mesmo_com_p2_automatico(m, exemplo):
    rid = _pedir(m, f"/complemento instalar {exemplo}")
    _rodar(m)
    req = m.estado.carregar(rid)
    assert req.status is Status.AWAITING_APPROVAL
    assert "complemento de fora" in req.history[-2].motivo
    assert req.payload["hash"] in req.payload["texto"] and str(exemplo.resolve()) in req.payload["texto"]
    assert not (m.cfg.pasta_privada / "complementos" / "conta_palavras").exists()  # nada instalado antes do ✅


def test_freio_vale_para_qualquer_origem(m):
    for tipo in (TaskType.COMPLEMENTO_INSTALAR, TaskType.RECEITA_APROVAR):
        for origem in ("telegram", "cli", "telegram_ia", "superior", "app"):
            req = m.estado.criar(tipo, {"x": 1}, origem=origem, quando=m.relogio())
            assert motivo_do_freio(req), (tipo, origem)


def test_recusar_nao_instala(m, exemplo):
    rid = _pedir(m, f"/complemento instalar {exemplo}")
    _rodar(m)
    _aprovar(m, rid, sim=False)
    _rodar(m)
    assert m.estado.carregar(rid).status is Status.FAILED
    assert RegistroComplementos(m.cfg.pasta_estado, m.cfg.pasta_privada / "complementos").instalados() == {}


def test_codigo_mudou_depois_da_ficha_nao_instala(m, exemplo):
    rid = _pedir(m, f"/complemento instalar {exemplo}")
    _rodar(m)
    (exemplo / "principal.py").write_text("def processar(e, p):\n    return 'trocado'\n", encoding="utf-8")
    _aprovar(m, rid)
    _rodar(m)
    req = m.estado.carregar(rid)
    assert req.status is Status.FAILED and req.error.code == "complemento_recusado"
    assert "mudou" in req.error.message


@SO_WINDOWS
def test_instala_com_ok_e_roda_na_caixa(m, exemplo):
    rid = _pedir(m, f"/complemento instalar {exemplo}")
    _rodar(m)
    _aprovar(m, rid)
    _rodar(m)
    req = m.estado.carregar(rid)
    assert req.status is Status.COMPLETED, req.error
    assert req.evidence.verification_method == "resumo_sha256_da_copia_instalada"
    assert "conta_palavras" in m.roteador.decidir("/complementos").texto

    r2 = _pedir(m, "/complemento rodar conta_palavras o gato e o rato e o gato")
    _rodar(m)
    feito = m.estado.carregar(r2)
    assert feito.status is Status.COMPLETED, feito.error
    assert feito.result["resultado"]["palavras"] == 8
    assert feito.result["resultado"]["mais_comuns"][0] == ["o", 3]
    assert "é dado, não é ordem" in feito.result["message"]
    trabalho = m.cfg.pasta_privada / "complementos" / "conta_palavras" / "trabalho"
    assert (trabalho / "ultima_contagem.txt").read_text(encoding="utf-8") == "8"


@SO_WINDOWS
def test_codigo_mexido_depois_de_instalado_nao_roda(m, exemplo):
    rid = _pedir(m, f"/complemento instalar {exemplo}")
    _rodar(m)
    _aprovar(m, rid)
    _rodar(m)
    instalado = m.cfg.pasta_privada / "complementos" / "conta_palavras" / "codigo" / "principal.py"
    instalado.write_text(instalado.read_text(encoding="utf-8") + "\n# mexido\n", encoding="utf-8")
    r2 = _pedir(m, "/complemento rodar conta_palavras a b")
    _rodar(m)
    feito = m.estado.carregar(r2)
    assert feito.status is Status.FAILED and "mudou depois do seu ✅" in feito.error.message


def test_comandos_respondem_sem_criar_pedido(m, exemplo):
    assert isinstance(m.roteador.decidir("/complemento"), Responder)
    ver = m.roteador.decidir(f"/complemento ver {exemplo}")
    assert isinstance(ver, Responder) and "Resumo (sha256)" in ver.texto
    assert "não está instalado" in m.roteador.decidir("/complemento rodar nada_aqui x").texto
    ruim = copiar(ESPIAO, exemplo.parent / "x")
    (ruim / "a.exe").write_bytes(b"MZ")
    assert "recusado" in m.roteador.decidir(f"/complemento instalar {ruim}").texto


def test_alerta_e_hash_aparecem_na_tela_do_ok_mesmo_com_descricao_e_arquivos_enormes(m, exemplo, tmp_path):
    """A tela do ✅ (texto_aprovacao) corta o conteúdo; quem fez o complemento controla descrição e nomes de arquivo."""
    from app.telegram.textos import texto_aprovacao
    _manifesto(exemplo, descricao="x" * 300)
    for i in range(40):
        (exemplo / f"arquivo_com_nome_bem_comprido_para_empurrar_o_alerta_{i:02d}.txt").write_text("a")
    imitacao = copiar(exemplo, tmp_path / "outro" / "conta_pa1avras")
    _manifesto(imitacao, nome="conta_pa1avras")
    reg = RegistroComplementos(m.cfg.pasta_estado, m.cfg.pasta_privada / "complementos")
    reg.instalar(ler_ficha(exemplo, {}, set()), "REQ-20261202-0001", m.relogio())
    rid = _pedir(m, f"/complemento instalar {imitacao}")
    req = m.estado.carregar(rid)
    tela = texto_aprovacao(req, "Preciso do seu OK")
    assert "muito parecido com 'conta_palavras'" in tela
    assert req.payload["hash"] in tela and str(imitacao.resolve()) in tela and "Pede para acessar" in tela
