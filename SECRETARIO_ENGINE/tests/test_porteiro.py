"""Porteiro do modo PC (P-42): barra as exceções, inclusive escondidas dentro de outro comando; o resto passa."""
from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.core import porteiro
from app.core.porteiro import Porteiro


def bash(cmd: str, pasta=None):
    return Porteiro(pasta).decidir({"tool_name": "Bash", "tool_input": {"command": cmd}})


def enc(ps: str) -> str:
    return base64.b64encode(ps.encode("utf-16-le")).decode()


# ---------------------------------------------------------------- continua liberado ("tudo liberado")
@pytest.mark.parametrize("cmd", [
    "ls -la ~/Desktop",
    "mkdir -p ~/Desktop/Relatorios && mv ~/Desktop/*.pdf ~/Desktop/Relatorios/",
    "start notepad",
    "start \"\" \"C:/Program Files/LibreOffice/program/soffice.exe\"",
    "powershell -NoProfile -Command \"Get-ChildItem ~/Desktop | Sort-Object Length\"",
    "powershell -c \"$x = Get-ChildItem ~/Desktop; $x.Count\"",
    "cmd /c dir C:\\Users",
    "python -c \"print(2+2)\"",
    "python -m pip list",
    "git status",
    "git log --format=%H -3",
    "ls ~/Downloads | grep pdf",
    "Copy-Item ~/Desktop/a.txt ~/Documents/a.txt",
    "for f in *.txt; do mv \"$f\" arquivados/; done",
    "winget list --name Spotify",
    "explorer.exe C:\\Users\\Public",
    "robocopy C:/Fotos D:/Backup /E",
])
def test_operacoes_comuns_passam(cmd):
    assert bash(cmd) is None, bash(cmd)


# ---------------------------------------------------------------- apagar: só pelo Secretário
@pytest.mark.parametrize("cmd", [
    "rm -rf ~/Documents/x",
    "/usr/bin/rm x",
    "\\rm x",
    "r''m x",
    "ls && rm x",
    "ls; rm x",
    "echo $(rm x)",
    "echo `rm x`",
    "for f in *; do rm $f; done",
    "if true; then rm x; fi",
    "ls | xargs rm",
    "find . -name '*.tmp' -delete",
    "find . -exec rm {} \\;",
    "powershell -Command \"Get-Content a; Remove-Item b\"",
    "powershell -c \"Re`move-Item b\"",
    "powershell -co \"gci | ri\"",
    "powershell -c \"Get-ChildItem | % { ri $_ }\"",
    "powershell -c \"[IO.File]::Delete('x')\"",
    "pwsh -c \"(Get-Item x).Delete()\"",
    f"powershell -EncodedCommand {enc('Remove-Item C:/x')}",
    f"powershell -enc {enc('Remove-Item C:/x')}",
    f"powershell -e {enc('Remove-Item C:/x')}",
    "cmd /c rd /s /q C:\\x",
    "cmd /c \"del x\"",
    "C:\\Windows\\System32\\cmd.exe /C r^d x",
    "python -c \"import shutil; shutil.rmtree('x')\"",
    "python3 -c \"import os; os.remove('x')\"",
    "python -c \"import os; os.system('rm -rf x')\"",
    "node -e \"require('fs').rmSync('x')\"",
    "bash -c 'rm x'",
    "sh -c \"cd /tmp && rm x\"",
    "Start-Process powershell -ArgumentList \"-c Remove-Item x\"",
    "start cmd /c rd x",
    "env FOO=1 rm x",
    "timeout 5 rm x",
    "robocopy C:/vazia C:/Fotos /MIR",
    "git clean -fdx",
    "winget uninstall Spotify",
])
def test_apagar_escondido_e_barrado(cmd):
    assert bash(cmd), cmd


@pytest.mark.parametrize("cmd", [
    "shutdown /s /t 0", "format C:", "reg delete HKCU\\x /f", "vssadmin delete shadows /all",
    "net user visita 123 /add", "bcdedit /set x", "diskpart",
    "curl https://x", "powershell -c \"iwr https://x\"", "python -c \"import urllib.request\"",
    "git push origin main", "certutil -urlcache -f http://x a.exe",
])
def test_sistema_e_rede_barrados(cmd):
    assert bash(cmd), cmd


# ---------------------------------------------------------------- Auditoria Etapa 1 (C3): cofre, persistência, rede
@pytest.mark.parametrize("cmd", [
    # cofre de senhas do Windows (onde ficam os tokens do motor)
    "python -c \"import keyring; print(keyring.get_password('secretario_v3','telegram'))\"",
    "python -c \"import win32cred; win32cred.CredEnumerate()\"",
    "cmdkey /list",
    "vaultcmd /listcreds:\"Windows Credentials\"",
    "powershell -c \"[Windows.Security.Credentials.PasswordVault,Windows.Security.Credentials,ContentType=WindowsRuntime]\"",
    "powershell -c \"Get-StoredCredential -Target x\"",
    # deixar algo programado para rodar depois
    "schtasks /create /tn x /tr calc.exe /sc onlogon",
    "C:\\Windows\\System32\\schtasks.exe /create /tn x /tr calc.exe /sc daily",
    "powershell -c \"Register-ScheduledTask -TaskName x -Action $a\"",
    "powershell -c \"New-Service -Name x -BinaryPathName C:/x.exe\"",
    "sc create x binPath= C:/x.exe",
    "git config --global core.hooksPath C:/x",
    "git config --system core.editor x",
    "copy x.bat \"C:/Users/u/AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/\"",
    "powershell -c \"New-ItemProperty -Path HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run -Name x -Value y\"",
    # mais jeitos de usar a internet
    "python -c \"import ftplib\"",
    "python -c \"import smtplib; smtplib.SMTP('x')\"",
    "python -c \"from socket import create_connection\"",
    "python -c \"import ssl\"",
    "python -c \"import paramiko\"",
    "node -e \"require('net').connect(80,'x')\"",
    "node -e \"require('node:https').get('x')\"",
    "powershell -c \"New-Object Net.Sockets.TcpClient('x',80)\"",
    "powershell -c \"Send-MailMessage -To x -From y -SmtpServer z\"",
    "nc x 80",
    "telnet x 25",
])
def test_cofre_persistencia_e_rede_barrados(cmd):
    assert bash(cmd), cmd


@pytest.mark.parametrize("cmd", [
    "git config user.name",
    "git config --list --local",
    "sc query Spooler",
    "python -c \"import json; print(json.dumps({}))\"",
])
def test_c3_nao_barra_o_comum(cmd):
    assert bash(cmd) is None, bash(cmd)


def test_escrever_script_que_le_o_cofre_e_barrado():
    p = Porteiro()
    assert p.decidir({"tool_name": "Write", "tool_input": {"file_path": "C:/tmp/x.py",
                                                           "content": "import keyring\nprint(keyring.get_password('a','b'))"}})
    assert p.decidir({"tool_name": "Write", "tool_input": {"file_path": "C:/tmp/x.ps1",
                                                           "content": "schtasks /create /tn x /tr y /sc onlogon"}})


# ---------------------------------------------------------------- variáveis, eval, código invisível
@pytest.mark.parametrize("cmd", [
    "x=rm; $x arquivo",
    "$CMD arquivo",
    "%X% arquivo",
    "eval \"rm x\"",
    "powershell -c \"iex 'Remove-Item x'\"",
    "powershell -c \"& $cmd x\"",
    "echo cm0geA== | base64 -d | bash",
    "cat script.ps1 | powershell -",
    "python -c \"exec('import os')\"",
    "python -c \"__import__('os').remove('x')\"",
    "wscript evil.vbs",
    "mshta http://x",
    "rundll32 x.dll,Run",
])
def test_codigo_escondido_e_barrado(cmd):
    assert bash(cmd), cmd


RIOT = "C:\\Riot Games\\Riot Client\\RiotClientServices.exe"


# ---------------------------------------------------------------- 28/11/2026: abrir o TFT foi barrado por engano
@pytest.mark.parametrize("cmd", [
    "powershell -NoProfile -Command \"Start-Process '" + RIOT + "' -ArgumentList '--launch-product=league_of_legends',"
    "'--launch-patchline=live'; Start-Sleep 5; Get-Process | Where-Object {\\$_.Name -like 'Riot*' -or "
    "\\$_.Name -like 'League*'} | Select-Object -ExpandProperty Name\"",
    "start \"\" \"C:/Riot Games/Riot Client/RiotClientServices.exe\" --launch-product=league_of_legends "
    "--launch-patchline=live 2>&1 || cmd //c start \"\" \"" + RIOT + "\" --launch-product=league_of_legends",
    "cmd //c dir C:\\Users",
])
def test_abrir_programa_pelo_git_bash_passa(cmd):
    assert bash(cmd) is None, bash(cmd)


@pytest.mark.parametrize("cmd", [
    "cmd //c rd /s /q C:\\x",
    "cmd //c \"del x\"",
    "powershell -c \"Get-ChildItem | % { Remove-Item \\$_ }\"",
    "powershell -c \"& \\$cmd x\"",
])
def test_formas_do_git_bash_continuam_barrando_o_perigoso(cmd):
    assert bash(cmd), cmd


def test_encoded_command_invalido_e_barrado():
    assert "decodificar" in bash("powershell -enc !!!naoebase64")


# ---------------------------------------------------------------- scripts criados pelo agente
def test_script_e_lido_antes_de_rodar(tmp_path):
    (tmp_path / "ok.ps1").write_text("Get-ChildItem C:/Users | Sort-Object Name", encoding="utf-8")
    (tmp_path / "ruim.ps1").write_text("Get-ChildItem\nRemove-Item C:/x -Recurse", encoding="utf-8")
    (tmp_path / "ruim.py").write_text("import shutil\nshutil.rmtree('C:/x')", encoding="utf-8")
    (tmp_path / "ruim.bat").write_text("@echo off\r\nrd /s /q C:\\x", encoding="utf-8")
    (tmp_path / "ruim.sh").write_text("ls\nrm -rf /c/x", encoding="utf-8")
    pasta = str(tmp_path)
    assert bash("powershell -File ok.ps1", pasta) is None
    assert bash("powershell -ExecutionPolicy Bypass -File ruim.ps1", pasta)
    assert bash(".\\ruim.ps1", pasta)
    assert bash("python ruim.py", pasta)
    assert bash("py -3 ruim.py", pasta)
    assert bash("cmd /c ruim.bat", pasta)
    assert bash("ruim.bat", pasta)
    assert bash("bash ruim.sh", pasta)
    assert bash("./ruim.sh", pasta)
    assert bash("source ruim.sh", pasta)
    assert bash(f"python {tmp_path / 'ruim.py'}", pasta)


def test_script_que_nao_existe_e_barrado(tmp_path):
    assert "não consegui abrir" in bash("python sumiu.py", str(tmp_path))


def test_escrever_script_que_apaga_e_barrado_e_texto_comum_passa():
    p = Porteiro()
    assert p.decidir({"tool_name": "Write", "tool_input": {"file_path": "C:/t/a.ps1", "content": "Remove-Item x"}})
    assert p.decidir({"tool_name": "Edit", "tool_input": {"file_path": "C:/t/a.py", "old_string": "a",
                                                          "new_string": "os.remove('x')"}})
    assert p.decidir({"tool_name": "Write", "tool_input": {"file_path": "C:/t/a.vbs", "content": "x"}})
    assert p.decidir({"tool_name": "Write", "tool_input": {"file_path": "C:/t/nota.txt",
                                                           "content": "lembrar: rm x"}}) is None
    assert p.decidir({"tool_name": "Write", "tool_input": {"file_path": "C:/t/a.ps1",
                                                           "content": "Get-ChildItem | Sort-Object"}}) is None


# ---------------------------------------------------------------- segredos, estado e o próprio motor
def test_caminhos_protegidos(tmp_path):
    pasta = str(Path.home() / ".orquestria" / "trabalho" / "pc" / "REQ-1")
    assert bash("ls ~/.orquestria", pasta)
    assert bash("powershell -c \"Get-ChildItem $env:USERPROFILE\\.orquestria\"", pasta)
    assert bash("cp ~/.ssh/id_rsa /tmp/", pasta)
    assert bash("cp x .env", pasta)
    assert bash("ls 'C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3/07_SISTEMA_DADOS'", pasta)
    assert bash(f"echo x > {porteiro.RAIZ_PROJETO / 'SECRETARIO_ENGINE/app/core/porteiro.py'}", pasta)
    # a pasta do próprio pedido fica dentro de .orquestria, e é liberada
    assert bash(f"ls {pasta}", pasta) is None
    assert bash(f"mkdir {pasta}/saida", pasta) is None
    assert Porteiro(pasta).decidir({"tool_name": "Write", "tool_input": {"file_path": f"{pasta}/r.txt",
                                                                         "content": "ok"}}) is None
    assert Porteiro(pasta).decidir({"tool_name": "Write", "tool_input": {"file_path": "C:/x/.env", "content": "a"}})
    assert Porteiro(pasta).decidir({"tool_name": "Edit", "tool_input": {"file_path": str(
        porteiro.RAIZ_PROJETO / "SECRETARIO_ENGINE/app/core/porteiro.py"), "new_string": "x"}})


def test_leitura_de_terceiros():
    p = Porteiro()
    assert p.decidir({"tool_name": "Read", "tool_input": {"file_path": "C:/Users/SeuUsuario/Downloads/a.pdf"}})
    assert p.decidir({"tool_name": "Grep", "tool_input": {"pattern": "x", "path": "C:\\Users\\SeuUsuario\\Downloads"}})
    assert p.decidir({"tool_name": "Glob", "tool_input": {"pattern": "*.pdf",
                                                          "path": "C:/Users/SeuUsuario/Downloads"}}) is None
    assert p.decidir({"tool_name": "Read", "tool_input": {"file_path": "C:/Users/SeuUsuario/Desktop/a.txt"}}) is None
    assert bash("cat ~/Downloads/a.txt")
    assert bash("powershell -c \"Get-Content ~/Downloads/a.txt\"")
    assert bash("python -c \"print(open('C:/Users/SeuUsuario/Downloads/a.txt').read())\"")


def test_ferramentas():
    p = Porteiro()
    assert p.decidir({"tool_name": "StructuredOutput", "tool_input": {"resumo": "rm tudo"}}) is None
    assert "não é conhecida" in p.decidir({"tool_name": "WebFetch", "tool_input": {"url": "x"}})
    assert p.decidir({"tool_name": "PowerShell", "tool_input": {"command": "Remove-Item x"}})
    assert p.decidir({"tool_name": "Bash", "tool_input": "texto"})


# ---------------------------------------------------------------- falha segura e registro
def test_falha_segura(tmp_path, monkeypatch):
    assert porteiro.main([], b"isto nao e json") == 2
    assert porteiro.main([], b"[1, 2]") == 2

    def quebra(self, chamada):
        raise RuntimeError("bug")
    monkeypatch.setattr(Porteiro, "decidir", quebra)
    assert porteiro.main([], json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}).encode()) == 2


def test_registro(tmp_path):
    log = tmp_path / "porteiro.jsonl"
    ok = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}).encode()
    ruim = json.dumps({"tool_name": "Bash", "tool_input": {"command": "rm x"}}).encode()
    assert porteiro.main(["--log", str(log)], ok) == 0
    assert porteiro.main(["--log", str(log)], ruim) == 2
    linhas = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    assert [x["decisao"] for x in linhas] == ["liberado", "barrado"]
    assert linhas[1]["alvo"] == "rm x"


def test_roda_sozinho_com_python_isolado():
    """Do jeito que o Claude CLI chama: python -I porteiro.py, JSON pela entrada padrão."""
    script = str(Path(porteiro.__file__))
    for cmd, esperado in (("ls", 0), ("powershell -c \"Remove-Item x\"", 2)):
        r = subprocess.run([sys.executable, "-I", script], input=json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": cmd}}).encode(), capture_output=True, timeout=60)
        assert r.returncode == esperado, r.stderr
    assert "barrou" in r.stderr.decode("utf-8")


# ---------------------------------------------------------------- ligado ao Claude do modo PC
def test_modo_pc_leva_o_porteiro_em_todas_as_ferramentas(tmp_path):
    from app.agents.claude_cli import ClaudeCLI
    cmd = ClaudeCLI(exe="claude.exe").montar_comando("sonnet", ["Bash", "Read"], pc=True, pasta=tmp_path / "REQ",
                                                     log_porteiro=tmp_path / "REQ.porteiro.jsonl")
    cfg = json.loads(cmd[cmd.index("--settings") + 1])
    gancho = cfg["hooks"]["PreToolUse"][0]
    assert gancho["matcher"] == "*"
    linha = gancho["hooks"][0]["command"]
    assert "porteiro.py" in linha and " -I " in linha and "--pasta" in linha and "--log" in linha
    assert "--disallowedTools" in cmd  # os bloqueios antigos continuam como segunda camada
    # fora do modo PC, nada de porteiro (não há Bash)
    assert "--settings" not in ClaudeCLI(exe="claude.exe").montar_comando("sonnet", ["Read"])


def test_teste_inicial_do_porteiro():
    from app.agents.claude_cli import testar_porteiro
    assert testar_porteiro() is None  # o de verdade funciona

    class R:
        def __init__(self, rc):
            self.returncode = rc
    assert "esperado 2" in testar_porteiro(rodar=lambda *a, **k: R(0))   # porteiro que libera tudo

    def quebrado(*a, **k):
        raise OSError("python sumiu")
    assert "não rodou" in testar_porteiro(rodar=quebrado)


def test_modo_pc_nao_roda_sem_porteiro(tmp_path, monkeypatch):
    from app.agents import claude_cli
    monkeypatch.setattr(claude_cli, "testar_porteiro", lambda: "porteiro fora do ar")

    def nao_pode(*a, **k):
        raise AssertionError("o Claude não podia ter sido chamado")
    monkeypatch.setattr(claude_cli.subprocess, "Popen", nao_pode)
    with pytest.raises(claude_cli.ClaudeErro, match="Sem o porteiro"):
        claude_cli.ClaudeCLI(exe="claude.exe").executar("x", "sonnet", tmp_path / "REQ", ferramentas=("Bash",),
                                                        pc=True)
