"""Apagar e desinstalar no PC (26/11/2026): quem apaga é o Python, com janela na tela e UM aviso no Telegram."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from app.config import PADRAO
from app.agents.claude_cli import ClaudeCLI
from app.core.contracts import Status
from app.workers.apagador import CASA, Apagador, Item, motivo_protegido, so_principais
from tests.test_jarvis_parte2 import _motor_pc, _rodar, srv  # noqa: F401 - fixture


class Ok:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, "", returncode


class PCFalso:
    """Faz o papel do PowerShell (lixeira) e do winget, sem tocar no Windows de verdade."""

    def __init__(self, lixeira: Path, apps=()):
        self.lixeira, self.apps, self.comandos, self.janelas = lixeira, set(apps), [], []

    def rodar(self, cmd, **kw):
        self.comandos.append(cmd)
        if cmd[0] == "powershell":
            alvo = Path(kw["env"]["SECRETARIO_ALVO"])
            self.lixeira.mkdir(parents=True, exist_ok=True)
            shutil.move(str(alvo), str(self.lixeira / alvo.name))
            return Ok()
        if cmd[:2] == ["winget", "list"]:
            nome = cmd[cmd.index("--name") + 1]
            return Ok(stdout=nome if nome in self.apps else "Nenhum pacote", returncode=0 if nome in self.apps else 1)
        if cmd[:2] == ["winget", "uninstall"]:
            self.apps.discard(cmd[cmd.index("--name") + 1])
            return Ok()
        raise AssertionError(cmd)

    def abrir(self, cmd, **kw):
        self.janelas.append(kw["env"]["SECRETARIO_POPUP"])


def _apagador(tmp_path, apps=()):
    pc, avisos = PCFalso(tmp_path / "LIXEIRA", apps), []
    return Apagador(avisar=avisos.append, rodar=pc.rodar, abrir=pc.abrir), pc, avisos


def test_so_a_pasta_principal_entra_na_lista(tmp_path):
    a = tmp_path / "Fotos velhas"
    itens = [Item("arquivo", str(a / "1.jpg")), Item("pasta", str(a)), Item("arquivo", str(a / "sub" / "2.jpg")),
             Item("pasta", str(a)), Item("aplicativo", "VLC"), Item("aplicativo", "vlc ")]
    assert so_principais(itens) == [Item("pasta", str(a.resolve())), Item("aplicativo", "VLC")]


@pytest.mark.skipif(os.name != "nt", reason="caminhos do Windows (C:/...); roda no Windows e no CI do Windows")
def test_protegidos():
    assert motivo_protegido(Path("C:/").resolve())
    assert motivo_protegido(Path("C:/Windows/System32").resolve())
    assert motivo_protegido(CASA.resolve()) and motivo_protegido((CASA / "Desktop").resolve())
    assert motivo_protegido((Path(PADRAO["vault"]) / "01_MEMORIA").resolve())  # o Vault do padrão
    assert motivo_protegido(Path(__file__).resolve().parents[1])  # a pasta do próprio motor
    assert motivo_protegido((CASA / ".orquestria" / "venv").resolve())
    assert motivo_protegido((CASA / "Downloads" / "Fotos velhas").resolve()) is None  # dentro de Downloads pode
    assert motivo_protegido(Path("C:/Program Files/VideoLAN").resolve()) is None


def test_apaga_pasta_vai_para_lixeira_e_avisa_uma_vez(tmp_path):
    pasta = tmp_path / "Fotos velhas"
    (pasta / "sub").mkdir(parents=True)
    (pasta / "sub" / "1.jpg").write_text("x")
    ap, pc, avisos = _apagador(tmp_path)
    r = ap.executar([Item("pasta", str(pasta)), Item("arquivo", str(pasta / "sub" / "1.jpg"))])
    assert not pasta.exists() and (tmp_path / "LIXEIRA" / "Fotos velhas" / "sub" / "1.jpg").exists()
    assert r == {"apagados": [f"pasta {pasta.resolve()}"], "nao_apagados": []}
    assert len(avisos) == 1 and avisos[0].startswith("🗑️ Apaguei") and "1.jpg" not in avisos[0]
    assert len(pc.janelas) == 1 and str(pasta.resolve()) in pc.janelas[0]  # janela na tela


def test_desinstala_aplicativo_e_recusa_protegido_e_inexistente(tmp_path):
    ap, pc, avisos = _apagador(tmp_path, apps={"VLC media player"})
    r = ap.executar([Item("aplicativo", "VLC media player"), Item("aplicativo", "Claude"),
                     Item("aplicativo", "Programa Fantasma"), Item("pasta", "C:/Windows")])
    assert r["apagados"] == ["aplicativo VLC media player (desinstalado)"] and "VLC media player" not in pc.apps
    textos = " ".join(r["nao_apagados"])
    assert "Claude: o Secretário depende dele" in textos and "Programa Fantasma" in textos and "protegido" in textos
    assert not any(c[:2] == ["winget", "uninstall"] and "Claude" in c for c in pc.comandos)
    assert len(avisos) == 1 and "Não apaguei" in avisos[0]


def test_nada_para_apagar_nao_avisa(tmp_path):
    ap, pc, avisos = _apagador(tmp_path)
    assert ap.executar([]) == {"apagados": [], "nao_apagados": []} and avisos == [] and pc.janelas == []


def test_claude_continua_sem_apagar_nem_desinstalar_direto():
    cmd = ClaudeCLI(exe="claude.exe").montar_comando("sonnet", ["Bash"], pc=True)
    bloqueios = cmd[cmd.index("--disallowedTools") + 1]
    for b in ("Bash(rm:*)", "Bash(Remove-Item:*)", "Bash(winget uninstall:*)", "Bash(msiexec:*)"):
        assert b in bloqueios


def test_pc_pede_para_apagar_python_apaga_e_mensagem_final_e_curta(cfg, relogio, srv, tmp_path):  # noqa: F811
    pasta = tmp_path / "Downloads velhos"
    pasta.mkdir()
    (pasta / "a.zip").write_text("x")
    m, falso = _motor_pc(cfg, relogio, srv, json.dumps({
        "resumo": "Conferi a pasta e mandei apagar.", "arquivos": [str(pasta / "a.zip")], "pendencias": "nenhuma",
        "apagar": [{"tipo": "pasta", "alvo": str(pasta)}, {"tipo": "arquivo", "alvo": str(pasta / "a.zip")}]}))
    pc, avisos = PCFalso(tmp_path / "LIXEIRA"), []
    m.apagador._rodar, m.apagador._abrir, m.apagador.avisar = pc.rodar, pc.abrir, avisos.append
    req = m.estado.criar("pc_executar", {"instrucao": "apaga a pasta Downloads velhos"}, origem="telegram",
                         quando=relogio())
    _rodar(m)
    f = m.estado.carregar(req.request_id)
    assert f.status is Status.COMPLETED and not pasta.exists()
    assert f.evidence.details["apagados"] == 1 and f.evidence.details["ainda_existem"] == []
    assert "🗑️ Apagados: 1 (detalhes no aviso acima)" in f.result["message"]
    assert "a.zip" not in f.result["message"]  # o que foi apagado não aparece como "arquivo criado"
    assert len(avisos) == 1 and len(pc.janelas) == 1
    assert "apagar" in falso.chamadas[0]["json_schema"]["properties"]


@pytest.mark.skipif(os.name != "nt", reason="Lixeira do Windows")
def test_lixeira_real_do_windows(tmp_path):
    pasta = tmp_path / "teste_lixeira_secretario"
    pasta.mkdir()
    (pasta / "x.txt").write_text("x")
    avisos = []
    r = Apagador(avisar=avisos.append, popup=False, rodar=subprocess.run).executar([Item("pasta", str(pasta))])
    assert not pasta.exists() and r["apagados"] and len(avisos) == 1
