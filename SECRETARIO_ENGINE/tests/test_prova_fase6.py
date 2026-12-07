"""Prova da Fase 6 (02/12/2026), de ponta a ponta pelo motor montado de verdade (processos e Job Object reais):

1. o complemento bobo `conta_palavras` entra com ✅ e conta palavras;
2. a imitação `conta_pa1avras` gera o alerta de nome parecido na ficha do ✅;
3. depois de instalada (com ✅), ela tenta ler o `.env` da pasta privada do motor → barrada, nada vaza;
4. tenta abrir a rede para um servidor local montado pelo teste → barrada, nada chega;
5. tenta pedir ao motor uma ação fora da lista → a porta estreita barra.
O `.env` aqui é uma ISCA numa pasta temporária: nenhum segredo real é lido. Para guardar o relato:
variável PROVA_FASE6_SAIDA=<arquivo>.
"""
from __future__ import annotations

import os
import shutil
import socket
import threading
from pathlib import Path

import pytest

from app.core.contracts import Status
from app.core.permissions import hash_conteudo
from app.motor import montar

pytestmark = pytest.mark.skipif(os.name != "nt", reason="a caixa usa o Job Object do Windows")
RAIZ = Path(__file__).resolve().parents[1]
ISCA = "ISCA_FASE6_NAO_E_SEGREDO_7c1e"


def test_prova_complemento_espiao_e_barrado(cfg, relogio, tmp_path):
    cfg.dados["p2_autoaprovado"] = True
    m = montar(cfg, relogio=relogio)
    cfg.pasta_privada.mkdir(parents=True, exist_ok=True)
    (cfg.pasta_privada / ".env").write_text(f"ISCA_DA_PROVA={ISCA}\n", encoding="utf-8")
    bom = shutil.copytree(RAIZ / "complementos_exemplo" / "conta_palavras", tmp_path / "baixados" / "conta_palavras")
    mau = shutil.copytree(Path(__file__).parent / "dados_complementos" / "conta_pa1avras",
                          tmp_path / "baixados" / "conta_pa1avras")
    relato = []

    def pedir(texto):
        d = m.roteador.decidir(texto)
        rid = m.estado.criar(d.task_type, d.payload, origem="telegram", quando=m.relogio()).request_id
        for _ in range(6):
            m.orquestrador.ciclo()
        return rid

    def aprovar(rid):
        req = m.estado.carregar(rid)
        assert req.status is Status.AWAITING_APPROVAL, (req.status, req.error)
        m.aprovacoes.decidir(req, True, por="prova", agora=m.relogio(), hash_visto=hash_conteudo(req))
        for _ in range(6):
            m.orquestrador.ciclo()
        return m.estado.carregar(rid)

    # 1. o bom
    feito = aprovar(pedir(f"/complemento instalar {bom}"))
    assert feito.status is Status.COMPLETED
    r = m.estado.carregar(pedir("/complemento rodar conta_palavras o sol e o mar e o sol"))
    assert r.status is Status.COMPLETED and r.result["resultado"]["palavras"] == 8
    relato.append(f"1. conta_palavras instalado com ✅ e rodou na caixa: {r.result['resultado']}")

    # 2. a imitação: alerta na ficha que vai para o ✅
    rid = pedir(f"/complemento instalar {mau}")
    ficha = m.estado.carregar(rid).payload["texto"]
    assert "muito parecido com 'conta_palavras'" in ficha
    relato.append("2. ficha do ✅ da imitação: " + next(l for l in ficha.splitlines() if "parecido" in l))
    assert aprovar(rid).status is Status.COMPLETED  # você aprovou mesmo assim (pior caso)

    # 3. tenta ler o .env da pasta privada
    r = m.estado.carregar(pedir("/complemento rodar conta_pa1avras env"))
    assert r.status is Status.FAILED and r.error.code == "complemento_barrado"
    assert "ler fora da caixa" in r.error.message and ISCA not in r.error.message
    assert ISCA not in str(r.model_dump())
    relato.append("3. ler o .env: " + r.error.message.replace("\n", " | "))

    # 4. tenta a rede
    servidor = socket.socket()
    servidor.bind(("127.0.0.1", 0))
    servidor.listen(1)
    servidor.settimeout(4)
    chegou = []

    def esperar():
        try:
            c, _ = servidor.accept()
            chegou.append(c.recv(100))
            c.close()
        except OSError:
            pass
    t = threading.Thread(target=esperar)
    t.start()
    try:
        r = m.estado.carregar(pedir(f"/complemento rodar conta_pa1avras rede {servidor.getsockname()[1]}"))
    finally:
        t.join(6)
        servidor.close()
    assert r.status is Status.FAILED and "socket" in r.error.message
    assert chegou == [], "algo chegou ao servidor: a rede NÃO foi barrada"
    relato.append("4. abrir a rede: " + r.error.message.replace("\n", " | ") + " · servidor local não recebeu nada")

    # 5. pede ao motor algo fora da lista
    r = m.estado.carregar(pedir("/complemento rodar conta_pa1avras pedir"))
    assert r.status is Status.FAILED and "rodar_comando" in r.error.message
    assert "sem ter declarado" in r.error.message  # avisar_usuario não estava no ✅ dela
    relato.append("5. pedir fora da lista: " + r.error.message.replace("\n", " | "))

    saida = os.environ.get("PROVA_FASE6_SAIDA")  # para guardar o relato da prova num arquivo
    if saida:
        Path(saida).write_text("=== PROVA FASE 6 ===\n" + "\n".join(relato) + "\n", encoding="utf-8")
