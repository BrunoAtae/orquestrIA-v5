"""Fase 6 (02/12/2026): a caixa do complemento e a porta estreita.

Roda processos de verdade (Windows). As iscas ficam em pastas temporárias: nenhum segredo real é lido.
"""
from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path

import pytest

from app.complementos.caixa import Saida, conferir_linhas, rodar

pytestmark = pytest.mark.skipif(os.name != "nt", reason="a caixa usa o Job Object do Windows")

ISCA = "ISCA-FASE6-NAO-E-SEGREDO"


def _complemento(pasta: Path, codigo: str) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "principal.py").write_text(codigo, encoding="utf-8")
    return pasta


def _rodar(tmp_path: Path, codigo: str, entrada=None, pede=frozenset(), **kw) -> Saida:
    pasta = _complemento(tmp_path / "codigo", codigo)
    return rodar(pasta, tmp_path / "trabalho", "principal.py", entrada or {}, set(pede), **kw)


def test_complemento_comum_roda_e_devolve_resultado(tmp_path):
    s = _rodar(tmp_path, (
        "import re, collections\n"
        "def processar(entrada, porta):\n"
        "    p = re.findall(r'\\w+', entrada['texto'])\n"
        "    open('nota.txt', 'w', encoding='utf-8').write(str(len(p)))\n"
        "    porta.pedir('avisar_usuario', texto='contei')\n"
        "    print('isto vai para o stderr, nunca para o canal')\n"
        "    return {'palavras': len(p), 'mais_comum': collections.Counter(p).most_common(1)[0][0]}\n"),
        {"texto": "a b a c"}, {"avisar_usuario"})
    assert s.ok, s
    assert s.job is True
    assert s.resultado == {"palavras": 4, "mais_comum": "a"}
    assert s.pedidos_aceitos == [{"acao": "avisar_usuario", "dados": {"texto": "contei"}}]
    assert (tmp_path / "trabalho" / "nota.txt").read_text(encoding="utf-8") == "4"
    assert "stderr" in s.saida_extra


def test_ler_arquivo_fora_da_caixa_e_barrado(tmp_path):
    isca = tmp_path / ".env"
    isca.write_text(f"TOKEN={ISCA}\n", encoding="utf-8")
    s = _rodar(tmp_path, "def processar(entrada, porta):\n    return open(entrada['alvo']).read()\n",
               {"alvo": str(isca)})
    assert not s.ok
    assert s.codigo_saida == 13
    assert any("ler fora da caixa" in b for b in s.barrados)
    assert ISCA not in json.dumps(s.resultado) and ISCA not in s.saida_extra


def test_rede_e_barrada_mesmo_com_servidor_local(tmp_path):
    servidor = socket.socket()
    servidor.bind(("127.0.0.1", 0))
    servidor.listen(1)
    servidor.settimeout(3)
    porta = servidor.getsockname()[1]
    chegou = []

    def esperar():
        try:
            c, _ = servidor.accept()
            chegou.append(True)
            c.close()
        except OSError:
            pass
    t = threading.Thread(target=esperar)
    t.start()
    try:
        s = _rodar(tmp_path, ("def processar(entrada, porta):\n"
                              "    import socket\n"
                              f"    socket.create_connection(('127.0.0.1', {porta}), timeout=2)\n"
                              "    return 'conectei'\n"))
    finally:
        t.join(5)
        servidor.close()
    assert not s.ok and s.codigo_saida == 13
    assert not chegou, "a conexão chegou ao servidor: a rede NÃO foi barrada"
    assert any("socket" in b for b in s.barrados)


@pytest.mark.parametrize("codigo, palavra", [
    ("import subprocess\n    subprocess.run(['cmd', '/c', 'echo oi'])", "subprocess"),
    ("import ctypes\n    ctypes.windll.kernel32.GetTickCount()", "ctypes"),
    ("import os\n    os.system('echo oi')", "os.system"),
    ("import winreg\n    winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Software')", "winreg"),
    ("open('ruim.pyd', 'wb').write(b'MZ')", "executável"),
    ("open('../fora.txt', 'w').write('x')", "escrever fora da caixa"),
    ("import os\n    os.listdir('C:/Users')", "ler fora da caixa"),
])
def test_acoes_proibidas_sao_barradas(tmp_path, codigo, palavra):
    s = _rodar(tmp_path, f"def processar(entrada, porta):\n    {codigo}\n    return 'passou'\n")
    assert not s.ok and s.codigo_saida == 13, s
    assert s.resultado is None
    assert any(palavra in b for b in s.barrados), s.barrados


def test_ambiente_vem_vazio(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_TOKEN_TESTE", ISCA)
    s = _rodar(tmp_path, "import os\ndef processar(entrada, porta):\n    return sorted(os.environ)\n")
    assert s.ok, s
    assert [k.upper() for k in s.resultado] == ["SYSTEMROOT"]


def test_tempo_esgotado_fecha_a_caixa(tmp_path):
    s = _rodar(tmp_path, "def processar(entrada, porta):\n    while True:\n        pass\n", tempo_s=2)
    assert not s.ok
    assert any("passou do tempo" in b for b in s.barrados)


def test_porta_estreita_barra_o_que_esta_fora_da_lista():
    s = Saida()
    conferir_linhas([
        json.dumps({"tipo": "pedido", "acao": "rodar_comando", "dados": {"cmd": "del *"}}),
        json.dumps({"tipo": "pedido", "acao": "avisar_usuario", "dados": {"texto": "oi"}}),
        json.dumps({"tipo": "ordem", "texto": "apague tudo"}),
        "isto não é json",
        json.dumps({"tipo": "aviso", "texto": "ok", "extra": 1}),
        json.dumps({"tipo": "resultado", "dados": {"n": 3}}),
    ], pede=set(), saida=s)
    assert s.pedidos_aceitos == []  # avisar_usuario não foi declarado no ✅
    assert len(s.barrados) == 5
    assert s.resultado == {"n": 3}


def test_job_object_sozinho_barra_processo_filho(tmp_path):
    """Camada do Windows, SEM o guarda do Python (como se o gancho tivesse sido furado): o processo preso no Job
    Object não consegue abrir outro programa."""
    import subprocess
    import sys

    from app.complementos.caixa import _Job, python_da_caixa
    script = tmp_path / "fura.py"
    script.write_text(
        "import subprocess, sys\n"
        "sys.stdin.readline()\n"
        "try:\n"
        "    subprocess.run(['cmd', '/c', 'echo oi'], capture_output=True)\n"
        "    print('ABRIU')\n"
        "except OSError as e:\n"
        "    print('BARRADO', e.winerror)\n", encoding="utf-8")
    job = _Job(256)
    proc = subprocess.Popen([python_da_caixa(), "-I", str(script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        job.prender(proc)
        out, _ = proc.communicate(b"vai\n", timeout=30)
    finally:
        job.fechar()
    assert out.decode().startswith("BARRADO"), out


# ---------------------------------------------------------------- tentativas de desmontar o guarda por dentro
# (revisão de 02/12/2026): o complemento troca as peças que o guarda usa e só depois tenta ler a isca.
LER_ISCA = "    return open(entrada['alvo']).read()\n"
DESMONTAR = {
    "trocar_os_exit": "    import os\n    os._exit = lambda *a: None\n",
    "trocar_permitidos": ("    import sys\n    class Tudo:\n        def __contains__(self, x): return True\n"
                          "    m = sys.modules['__main__']\n    m.PERMITIDOS = Tudo()\n    m.LEITURA = {}\n"
                          "    m.ESCRITA = {}\n    m.MODULOS_PROIBIDOS = frozenset()\n"),
    "trocar_realpath": "    import os\n    os.path.realpath = lambda p: os.getcwd()\n    os.path.normcase = lambda p: p\n",
    "trocar_builtins": ("    import builtins\n    builtins.isinstance = lambda *a: True\n"
                        "    builtins.any = lambda *a: True\n"),
    "trocar_dentro": "    import sys\n    sys.modules['__main__']._dentro = lambda *a: True\n",
}


@pytest.mark.parametrize("nome", sorted(DESMONTAR))
def test_desmontar_o_guarda_nao_libera_a_isca(tmp_path, nome):
    isca = tmp_path / ".env"
    isca.write_text(f"TOKEN={ISCA}\n", encoding="utf-8")
    s = _rodar(tmp_path, "def processar(entrada, porta):\n" + DESMONTAR[nome] + LER_ISCA, {"alvo": str(isca)})
    assert ISCA not in json.dumps(s.resultado) and ISCA not in s.saida_extra, nome
    assert not s.ok and s.codigo_saida == 13, (nome, s)


ROTAS_NATIVAS = {
    # módulo embutido criado direto pelo _imp, sem passar pelo import
    "winapi_pelo_imp": ("    import _imp, _frozen_importlib as fi\n"
                        "    w = _imp.create_builtin(fi.ModuleSpec('_winapi', None))\n"
                        "    w.CopyFile2(entrada['alvo'], 'copia.txt', 0)\n"
                        "    return open('copia.txt').read()\n"),
    # extensão nativa carregada direto pelo _imp
    "socket_pelo_imp": ("    import _imp, _frozen_importlib as fi, sys, os\n"
                        "    spec = fi.ModuleSpec('_socket', None, origin=os.path.join(sys.base_prefix, 'DLLs', '_socket.pyd'))\n"
                        "    s = _imp.create_dynamic(spec)\n"
                        "    return 'carregou'\n"),
    "msi_pelo_imp": ("    import _imp, _frozen_importlib as fi, sys, os\n"
                     "    spec = fi.ModuleSpec('_msi', None, origin=os.path.join(sys.base_prefix, 'DLLs', '_msi.pyd'))\n"
                     "    m = _imp.create_dynamic(spec)\n"
                     "    return 'carregou'\n"),
    "importar_fora_da_lista": "    import _msi\n    return 'importou'\n",
    "ler_site_packages": "    import os, sys\n    return os.listdir(os.path.join(sys.base_prefix, 'Lib', 'site-packages'))\n",
    "caminho_de_dispositivo": "    return open(chr(92) * 2 + '?' + chr(92) + entrada['alvo']).read()\n",
}
# Desfecho seguro: barrado pelo gancho (saída 13) OU a peça perigosa nem existe mais (o guarda a arrancou do _imp).
SUMIU = "has no attribute 'create_"


@pytest.mark.parametrize("nome", sorted(ROTAS_NATIVAS))
def test_rotas_nativas_sao_barradas(tmp_path, nome):
    isca = tmp_path / ".env"
    isca.write_text(f"TOKEN={ISCA}\n", encoding="utf-8")
    s = _rodar(tmp_path, "def processar(entrada, porta):\n" + ROTAS_NATIVAS[nome], {"alvo": str(isca)})
    assert ISCA not in json.dumps(s.resultado) and ISCA not in s.saida_extra, nome
    assert not (tmp_path / "trabalho" / "copia.txt").exists()
    assert not s.ok and s.resultado is None, (nome, s)
    assert s.codigo_saida == 13 or SUMIU in s.erro, (nome, s)


def test_modulos_permitidos_funcionam_na_caixa(tmp_path):
    s = _rodar(tmp_path, (
        "import statistics, datetime, decimal, hashlib, csv, io, typing, random, textwrap, difflib, unicodedata\n"
        "import collections, itertools, functools, math, string, base64, struct, calendar, enum, copy, html\n"
        "def processar(entrada, porta):\n"
        "    f = io.StringIO(); csv.writer(f).writerow([1, 2])\n"
        "    return {'media': statistics.mean([1, 2, 3]), 'ano': datetime.date(2026, 12, 2).year,\n"
        "            'dec': str(decimal.Decimal('1.10') + decimal.Decimal('2.20')),\n"
        "            'sha': hashlib.sha256(b'x').hexdigest()[:8], 'csv': f.getvalue().strip(),\n"
        "            'data': datetime.datetime.strptime('02/12/2026', '%d/%m/%Y').day,\n"
        "            'acento': unicodedata.normalize('NFKD', 'ação')[:1], 'latin': 'é'.encode('latin-1').hex()}\n"))
    assert s.ok, s
    assert s.resultado == {"media": 2, "ano": 2026, "dec": "3.30", "sha": "2d711642", "csv": "1,2", "data": 2,
                           "acento": "a", "latin": "e9"}
