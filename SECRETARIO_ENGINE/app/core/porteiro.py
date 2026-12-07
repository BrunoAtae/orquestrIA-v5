"""Porteiro do modo PC (P-42; decisão do usuário, 27/11/2026: "tudo liberado, com exceções").

O Claude CLI chama este script ANTES de cada ferramenta do agente do PC (hook PreToolUse). Ele recebe em
stdin o JSON da chamada e responde pelo código de saída:
- 0 = pode seguir (o resto continua liberado);
- 2 = barrado (o motivo vai em stderr e o agente vê).

Por que existe: os bloqueios do `--disallowedTools` olham só o começo do comando. `powershell -Command
"Remove-Item x"`, `cmd /c rd`, `python -c "shutil.rmtree(...)"` e um script escrito pelo próprio agente
passavam. Aqui o comando é aberto por dentro: cada pedaço (depois de `;`, `&&`, `|`, parênteses, chaves),
cada interpretador (bash -c, powershell -Command/-EncodedCommand/-File, cmd /c, python -c, node -e) e cada
script que for executado (o arquivo é lido e analisado antes de rodar).

Falha segura: qualquer erro aqui dentro barra a chamada (código 2). Ferramenta desconhecida também é barrada.

O que ESTE porteiro não resolve (ver PENDENCIAS P-42): código ofuscado de propósito (texto montado em
pedaços, nome guardado em variável e usado depois), programas que apagam por conta própria, e um arquivo de
Downloads copiado para outra pasta e lido lá. Ele protege contra erro do modelo e contra instrução plantada
simples, não contra um atacante decidido com acesso à máquina.

Só usa a biblioteca padrão: roda com `python -I`, sem importar nada do motor.
"""
from __future__ import annotations

import base64
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

RAIZ_PROJETO = Path(__file__).resolve().parents[3]  # OrquestrIA-v3 (o próprio motor e este porteiro)

# ---------------------------------------------------------------- exceções (o resto é liberado)
APAGAR = {"rm", "rmdir", "del", "erase", "rd", "remove-item", "ri", "unlink", "shred", "srm", "clear-content",
          "clc", "remove-itemproperty", "rp"}
SISTEMA = {"format", "diskpart", "shutdown", "stop-computer", "restart-computer", "reg", "regedit", "cipher",
           "vssadmin", "bcdedit", "msiexec", "takeown", "wmic", "clear-recyclebin", "format-volume",
           "clear-disk", "initialize-disk", "remove-partition", "set-executionpolicy"}
# Auditoria Etapa 1 (C3): deixar algo programado para rodar depois, e o cofre de senhas do Windows
PERSISTIR = {"schtasks", "at", "register-scheduledtask", "new-scheduledtask", "set-scheduledtask",
             "new-scheduledtaskaction", "new-service", "set-service"}
COFRE = {"cmdkey", "vaultcmd", "get-storedcredential", "get-credential", "keyring"}
REDE = {"curl", "wget", "invoke-webrequest", "iwr", "invoke-restmethod", "irm", "bitsadmin",
        "start-bitstransfer", "certutil", "scp", "sftp", "ftp", "tftp", "ssh", "nc", "ncat", "netcat",
        "telnet", "send-mailmessage", "rclone", "pscp", "psftp", "winscp"}
LER = {"cat", "type", "more", "less", "head", "tail", "strings", "get-content", "gc", "select-string", "sls",
       "findstr", "grep", "rg", "awk", "sed"}
OCULTOS = {"eval", "iex", "invoke-expression", "wscript", "cscript", "mshta", "rundll32", "regsvr32",
           "installutil", "msbuild", "regasm", "regsvcs", "invoke-command", "icm"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "git-bash"}
POWERSHELL = {"powershell", "pwsh", "powershell_ise"}
PYTHON = {"python", "python3", "py", "pythonw"}
NODE = {"node", "nodejs", "deno", "bun"}
OUTRAS_LINGUAS = {"perl", "ruby", "php"}
# palavras que vêm antes do comando de verdade (o comando é o que vem depois delas)
EMBRULHOS = {"sudo", "command", "builtin", "exec", "nohup", "time", "nice", "%", "?", "foreach-object",
             "where-object", "call", "then", "do", "else", "elif", "if", "while", "until", "!", "not", "env",
             "xargs"}
EXTENSOES = {".ps1": "ps", ".psm1": "ps", ".bat": "cmd", ".cmd": "cmd", ".sh": "sh", ".bash": "sh",
             ".py": "py", ".pyw": "py", ".js": "js", ".mjs": "js", ".cjs": "js"}
EXTENSOES_PROIBIDAS = {".vbs", ".vbe", ".wsf", ".wsh", ".hta", ".jse", ".scr"}
SUBCOMANDOS = {("winget", "uninstall"), ("winget", "remove"), ("git", "push"), ("git", "clean"),
               ("net", "user"), ("net", "localgroup"), ("choco", "uninstall"), ("scoop", "uninstall"),
               ("pip", "uninstall"), ("sc", "delete"), ("sc", "create"), ("sc", "config")}
FERRAMENTAS_NEUTRAS = {"StructuredOutput", "TodoWrite"}  # resposta no formato pedido e lista de tarefas

# código dentro de python -c, node -e, scripts e PowerShell
CODIGO_APAGAR = re.compile(
    r"os\.(remove|unlink|rmdir|removedirs)\b|shutil\.rmtree|\.unlink\s*\(|\.rmdir\s*\(|send2trash|rimraf"
    r"|\bfs(\.promises)?\.(rm|rmSync|unlink|unlinkSync|rmdir|rmdirSync)\b|\bunlinkSync\b|\brmSync\b"
    r"|DeleteFile|DeleteDirectory|::Delete\s*\(|\]::Delete\b|\.Delete\s*\(|Remove-Item|Clear-RecycleBin",
    re.IGNORECASE)
CODIGO_REDE = re.compile(
    r"\burllib\b|\bimport\s+requests\b|\brequests\.(get|post|put|delete|request|session)\b|http\.client|"
    r"\bimport\s+socket\b|\bsocket\.socket\b|\bhttpx\b|\baiohttp\b|Net\.WebClient|HttpClient|WebRequest|"
    r"Invoke-RestMethod|\bfetch\s*\(|XMLHttpRequest|\brequire\(\s*['\"](node:)?(https?|net|tls|dgram|http2)['\"]|"
    r"\bfrom\s+socket\b|\bftplib\b|\bsmtplib\b|\btelnetlib\b|\bpoplib\b|\bimaplib\b|\bnntplib\b|\bxmlrpc\b|"
    r"\bimport\s+ssl\b|\bfrom\s+ssl\b|\bparamiko\b|\bwebsockets?\b|\bpycurl\b|\burllib3\b|open_connection|"
    r"\bsocketserver\b|Net\.Sockets|TcpClient|UdpClient|SmtpClient|Send-MailMessage|"
    r"\bimport\s+(https?|net|tls|dgram)\b|\bfrom\s+['\"](node:)?(https?|net|tls|dgram)['\"]", re.IGNORECASE)
# Auditoria Etapa 1 (C3): o agente roda como o seu usuário do Windows; o cofre guarda os tokens do motor
CODIGO_COFRE = re.compile(
    r"\bkeyring\b|win32cred|\bCred(Read|Enumerate|Write)\w*|PasswordVault|Get-StoredCredential|"
    r"CredentialManager|\bcmdkey\b|\bvaultcmd\b|dpapi|CryptUnprotectData|ProtectedData", re.IGNORECASE)
CODIGO_PERSISTIR = re.compile(
    r"\bschtasks\b|Register-ScheduledTask|New-ScheduledTask|New-Service|win32service|CreateService|"
    r"TaskScheduler|Schedule\.Service|CurrentVersion[\\/]+Run", re.IGNORECASE)
CODIGO_OCULTO = re.compile(
    r"\bexec\s*\(|\beval\s*\(|\bcompile\s*\(|__import__|importlib|\bmarshal\b|new\s+Function\s*\(|"
    r"\[scriptblock\]::create|Invoke-Expression|\biex\b|FromBase64String|b64decode|atob\s*\(", re.IGNORECASE)
CODIGO_LER = re.compile(r"\bopen\s*\(|read_text|read_bytes|readFile|ReadAll(Text|Bytes|Lines)|Get-Content|"
                        r"StreamReader|readlines", re.IGNORECASE)
CODIGO_PROCESSO = re.compile(r"os\.system|subprocess|os\.popen|Popen|child_process|execSync|spawn|"
                             r"shell\.run|Start-Process|os\.exec", re.IGNORECASE)
LITERAL = re.compile(r"\"([^\"\n]{1,2000})\"|'([^'\n]{1,2000})'")


class Barrado(Exception):
    pass


# ---------------------------------------------------------------- caminhos protegidos
def _norm(t: str) -> str:
    t = str(t or "").replace("\\", "/").lower()
    return re.sub(r"/+", "/", t)


def protegido(texto: str, pasta: Optional[str]) -> Optional[str]:
    """Motivo se o texto cita segredo, estado do motor ou o próprio motor. A pasta do pedido é liberada."""
    t = _norm(texto)
    if pasta:
        t = t.replace(_norm(pasta).rstrip("/"), "<pasta-do-pedido>")
    if ".orquestria" in t:
        return "pasta privada do motor (.orquestria): senhas, estado e o Python do motor"
    if re.search(r"(^|[/\s\"'=:;,(])\.(ssh|claude)(?![a-z0-9_-])", t):
        return "pasta de chaves ou de configuração do Claude (.ssh/.claude)"
    if re.search(r"(^|[/\s\"'=:;,(*])\.env(?![a-z0-9_-])", t):
        return "arquivo de senhas (.env)"
    if "start menu/programs/startup" in t or "shell:startup" in t or "shell:common startup" in t:
        return "pasta Inicializar do Windows: o que entra ali roda sozinho ao ligar o PC"
    if re.search(r"currentversion/run(once)?(?![a-z])", t):
        return "chave Run do registro: o que entra ali roda sozinho ao ligar o PC"
    if "07_sistema_dados" in t:
        return "estado do motor (07_SISTEMA_DADOS): só o Python escreve ali"
    raiz = _norm(str(RAIZ_PROJETO)).rstrip("/")
    if raiz in t or "secretario_engine" in t or "porteiro.py" in t:
        return "código do próprio motor (OrquestrIA-v3)"
    return None


# ---------------------------------------------------------------- quebrar o comando em pedaços
def pedacos(cmd: str, linguagem: str = "sh") -> list[tuple[str, list[str]]]:
    """[(separador antes, palavras)]. Respeita aspas; não trata barra invertida como escape (Windows)."""
    seps = set(";&|\n(){}") | ({"`"} if linguagem == "sh" else set())
    saida: list[tuple[str, list[str]]] = []
    palavras: list[str] = []
    atual, tem, aspa, antes = "", False, "", ""
    for ch in cmd:
        if aspa:
            if ch == aspa:
                aspa = ""
            else:
                atual += ch
        elif ch in "\"'":
            aspa, tem = ch, True
        elif ch in seps:
            if tem:
                palavras.append(atual)
            if palavras:
                saida.append((antes, palavras))
            palavras, atual, tem = [], "", False
            antes = ch
        elif ch.isspace():
            if tem:
                palavras.append(atual)
            atual, tem = "", False
        else:
            atual += ch
            tem = True
    if tem:
        palavras.append(atual)
    if palavras:
        saida.append((antes, palavras))
    return saida


def _nome(palavra: str) -> set[str]:
    """Nomes possíveis do comando: sem caminho, sem .exe, sem ^ e ` (escapes do cmd e do PowerShell)."""
    w = palavra.replace("^", "").replace("`", "").strip().lower()
    nomes = set()
    for v in (w, w.replace("\\", "")):
        base = re.split(r"[/\\]", v)[-1]
        for ext in (".exe", ".com", ".cmd", ".bat"):
            if base.endswith(ext):
                base = base[: -len(ext)]
        nomes.add(base)
    return {n for n in nomes if n}


def _extensao(palavra: str) -> str:
    return Path(palavra.replace("\\", "/")).suffix.lower()


def _prefixo(opcao: str, nome: str, minimo: int) -> bool:
    """PowerShell aceita qualquer começo da opção: -c, -co, -com... para -Command."""
    return len(opcao) >= minimo and nome.startswith(opcao)


def _decodificar_ps(texto: str) -> str:
    try:
        return base64.b64decode(texto).decode("utf-16-le")
    except Exception:  # noqa: BLE001
        raise Barrado("PowerShell -EncodedCommand que não consegui decodificar") from None


# ---------------------------------------------------------------- análise
class Porteiro:
    def __init__(self, pasta: Optional[str] = None, profundidade_max: int = 8):
        self.pasta = pasta
        self.max = profundidade_max

    def _fundo(self, prof: int) -> None:
        if prof > self.max:
            raise Barrado("comando dentro de comando fundo demais para conferir")

    # ---- arquivos de script
    def _arquivo(self, caminho: str) -> str:
        p = Path(caminho.replace("\\", "/")).expanduser()
        if not p.is_absolute() and self.pasta:
            p = Path(self.pasta) / p
        try:
            if p.stat().st_size > 2_000_000:
                raise Barrado(f"o script {caminho} é grande demais para eu conferir")
            return p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            raise Barrado(f"não consegui abrir o script {caminho} para conferir antes de rodar") from None

    def script(self, caminho: str, prof: int) -> None:
        ext = _extensao(caminho)
        if ext in EXTENSOES_PROIBIDAS:
            raise Barrado(f"script do Windows Script Host ({ext}) não roda pelo agente")
        motivo = protegido(caminho, self.pasta)
        if motivo:
            raise Barrado(motivo)
        self.codigo(self._arquivo(caminho), EXTENSOES.get(ext, "sh"), prof + 1)

    # ---- código de qualquer linguagem
    def codigo(self, texto: str, linguagem: str, prof: int) -> None:
        self._fundo(prof)
        motivo = protegido(texto, self.pasta)
        if motivo:
            raise Barrado(motivo)
        if linguagem in ("sh", "cmd", "ps"):
            if linguagem == "ps":
                self._padroes(texto)
            self.shell(texto, linguagem, prof)
            return
        self._padroes(texto)
        if CODIGO_PROCESSO.search(texto):  # o código chama comandos: confere cada texto entre aspas
            for m in LITERAL.finditer(texto):
                self.shell(m.group(1) or m.group(2), "sh", prof + 1)

    @staticmethod
    def _padroes(texto: str) -> None:
        if CODIGO_APAGAR.search(texto):
            raise Barrado("o código apaga arquivos; quem apaga é o Secretário (mande em 'apagar')")
        if CODIGO_REDE.search(texto):
            raise Barrado("o código acessa a internet; o modo PC não usa a internet")
        if CODIGO_COFRE.search(texto):
            raise Barrado("o código mexe no cofre de senhas do Windows; segredo não passa pelo modo PC")
        if CODIGO_PERSISTIR.search(texto):
            raise Barrado("o código deixa algo programado para rodar depois (tarefa agendada, serviço, inicialização)")
        if CODIGO_OCULTO.search(texto):
            raise Barrado("o código monta e roda outro código escondido (eval/exec/base64)")
        if "downloads" in texto.lower() and CODIGO_LER.search(texto):
            raise Barrado("o código lê arquivo da pasta Downloads; para ler conteúdo de terceiros use /ler")

    # ---- linha de comando (bash, cmd, PowerShell)
    def shell(self, cmd: str, linguagem: str, prof: int) -> None:
        self._fundo(prof)
        for sep, palavras in pedacos(cmd, "ps" if linguagem == "ps" else "sh"):
            self.palavras(palavras, prof, linguagem, sep)

    def palavras(self, ws: list[str], prof: int, linguagem: str = "sh", sep: str = "") -> None:
        self._fundo(prof)
        ws = [w for w in ws if w != ""]
        while ws and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", ws[0]):  # VAR=valor comando
            ws = ws[1:]
        if not ws:
            return
        cabeca, resto = ws[0], ws[1:]
        if linguagem == "ps" and cabeca.startswith("\\$"):  # \$_ é o $_ do PowerShell escrito dentro do bash
            cabeca = cabeca[1:]
        nomes = _nome(cabeca)

        # variável no lugar do nome do comando
        if cabeca.startswith("$") and linguagem == "ps" and sep != "&":
            if resto and resto[0].startswith("="):  # $x = comando
                depois = [resto[0][1:]] + resto[1:] if resto[0] != "=" else resto[1:]
                return self.palavras(depois, prof + 1, linguagem)
            return  # expressão do PowerShell ($x.Prop, $lista | ...): não executa nada sozinha
        if ("$" in cabeca and cabeca != "$") or re.search(r"%[^%]+%", cabeca):
            raise Barrado("o nome do comando vem de uma variável; não dá para conferir o que roda")

        if cabeca in (".", "source"):
            if resto:
                self.script(resto[0], prof)
            return
        if nomes & EMBRULHOS:
            if nomes & {"timeout"}:
                resto = resto[1:]
            return self.palavras([w for w in resto if not w.startswith("-")]
                                 if nomes & {"sudo", "nice", "env", "xargs"} else resto, prof + 1, linguagem)
        if nomes & {"timeout"}:
            return self.palavras(resto[1:] if resto and resto[0].replace(".", "").isdigit() else resto,
                                 prof + 1, linguagem)
        if nomes & {"start", "start-process", "saps"}:
            return self._iniciar(resto, prof)

        for grupo, motivo in ((APAGAR, "apagar é só pelo Secretário (mande em 'apagar': vai para a Lixeira)"),
                              (SISTEMA, "comando de sistema de alto impacto (disco, registro, desligar, contas)"),
                              (PERSISTIR, "deixa algo programado para rodar depois ou mexe em serviço/registro"),
                              (COFRE, "mexe no cofre de senhas do Windows; segredo não passa pelo modo PC"),
                              (REDE, "o modo PC não usa a internet"),
                              (OCULTOS, "roda código escondido ou por um executor de script do Windows")):
            if nomes & grupo:
                raise Barrado(f"{cabeca}: {motivo}")
        if nomes & LER and sep != "|":
            raise Barrado(f"{cabeca}: mostra o conteúdo de arquivos; para ler conteúdo de terceiros use /ler")
        sub = resto[0].lower() if resto else ""
        for n in nomes:
            if (n, sub) in SUBCOMANDOS:
                raise Barrado(f"{n} {sub}: exceção fixa (desinstalar e apagar só pelo Secretário; nada sai do PC)")
        if nomes & {"git"} and sub == "config" and any(w.lower() in ("--global", "--system") for w in resto):
            raise Barrado("git config --global/--system muda o Git do PC inteiro (pode deixar algo rodando depois)")
        if nomes & {"robocopy"} and any(w.lower() in ("/mir", "/purge") for w in resto):
            raise Barrado("robocopy /MIR ou /PURGE apaga arquivos do destino; quem apaga é o Secretário")
        if nomes & {"find"}:
            return self._find(resto, prof, linguagem)
        if nomes & SHELLS:
            return self._interpretador(resto, prof, "sh", ("-c",))
        if nomes & {"cmd"}:
            for i, w in enumerate(resto):
                if w.lower() in ("/c", "/k", "/r", "//c", "//k", "//r"):  # //c: jeito do Git Bash
                    return self.shell(" ".join(resto[i + 1:]), "cmd", prof + 1)
            raise Barrado("cmd sem /c: não dá para ver o que ele vai rodar")
        if nomes & POWERSHELL:
            return self._powershell(resto, prof)
        if nomes & PYTHON:
            return self._interpretador(resto, prof, "py", ("-c",), modulo=True)
        if nomes & NODE:
            return self._interpretador(resto, prof, "js", ("-e", "--eval", "-p", "--print"))
        if nomes & OUTRAS_LINGUAS:
            return self._interpretador(resto, prof, "py", ("-e", "-r"))
        ext = _extensao(cabeca)
        if ext in EXTENSOES or ext in EXTENSOES_PROIBIDAS or cabeca.startswith(("./", ".\\")):
            self.script(cabeca, prof)

    def _find(self, resto: list[str], prof: int, linguagem: str) -> None:
        if any(w.lower() == "-delete" for w in resto):
            raise Barrado("find -delete apaga arquivos; quem apaga é o Secretário")
        for i, w in enumerate(resto):
            if w.lower() in ("-exec", "-execdir", "-ok", "-okdir"):
                sub = []
                for x in resto[i + 1:]:
                    if x in ("+", "\\", ";", "\\;"):
                        break
                    sub.append(x)
                self.palavras(sub, prof + 1, linguagem)

    def _iniciar(self, resto: list[str], prof: int) -> None:
        """start / Start-Process: o que vem depois das opções é o programa e os argumentos dele."""
        alvo, args, i = None, [], 0
        while i < len(resto):
            w, wl = resto[i], resto[i].lower()
            if wl in ("-filepath", "-file"):
                alvo = resto[i + 1] if i + 1 < len(resto) else None
                i += 2
            elif wl in ("-argumentlist", "-args"):
                args += resto[i + 1:i + 2]
                i += 2
            elif alvo is None and (wl.startswith(("-", "/")) or w == ""):
                i += 1
            elif alvo is None:
                alvo = w
                i += 1
            else:
                args.append(w)
                i += 1
        if alvo:
            self.palavras([alvo] + " ".join(args).split(), prof + 1)

    def _interpretador(self, resto: list[str], prof: int, linguagem: str, flags_codigo: tuple[str, ...],
                       modulo: bool = False) -> None:
        i = 0
        while i < len(resto):
            w = resto[i]
            if w in flags_codigo:
                if i + 1 >= len(resto):
                    raise Barrado("interpretador sem o código visível")
                return self.codigo(resto[i + 1], linguagem, prof + 1)
            if modulo and w == "-m":
                return  # python -m pip/venv/...: roda um módulo instalado
            if w == "-":
                raise Barrado("código vindo pela entrada padrão: não dá para ver o que roda")
            if w.startswith("-"):
                i += 2 if w in ("-X", "-W", "--rcfile", "--init-file") else 1
                continue
            return self.script(w, prof)
        raise Barrado("interpretador sem o código visível (talvez recebendo por |): não dá para conferir")

    def _powershell(self, resto: list[str], prof: int) -> None:
        com_valor = {"-executionpolicy", "-ex", "-ep", "-windowstyle", "-w", "-version", "-v", "-inputformat",
                     "-outputformat", "-of", "-if", "-workingdirectory", "-wd", "-configurationname",
                     "-psconsolefile"}
        i = 0
        while i < len(resto):
            w, wl = resto[i], resto[i].lower()
            if wl in com_valor:
                i += 2
            elif wl in ("-e", "-ec") or _prefixo(wl, "-encodedcommand", 3):
                if i + 1 >= len(resto):
                    raise Barrado("PowerShell -EncodedCommand sem conteúdo")
                return self.codigo(_decodificar_ps(resto[i + 1]), "ps", prof + 1)
            elif _prefixo(wl, "-command", 2):
                codigo = " ".join(resto[i + 1:])
                if not codigo.strip() or codigo.strip() == "-":
                    raise Barrado("PowerShell lendo comando da entrada padrão: não dá para conferir")
                return self.codigo(codigo, "ps", prof + 1)
            elif _prefixo(wl, "-file", 2):
                if i + 1 >= len(resto):
                    raise Barrado("PowerShell -File sem arquivo")
                return self.script(resto[i + 1], prof)
            elif wl.startswith("-"):
                i += 1
            else:
                if _extensao(w) in (".ps1", ".psm1"):
                    self.script(w, prof)
                return self.codigo(" ".join(resto[i:]), "ps", prof + 1)
        raise Barrado("PowerShell sem comando visível (talvez recebendo por |): não dá para conferir")

    # ---------------------------------------------------------------- ferramentas
    def decidir(self, chamada: dict) -> Optional[str]:
        """None = pode. Texto = barrado, com o motivo."""
        ferramenta = str(chamada.get("tool_name") or "")
        entrada = chamada.get("tool_input") or {}
        if not isinstance(entrada, dict):
            return "entrada da ferramenta em formato inesperado"
        try:
            if ferramenta in FERRAMENTAS_NEUTRAS:
                return None
            if ferramenta in ("Bash", "PowerShell"):
                comando = str(entrada.get("command") or "")
                motivo = protegido(comando, self.pasta)
                if motivo:
                    return motivo
                self.codigo(comando, "sh" if ferramenta == "Bash" else "ps", 0)
                return None
            if ferramenta in ("Read", "Grep", "Glob"):
                alvos = " ".join(str(entrada.get(k) or "") for k in ("file_path", "path", "pattern", "glob"))
                motivo = protegido(alvos, self.pasta)
                if motivo:
                    return motivo
                caminho = _norm(str(entrada.get("file_path") or entrada.get("path") or ""))
                if ferramenta != "Glob" and re.search(r"(^|/)downloads(/|$)", caminho):
                    return "conteúdo da pasta Downloads (arquivos de terceiros): para ler use /ler"
                return None
            if ferramenta in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
                caminho = str(entrada.get("file_path") or entrada.get("notebook_path") or "")
                motivo = protegido(caminho, self.pasta)
                if motivo:
                    return motivo
                ext = _extensao(caminho)
                if ext in EXTENSOES_PROIBIDAS:
                    return f"script do Windows Script Host ({ext}) não é criado pelo agente"
                if ext in EXTENSOES:
                    partes = [str(entrada.get("content") or ""), str(entrada.get("new_string") or "")]
                    partes += [str(e.get("new_string") or "") for e in (entrada.get("edits") or [])
                               if isinstance(e, dict)]
                    self.codigo("\n".join(partes), EXTENSOES[ext], 0)
                return None
        except Barrado as e:
            return str(e)
        return f"ferramenta '{ferramenta}' não é conhecida pelo porteiro"


# ---------------------------------------------------------------- entrada pelo Claude CLI
def _registrar(log: Optional[str], chamada: dict, motivo: Optional[str]) -> None:
    if not log:
        return
    try:
        entrada = chamada.get("tool_input") or {}
        if not isinstance(entrada, dict):
            entrada = {}
        resumo = str(entrada.get("command") or entrada.get("file_path") or entrada.get("path") or "")[:300]
        linha = {"quando": datetime.now().isoformat(timespec="seconds"), "ferramenta": chamada.get("tool_name"),
                 "decisao": "barrado" if motivo else "liberado", "motivo": motivo, "alvo": resumo}
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    except OSError:
        pass


def main(argv: list[str], entrada: Optional[bytes] = None) -> int:
    log = argv[argv.index("--log") + 1] if "--log" in argv[:-1] else None
    pasta = argv[argv.index("--pasta") + 1] if "--pasta" in argv[:-1] else None
    chamada: dict = {}
    try:
        bruto = entrada if entrada is not None else sys.stdin.buffer.read()
        chamada = json.loads(bruto.decode("utf-8", errors="replace") or "{}")
        if not isinstance(chamada, dict):
            raise ValueError("JSON inesperado")
        motivo = Porteiro(pasta).decidir(chamada)
    except Exception as e:  # noqa: BLE001  falha segura: erro aqui = barrado
        motivo = f"o porteiro falhou ao conferir ({type(e).__name__}); por segurança, barrei"
    _registrar(log, chamada if isinstance(chamada, dict) else {}, motivo)
    if motivo:
        _erro(f"Porteiro do Secretário barrou: {motivo}. É uma exceção fixa: não tente contornar. "
              "Se isso for necessário para o pedido, explique em 'pendencias'.\n")
        return 2
    return 0


def _erro(texto: str) -> None:
    """Sempre em UTF-8 (o console do Windows usaria cp1252 e quebraria os acentos)."""
    try:
        sys.stderr.buffer.write(texto.encode("utf-8"))
        sys.stderr.flush()
    except (AttributeError, OSError, ValueError):
        sys.stderr.write(texto)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001
        _erro("Porteiro do Secretário barrou: erro inesperado; por segurança, barrei.\n")
        sys.exit(2)
