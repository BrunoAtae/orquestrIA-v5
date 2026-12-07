"""Maestro único (27/11/2026, decisão do usuário: a conversa também pode programar o próprio sistema).

Três tarefas, com duas travas (o seu ✅ no Telegram e o seu clique em Merge no GitHub):
1. `programar` (P1): uma CÓPIA isolada do repositório (git worktree, ramo maestro/<pedido>), em
   <pasta_privada>/programar/<pedido>/. O Claude (Sonnet) só lê e escreve ali dentro (Read, Write, Edit, Glob,
   Grep: sem comandos, sem internet). Quem roda os testes é o PYTHON, não o modelo (até 2 chances de corrigir).
   Passou: o Python grava um commit no ramo e cria o pedido `programar_aplicar`.
   A pasta .claude/ do projeto (configurações com acesso amplo) é tirada da cópia antes do Claude entrar e
   reposta depois: a cópia nunca herda aquele acesso, e mudança nela nunca entra no commit.
2. `programar_aplicar` (P2, SEMPRE pede o seu ✅): sobe o ramo para o GitHub e abre um PEDIDO DE REVISÃO (pull
   request). NÃO junta no main (decisão do usuário, 02/12/2026: código só entra no main pelo clique dele em Merge).
   Só sobe ramos maestro/req-*, nunca o main, nunca à força.
3. `programar_atualizar` (P2, SEMPRE pede o seu ✅; comando /atualizar): depois do Merge, traz o main do GitHub
   para a pasta do motor. Só avança (fast-forward): pasta com mudança não salva, fora do main, ou com salvamento
   que o GitHub não tem = recusa. Roda os testes; falhou = volta ao commit de antes. Passou = pede para religar
   (arquivo RELIGAR -> saída 4 -> o supervisor religa na hora).
Nada é concluído sem evidência, conferida pelo Python (commit, ramo no GitHub, pedido de revisão, main igual).
Limite conhecido: um segundo /programar antes do Merge do primeiro parte do código sem o primeiro.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.agents.claude_cli import ClaudeCLI, ClaudeErro, ambiente_sem_api
from app.core.contracts import Evidence, TaskRequest, TaskType
from app.workers.executor import Contexto
from app.workers.testados import ja_testado

log = logging.getLogger("secretario.programar")

GIT = shutil.which("git") or "git"
GH = shutil.which("gh") or "gh"
REMOTO, PRINCIPAL = "origin", "main"
TENTATIVAS_CORRIGIR = 2
AUTOR = ["-c", "user.name=Maestro (OrquestrIA)", "-c", "user.email=maestro@orquestria.local"]
PROTEGIDOS = (".claude",)  # nunca entram na cópia nem no commit

SISTEMA = (
    "Você é o programador do Secretário (o próprio sistema do usuário), trabalhando numa CÓPIA do repositório: "
    "a pasta atual. Você só lê e edita arquivos aqui dentro; não roda comandos (quem roda os testes é o sistema, "
    "depois de você). O motor Python fica em SECRETARIO_ENGINE/ (mapa em SECRETARIO_ENGINE/LEIA-ME.md; testes em "
    "SECRETARIO_ENGINE/tests/). Regras: mude o mínimo necessário; mantenha o estilo do código e os comentários em "
    "português; acrescente ou ajuste testes para o que mudou; nunca enfraqueça travas de segurança (permissões "
    "P0/P1/P2, freio, porteiro, quarentena, segredos fora do Vault); nunca coloque segredo em arquivo. "
    "Ao terminar, responda em português simples, em até 8 linhas, o que mudou e por quê."
)
CORRIGIR = "Os testes falharam depois da sua mudança. Corrija (sem apagar teste que estava passando). Saída:\n{saida}"


def git(repo: Path, *args: str, timeout: float = 120, ok: bool = True) -> str:
    r = subprocess.run([GIT, "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    if ok and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} falhou: {(r.stderr or r.stdout).strip()[:400]}")
    return (r.stdout or "").strip()


def rodar_pytest(pasta_engine: Path, timeout: float = 900) -> tuple[bool, str]:
    """Os testes do motor, rodados pelo Python (nunca pelo modelo). Devolve (passou, final da saída)."""
    py = sys.executable.replace("pythonw.exe", "python.exe")
    try:
        r = subprocess.run([py, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=str(pasta_engine),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           env=ambiente_sem_api())
    except subprocess.TimeoutExpired:
        return False, f"os testes passaram de {timeout:.0f} s"
    saida = ((r.stdout or "") + (r.stderr or "")).strip()
    return r.returncode == 0, saida[-3000:]


def ultima_linha(saida: str) -> str:
    linhas = [x.strip() for x in saida.splitlines() if x.strip()]
    return linhas[-1][:200] if linhas else ""


class PayloadProgramar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pedido: str = Field(min_length=10, max_length=8000)


class PayloadAplicar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    branch: str = Field(pattern=r"^maestro/req-\d{8}-\d{4,}$")
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    base: str = Field(pattern=r"^[0-9a-f]{40}$")
    pasta: str = Field(max_length=1000)
    resumo: str = Field(default="", max_length=2000)
    arquivos: str = Field(default="", max_length=2000)
    testes: str = Field(default="", max_length=300)


Testes = Callable[[Path], tuple[bool, str]]


class TarefaProgramar:
    def __init__(self, cli: ClaudeCLI, repo: Path, pasta: Path, modelo: str = "sonnet", timeout_s: float = 1200,
                 testes: Testes = rodar_pytest):
        self.cli, self.repo, self.pasta, self.modelo, self.timeout_s, self.testes = (
            cli, Path(repo), Path(pasta), modelo, timeout_s, testes)

    def copia(self, req: TaskRequest) -> Path:
        return self.pasta / req.request_id

    @staticmethod
    def ramo(req: TaskRequest) -> str:
        return f"maestro/{req.request_id.lower()}"

    def _preparar(self, req: TaskRequest) -> dict:
        copia, ramo = self.copia(req), self.ramo(req)
        base = git(self.repo, "rev-parse", "HEAD")
        if not (copia / ".git").exists():
            copia.parent.mkdir(parents=True, exist_ok=True)
            existe = git(self.repo, "branch", "--list", ramo)
            if existe:
                git(self.repo, "worktree", "add", str(copia), ramo)
            else:
                git(self.repo, "worktree", "add", "-b", ramo, str(copia), base)
        return {"base": git(copia, "rev-parse", "HEAD"), "ramo": ramo}

    def _sem_protegidos(self, copia: Path) -> None:
        for nome in PROTEGIDOS:
            shutil.rmtree(copia / nome, ignore_errors=True)

    def _repor_protegidos(self, copia: Path) -> None:
        for nome in PROTEGIDOS:
            shutil.rmtree(copia / nome, ignore_errors=True)
            git(copia, "checkout", "HEAD", "--", nome, ok=False)  # volta o que é do repositório, como estava

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadProgramar.model_validate(req.payload)
        diario = ctx.diario
        prep = diario.passo("copia", lambda: self._preparar(req))
        copia = self.copia(req)
        sid = diario.passo("sessao", lambda: str(uuid.uuid4()))
        self._sem_protegidos(copia)
        try:
            def programar() -> dict:
                r = self.cli.executar(p.pedido, self.modelo, copia, ferramentas=["Read", "Write", "Edit", "Glob", "Grep"],
                                      sistema=SISTEMA, session_id=sid, timeout_s=self.timeout_s)
                return {"texto": r.texto[:2000]}
            resp = diario.passo("claude", programar, verificar=lambda: None)
            ok, saida = self.testes(copia / "SECRETARIO_ENGINE")
            for _ in range(TENTATIVAS_CORRIGIR):
                if ok:
                    break
                try:
                    r = self.cli.executar(CORRIGIR.format(saida=saida[-2500:]), self.modelo, copia,
                                          ferramentas=["Read", "Write", "Edit", "Glob", "Grep"], sistema=SISTEMA,
                                          retomar=sid, timeout_s=self.timeout_s)
                    resp = {"texto": r.texto[:2000]}
                except ClaudeErro as e:
                    log.warning("programar: não consegui pedir a correção: %s", e)
                    break
                ok, saida = self.testes(copia / "SECRETARIO_ENGINE")
        finally:
            self._repor_protegidos(copia)
        git(copia, "add", "-A")
        mudou = git(copia, "diff", "--cached", "--name-only").splitlines()
        if not mudou:
            raise RuntimeError("O Claude não mudou nenhum arquivo. Nada para aplicar.")
        if not ok:
            raise RuntimeError(f"Os testes continuaram falhando depois de {TENTATIVAS_CORRIGIR} correções. "
                               f"Nada foi aplicado; a cópia ficou em {copia}. Final da saída: {ultima_linha(saida)}")
        git(copia, *AUTOR, "commit", "-q", "-m", f"Maestro ({req.request_id}): {p.pedido[:60]}")
        commit = git(copia, "rev-parse", "HEAD")
        arquivos = ", ".join(mudou[:20]) + (f" (+{len(mudou) - 20})" if len(mudou) > 20 else "")
        testes = ultima_linha(saida)
        filho = ctx.estado.criar(TaskType.PROGRAMAR_APLICAR, {
            "branch": prep["ramo"], "commit": commit, "base": prep["base"], "pasta": str(copia),
            "resumo": resp["texto"][:2000], "arquivos": arquivos[:2000], "testes": testes},
            origem="maestro", quando=ctx.relogio(), parent_id=req.request_id,
            chave_idempotencia=f"programar:{req.request_id}")
        return {"message": f"mudança pronta e testada ({testes}). Arquivos: {arquivos}. "
                           f"Aprove o pedido {filho.request_id} no Telegram para eu abrir o pedido de revisão no GitHub",
                "commit": commit, "ramo": prep["ramo"], "testes_ok": True, "testes": testes,
                "aplicar": filho.request_id, "resumo": resp["texto"][:2000]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        commit = str(resultado.get("commit") or "")
        existe = bool(commit) and subprocess.run([GIT, "-C", str(self.repo), "cat-file", "-e", f"{commit}^{{commit}}"],
                                                 capture_output=True).returncode == 0
        ok = existe and bool(resultado.get("testes_ok"))
        return Evidence(verified=ok, verification_method="commit_conferido_e_testes_rodados_pelo_python",
                        details={"commit": commit, "testes": resultado.get("testes"), "aplicar": resultado.get("aplicar")})


class GitHub:
    """Conversa com o GitHub: git (subir o ramo) e gh (pedido de revisão). Nos testes entra um falso no lugar do gh."""

    def __init__(self, remoto: str = REMOTO, principal: str = PRINCIPAL):
        self.remoto, self.principal = remoto, principal

    def no_remoto(self, repo: Path, ramo: str) -> str:
        """O commit do ramo no GitHub ('' = o ramo não existe lá)."""
        saida = git(repo, "ls-remote", self.remoto, f"refs/heads/{ramo}", timeout=60)
        return saida.split()[0] if saida else ""

    def subir(self, repo: Path, ramo: str, commit: str) -> None:
        if not ramo.startswith("maestro/req-"):  # trava: só ramos do /programar, nunca o main
            raise RuntimeError(f"recusei subir o ramo {ramo}: só subo ramos maestro/req-*")
        git(repo, "push", self.remoto, f"{commit}:refs/heads/{ramo}", timeout=180)  # sem --force

    def _gh(self, repo: Path, *args: str) -> str:
        r = subprocess.run([GH, *args], cwd=str(repo), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
        if r.returncode != 0:
            raise RuntimeError(f"gh {args[0]} {args[1]} falhou: {(r.stderr or r.stdout).strip()[:400]}")
        return (r.stdout or "").strip()

    def pedido_do_ramo(self, repo: Path, ramo: str) -> str:
        """O endereço do pedido de revisão já aberto para o ramo ('' = nenhum)."""
        return self._gh(repo, "pr", "list", "--head", ramo, "--state", "all", "--json", "url", "--jq", ".[0].url")

    def abrir_pedido(self, repo: Path, ramo: str, titulo: str, corpo: str) -> str:
        saida = self._gh(repo, "pr", "create", "--base", self.principal, "--head", ramo, "--title", titulo,
                         "--body", corpo)
        return saida.splitlines()[-1].strip() if saida else ""


def _titulo(p: PayloadAplicar) -> str:
    primeira = next((x.strip() for x in p.resumo.splitlines() if x.strip()), "mudança do /programar")
    return f"Maestro: {primeira[:70]}"


def _corpo(req: TaskRequest, p: PayloadAplicar) -> str:
    return (f"Mudança feita pelo /programar e aprovada com ✅ no Telegram (pedido {req.request_id}).\n\n"
            f"**O que mudou:**\n{p.resumo or '(sem resumo)'}\n\n**Arquivos:** {p.arquivos or '-'}\n\n"
            f"**Testes (rodados pelo Python na cópia):** {p.testes or '-'}\n\n"
            "Depois do Merge, mande /atualizar no Telegram para o motor carregar o código novo.")


class TarefaProgramarAplicar:
    """Depois do ✅: sobe o ramo e abre o pedido de revisão no GitHub. Não toca no main (quem junta é o Merge)."""

    def __init__(self, repo: Path, github: Optional[GitHub] = None):
        self.repo, self.github = Path(repo), github or GitHub()

    def _comandos_na_mao(self, p: PayloadAplicar) -> str:
        return (f"O ramo continua salvo no PC. Para subir à mão, na pasta {self.repo}: "
                f"git push {self.github.remoto} {p.branch}  e depois  gh pr create --base {self.github.principal} "
                f"--head {p.branch} --fill")

    def _subir(self, p: PayloadAplicar) -> dict:
        try:
            if self.github.no_remoto(self.repo, p.branch) != p.commit:
                self.github.subir(self.repo, p.branch, p.commit)
            confere = self.github.no_remoto(self.repo, p.branch)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"Não consegui subir a mudança para o GitHub ({e}). {self._comandos_na_mao(p)}") from None
        if confere != p.commit:
            raise RuntimeError(f"O GitHub não ficou com o commit certo. {self._comandos_na_mao(p)}")
        return {"ramo": p.branch, "commit": p.commit}

    def _ja_subiu(self, p: PayloadAplicar) -> Optional[dict]:
        try:
            return {"ramo": p.branch, "commit": p.commit} if self.github.no_remoto(self.repo, p.branch) == p.commit \
                else None
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            return None

    def _abrir(self, req: TaskRequest, p: PayloadAplicar) -> dict:
        try:
            url = self.github.pedido_do_ramo(self.repo, p.branch) or \
                self.github.abrir_pedido(self.repo, p.branch, _titulo(p), _corpo(req, p))
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"O ramo subiu, mas não consegui abrir o pedido de revisão ({e}). Abra no GitHub: "
                               f"gh pr create --base {self.github.principal} --head {p.branch} --fill") from None
        if not url:
            raise RuntimeError("O GitHub não devolveu o endereço do pedido de revisão.")
        return {"url": url}

    def _ja_abriu(self, p: PayloadAplicar) -> Optional[dict]:
        try:
            url = self.github.pedido_do_ramo(self.repo, p.branch)
        except (RuntimeError, OSError, subprocess.TimeoutExpired):
            return None
        return {"url": url} if url else None

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadAplicar.model_validate(req.payload)
        ctx.diario.passo("subir", lambda: self._subir(p), verificar=lambda: self._ja_subiu(p))
        pedido = ctx.diario.passo("pedido_de_revisao", lambda: self._abrir(req, p), verificar=lambda: self._ja_abriu(p))
        git(self.repo, "worktree", "remove", "--force", p.pasta, ok=False)  # a cópia já cumpriu o papel
        return {"message": f"pedido de revisão aberto no GitHub: {pedido['url']} . Confira e clique em Merge; "
                           "depois mande /atualizar para o motor carregar o código novo",
                "commit": p.commit, "ramo": p.branch, "pedido_de_revisao": pedido["url"]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        p = PayloadAplicar.model_validate(req.payload)
        no_github = self._ja_subiu(p) is not None
        url = str(resultado.get("pedido_de_revisao") or "")
        return Evidence(verified=no_github and bool(url),
                        verification_method="ramo_no_github_e_pedido_de_revisao_conferidos",
                        details={"commit": p.commit, "ramo": p.branch, "pedido_de_revisao": url})


class PayloadAtualizar(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TarefaProgramarAtualizar:
    """/atualizar: traz o main do GitHub para a pasta do motor (só avança), testa e religa."""

    def __init__(self, repo: Path, arquivo_religar: Path, testes: Testes = rodar_pytest,
                 remoto: str = REMOTO, principal: str = PRINCIPAL, andamento: Any = None):
        self.repo, self.arquivo_religar, self.testes = Path(repo), Path(arquivo_religar), testes
        self.remoto, self.principal = remoto, principal
        self.andamento = andamento  # 02/12/2026: os testes levam ~4 min calados; avisa antes para não parecer travado
        self.ja_testado = ja_testado  # 02/12/2026: árvore já aprovada na bateria inteira neste PC = não repete

    def _avisar(self, rid: str, texto: str) -> None:
        if self.andamento is None:
            return
        try:
            self.andamento.registrar(rid, texto, titulo="/atualizar")
        except Exception as e:  # noqa: BLE001 - aviso nunca derruba a atualização
            log.warning("atualizar %s: aviso de andamento falhou: %s", rid, type(e).__name__)

    def _atualizar(self, rid: str = "") -> dict:
        ramo = git(self.repo, "branch", "--show-current")
        if ramo != self.principal:
            raise RuntimeError(f"A pasta do motor está no ramo '{ramo or '(nenhum)'}', não no {self.principal}. "
                               "Nada foi mudado.")
        if git(self.repo, "status", "--porcelain", "--untracked-files=no"):
            raise RuntimeError("A pasta do motor tem mudanças que não foram salvas (commit). "
                               "Salve ou desfaça essas mudanças e peça de novo.")
        try:
            git(self.repo, "fetch", "-q", self.remoto, self.principal, timeout=180)
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"Não consegui falar com o GitHub ({e}). Nada foi mudado.") from None
        antes = git(self.repo, "rev-parse", "HEAD")
        alvo = git(self.repo, "rev-parse", f"{self.remoto}/{self.principal}")
        if antes == alvo:
            return {"antes": antes, "depois": antes, "testes": "nada novo no GitHub", "mudou": False}
        ancestral = subprocess.run([GIT, "-C", str(self.repo), "merge-base", "--is-ancestor", antes, alvo],
                                   capture_output=True).returncode == 0
        if not ancestral:
            so_aqui = git(self.repo, "log", "--oneline", "-5", f"{alvo}..{antes}").replace("\n", "; ")
            raise RuntimeError("Este PC tem salvamentos que o GitHub ainda não tem, então não dá para só avançar. "
                               f"Suba-os como pedido de revisão antes ({so_aqui[:400]}). Nada foi mudado.")
        git(self.repo, "merge", "--ff-only", "-q", alvo)
        novos = git(self.repo, "rev-list", "--count", f"{antes}..{alvo}", ok=False) or "?"
        arvore = git(self.repo, "rev-parse", "HEAD^{tree}", ok=False)
        if self.ja_testado(arvore):  # 02/12/2026: o mesmo conteúdo já passou na bateria inteira neste PC
            self._avisar(rid, f"🔄 Baixei o código novo do GitHub ({novos} salvamento(s)). Esse mesmo código já passou "
                              "em todos os testes neste PC, então não repito: religando já.")
            return {"antes": antes, "depois": alvo, "mudou": True,
                    "testes": f"já testado neste PC (árvore {arvore[:10]}); não repeti"}
        self._avisar(rid, f"🔄 Baixei o código novo do GitHub ({novos} salvamento(s)). Agora rodo os testes antes de "
                          "religar: leva uns 4 minutos e o bot fica sem responder nesse tempo. Aviso quando terminar.")
        ok, saida = self.testes(self.repo / "SECRETARIO_ENGINE")
        if not ok:
            git(self.repo, "reset", "--hard", antes)  # só desfaz o avanço que acabou de fazer (a pasta estava limpa)
            raise RuntimeError(f"Depois de atualizar, os testes falharam; voltei ao código de antes. "
                               f"Final: {ultima_linha(saida)}")
        return {"antes": antes, "depois": alvo, "testes": ultima_linha(saida), "mudou": True}

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        PayloadAtualizar.model_validate(req.payload)
        feito = ctx.diario.passo("atualizar", lambda: self._atualizar(req.request_id))
        if not feito["mudou"]:
            return {"message": "o motor já está igual ao GitHub; nada para atualizar", **feito}
        self.arquivo_religar.parent.mkdir(parents=True, exist_ok=True)
        self.arquivo_religar.write_text(req.request_id, encoding="utf-8")
        return {"message": f"motor atualizado com o GitHub (commit {feito['depois'][:10]}, testes: {feito['testes']}). "
                           "Vou religar em instantes para carregar o código novo", **feito}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        depois = str(resultado.get("depois") or "")
        igual = bool(depois) and git(self.repo, "rev-parse", "HEAD", ok=False) == depois
        return Evidence(verified=igual, verification_method="main_do_motor_igual_ao_github_conferido_pelo_git",
                        details={"antes": resultado.get("antes"), "depois": depois, "testes": resultado.get("testes")})
