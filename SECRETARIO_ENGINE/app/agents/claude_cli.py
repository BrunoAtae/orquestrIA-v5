"""Chamada do Claude Code por linha de comando (`claude -p`), dentro de limites fixos.

Limites que ESTE código impõe (o modelo não escolhe):
- Sempre pela assinatura (login claude.ai): ANTHROPIC_API_KEY e ANTHROPIC_AUTH_TOKEN são retirados
  do ambiente do processo filho, senão o uso iria para a API paga (P-06).
- Ferramentas: só as da lista recebida (padrão: nenhuma). `--permission-mode dontAsk` recusa o resto.
- Pasta de trabalho fixa; nada de configurações, plugins, hooks ou MCP do usuário
  (`--setting-sources project` numa pasta sem projeto e `--strict-mcp-config`).
- Tempo máximo: ao estourar, o processo e os filhos são encerrados (taskkill /T no Windows).
- Saída em JSON; usa `is_error`, `result`, `num_turns`, `duration_ms` e `session_id`.
- Retomada: `--resume <session_id>` continua uma sessão anterior.
Origem: chamar_claude_cli() do cerebro.py da v2 (sem o Ollama).
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Sequence

log = logging.getLogger("secretario.claude")

VARIAVEIS_DE_API = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
_PISTAS_COTA = ("usage limit", "rate limit", "limit reached", "quota", "too many requests", "429",
                "credit balance", "out of extra usage")
FERRAMENTAS_PERMITIDAS = frozenset({"Read", "Write", "Edit", "Glob", "Grep"})  # nunca Bash nem rede
# Rede só para a pesquisa (Jarvis, 26/11/2026): liberada apenas quando quem chama passa web=True,
# e nunca junto com ferramentas de arquivo (quem lê página da internet não lê nem escreve arquivo).
FERRAMENTAS_WEB = frozenset({"WebSearch", "WebFetch"})
# Mãos no PC (Jarvis, parte 3, 26/11/2026): Bash e arquivos do computador todo, liberados só com pc=True,
# nunca junto da internet. Bloqueios fixos: apagar, formatar, desligar, registro do Windows, contas e os
# segredos do motor (o .env, a pasta privada e o estado do Vault).
FERRAMENTAS_PC = frozenset({"Bash", "Read", "Write", "Edit", "Glob", "Grep"})
BLOQUEIOS_PC = (
    "Bash(rm:*)", "Bash(rmdir:*)", "Bash(del:*)", "Bash(erase:*)", "Bash(rd:*)", "Bash(Remove-Item:*)",
    "Bash(format:*)", "Bash(diskpart:*)", "Bash(shutdown:*)", "Bash(Stop-Computer:*)", "Bash(Restart-Computer:*)",
    "Bash(reg:*)", "Bash(net user:*)", "Bash(cipher:*)", "Bash(vssadmin:*)", "Bash(bcdedit:*)",
    "Bash(winget uninstall:*)", "Bash(winget remove:*)", "Bash(msiexec:*)",  # desinstalar: só o apagador
    "Bash(git push:*)", "Bash(curl:*)", "Bash(wget:*)", "Bash(Invoke-WebRequest:*)", "Bash(iwr:*)",
    "Read(~/.orquestria/**)", "Edit(~/.orquestria/**)", "Read(**/.env)", "Edit(**/.env)",
    "Edit(**/07_SISTEMA_DADOS/**)", "Read(~/.ssh/**)", "Read(~/.claude/**)", "Edit(~/.claude/**)",
    # Quarentena (27/11/2026, opção B da P-42): quem tem mãos no PC não lê arquivo de outras pessoas.
    # A ferramenta Read não abre a pasta Downloads, e o Bash perde os comandos que mostram conteúdo
    # (para os outros arquivos ele usa a Read, que respeita os bloqueios). Conteúdo de terceiros: /ler.
    *(f"Read({p}/**)" for p in ("~/Downloads",)),
    "Bash(cat:*)", "Bash(type:*)", "Bash(more:*)", "Bash(less:*)", "Bash(head:*)", "Bash(tail:*)",
    "Bash(strings:*)", "Bash(Get-Content:*)", "Bash(gc:*)", "Bash(Select-String:*)", "Bash(sls:*)",
    "Bash(findstr:*)", "Bash(grep:*)", "Bash(rg:*)", "Bash(awk:*)", "Bash(sed:*)",
)

# Porteiro (P-42, 27/11/2026): o Claude CLI chama app/core/porteiro.py ANTES de cada ferramenta do modo PC
# (hook PreToolUse). Ele abre o comando por dentro (powershell -Command, cmd /c, python -c, scripts) e barra as
# exceções; o resto continua liberado. Os BLOQUEIOS_PC acima ficam como segunda camada.
PORTEIRO = Path(__file__).resolve().parents[1] / "core" / "porteiro.py"


def _barras(p: Path | str) -> str:
    return str(p).replace("\\", "/")


def config_porteiro(pasta: Optional[Path | str] = None, log: Optional[Path | str] = None,
                    python: Optional[str] = None) -> dict:
    """Configuração extra (--settings) que liga o porteiro a TODAS as ferramentas da sessão."""
    partes = [f'"{_barras(python or sys.executable)}"', "-I", f'"{_barras(PORTEIRO)}"']
    if pasta:
        partes += ["--pasta", f'"{_barras(pasta)}"']
    if log:
        partes += ["--log", f'"{_barras(log)}"']
    return {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
        {"type": "command", "command": " ".join(partes), "timeout": 60}]}]}}


def testar_porteiro(python: Optional[str] = None, rodar=subprocess.run) -> Optional[str]:
    """Falha segura: antes do modo PC, confere que o porteiro barra o proibido e libera o comum.
    None = funcionando. Texto = o modo PC NÃO roda, e o texto diz por quê."""
    casos = (('powershell -Command "Remove-Item C:/qualquer"', 2), ("ls", 0))
    for comando, esperado in casos:
        entrada = json.dumps({"tool_name": "Bash", "tool_input": {"command": comando}}).encode("utf-8")
        try:
            r = rodar([python or sys.executable, "-I", str(PORTEIRO)], input=entrada, capture_output=True,
                      timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            return f"o porteiro não rodou ({e})"
        if r.returncode != esperado:
            return f"o porteiro respondeu {r.returncode} para '{comando}' (esperado {esperado})"
    return None


class ClaudeErro(Exception):
    def __init__(self, codigo: str, mensagem: str, *, cota: bool = False, session_id: Optional[str] = None):
        super().__init__(mensagem)
        self.codigo = codigo  # nao_encontrado | tempo_esgotado | cota | erro_cli | saida_invalida
        self.cota = cota
        self.session_id = session_id


@dataclass(frozen=True)
class Resposta:
    texto: str
    session_id: Optional[str]
    num_turns: Optional[int]
    duration_ms: Optional[int]
    custo_usd: Optional[float]
    modelo: str
    bruto: dict = field(default_factory=dict, repr=False)


def regras_de_pasta(ferramentas: Sequence[str]) -> list[str]:
    """Permissões presas à pasta de trabalho ("./**" = a pasta do processo e o que está dentro).
    Fora dela, o modo dontAsk recusa: ler, procurar e escrever só valem ali dentro."""
    regras = []
    if set(ferramentas) & {"Read", "Glob", "Grep"}:
        regras.append("Read(./**)")
    if set(ferramentas) & {"Write", "Edit"}:
        regras.append("Edit(./**)")
    return regras


def ambiente_sem_api(base: Optional[dict] = None) -> dict:
    env = dict(os.environ if base is None else base)
    for v in VARIAVEIS_DE_API:
        if env.pop(v, None):
            log.warning("%s estava definida e foi retirada: o uso vai pela assinatura, não pela API paga.", v)
    return env


def _matar_arvore(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=30)
        else:
            proc.kill()
    except (OSError, subprocess.SubprocessError):
        proc.kill()


class ClaudeCLI:
    def __init__(self, exe: Optional[str] = None, timeout_s: float = 300):
        self.exe = exe or shutil.which("claude")
        self.timeout_s = timeout_s

    def montar_comando(self, modelo: str, ferramentas: Sequence[str] = (), sistema: Optional[str] = None,
                       retomar: Optional[str] = None, session_id: Optional[str] = None,
                       json_schema: Optional[dict] = None, salvar_sessao: bool = True, web: bool = False,
                       pc: bool = False, pasta: Optional[Path | str] = None,
                       log_porteiro: Optional[Path | str] = None) -> list[str]:
        if not self.exe:
            raise ClaudeErro("nao_encontrado", "O comando 'claude' não foi encontrado neste computador.")
        if web and pc:
            raise ClaudeErro("erro_cli", "Internet e mãos no PC nunca vão juntas.")
        liberadas = FERRAMENTAS_WEB if web else FERRAMENTAS_PC if pc else FERRAMENTAS_PERMITIDAS
        proibidas = set(ferramentas) - liberadas
        if proibidas:
            raise ClaudeErro("erro_cli", f"Ferramenta não autorizada: {', '.join(sorted(proibidas))}.")
        cmd = [self.exe, "-p", "--model", modelo, "--output-format", "json",
               "--permission-mode", "dontAsk", "--setting-sources", "project", "--strict-mcp-config",
               "--disable-slash-commands", "--tools", ",".join(ferramentas) if ferramentas else ""]
        if pc:  # o computador todo, menos os bloqueios fixos
            regras = sorted(set(ferramentas))
        else:
            regras = regras_de_pasta(ferramentas) + sorted(set(ferramentas) & FERRAMENTAS_WEB)
        if regras:
            cmd += ["--allowedTools", ",".join(regras)]
        if pc:
            cmd += ["--disallowedTools", ",".join(BLOQUEIOS_PC)]
            cmd += ["--settings", json.dumps(config_porteiro(pasta, log_porteiro), ensure_ascii=False)]
        if sistema:
            cmd += ["--append-system-prompt", sistema]
        if json_schema is not None:
            cmd += ["--json-schema", json.dumps(json_schema, ensure_ascii=False)]
        if retomar:
            cmd += ["--resume", retomar]
        elif session_id:
            cmd += ["--session-id", session_id]
        if not salvar_sessao:
            cmd += ["--no-session-persistence"]
        return cmd

    def executar(self, prompt: str, modelo: str, pasta: Path | str, ferramentas: Sequence[str] = (),
                 sistema: Optional[str] = None, retomar: Optional[str] = None, session_id: Optional[str] = None,
                 json_schema: Optional[dict] = None, salvar_sessao: bool = True,
                 timeout_s: Optional[float] = None, web: bool = False, pc: bool = False) -> Resposta:
        pasta = Path(pasta)
        log_porteiro = pasta.parent / f"{pasta.name}.porteiro.jsonl" if pc else None  # fora do alcance do agente
        cmd = self.montar_comando(modelo, ferramentas, sistema, retomar, session_id, json_schema, salvar_sessao,
                                  web, pc, pasta=pasta, log_porteiro=log_porteiro)
        if pc:
            falha = testar_porteiro()
            if falha:
                raise ClaudeErro("erro_cli", f"Modo PC não rodou: {falha}. Sem o porteiro, nada roda.")
        pasta.mkdir(parents=True, exist_ok=True)
        limite = timeout_s or self.timeout_s
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    cwd=str(pasta), env=ambiente_sem_api(), text=True, encoding="utf-8",
                                    errors="replace")
        except OSError as e:
            raise ClaudeErro("nao_encontrado", f"Não consegui executar o Claude: {e}") from e
        try:
            saida, erro = proc.communicate(prompt, timeout=limite)
        except subprocess.TimeoutExpired:
            _matar_arvore(proc)
            proc.communicate()
            raise ClaudeErro("tempo_esgotado", f"O Claude passou de {limite:.0f} s e foi encerrado.",
                             session_id=retomar or session_id) from None
        return self._interpretar(proc.returncode, saida or "", erro or "", modelo)

    @staticmethod
    def _interpretar(codigo: int, saida: str, erro: str, modelo: str) -> Resposta:
        bruto = saida.strip()
        dados: Any = None
        try:
            dados = json.loads(bruto) if bruto else None
        except ValueError:
            dados = None
        if codigo != 0 or not isinstance(dados, dict) or dados.get("is_error"):
            msg = ""
            if isinstance(dados, dict):
                msg = str(dados.get("result") or dados.get("error") or dados.get("subtype") or "")
            msg = (msg or erro.strip() or bruto or f"código {codigo}")[:500]
            cota = any(p in msg.lower() for p in _PISTAS_COTA)
            tipo = "cota" if cota else ("saida_invalida" if codigo == 0 and not isinstance(dados, dict) else "erro_cli")
            sid = dados.get("session_id") if isinstance(dados, dict) else None
            raise ClaudeErro(tipo, msg, cota=cota, session_id=sid)
        texto = dados.get("result")
        if dados.get("structured_output") is not None:
            texto = json.dumps(dados["structured_output"], ensure_ascii=False)
        custo = dados.get("total_cost_usd")
        return Resposta(texto=str(texto or ""), session_id=dados.get("session_id"),
                        num_turns=dados.get("num_turns"), duration_ms=dados.get("duration_ms"),
                        custo_usd=float(custo) if isinstance(custo, (int, float)) else None,
                        modelo=modelo, bruto=dados)

    def verificar(self) -> dict:
        """CLI presente e com login pela assinatura? (sem gastar cota)"""
        if not self.exe:
            return {"ok": False, "motivo": "comando 'claude' não encontrado"}
        try:
            v = subprocess.run([self.exe, "--version"], capture_output=True, text=True, timeout=30,
                               env=ambiente_sem_api())
            a = subprocess.run([self.exe, "auth", "status"], capture_output=True, text=True, timeout=30,
                               env=ambiente_sem_api())
            info = json.loads(a.stdout or "{}")
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            return {"ok": False, "motivo": f"não consegui conferir o Claude: {e}"}
        ok = bool(info.get("loggedIn")) and info.get("authMethod") == "claude.ai"
        return {"ok": ok, "versao": (v.stdout or "").strip(), "logado": bool(info.get("loggedIn")),
                "metodo": info.get("authMethod"), "plano": info.get("subscriptionType"),
                "login_expira": info.get("loginExpiresAt"),
                "motivo": "" if ok else "sem login pela assinatura claude.ai"}
