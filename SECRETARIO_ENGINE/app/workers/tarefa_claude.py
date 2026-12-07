"""Tarefa `claude_local` (P1): o Claude Code faz um trabalho local numa pasta só desta tarefa.

Limites (impostos aqui e em claude_cli.py, nunca pelo modelo):
- Pasta: ~/.orquestria/trabalho/claude/<request_id>/ (ler, procurar e escrever só ali dentro).
- Ferramentas: Read, Write, Edit, Glob, Grep (sem Bash, sem rede). Modelo: haiku, sonnet ou opus.
- Tempo máximo por chamada (padrão 300 s, teto 900 s).
Recuperação (FLUXO.md, "Recuperação após desligar", passo 5):
- A sessão do Claude recebe um id ANTES de começar (passo "sessao" do diário). Se o programa cair no
  meio, a retomada usa `--resume <id>`; se a sessão não chegou a ser gravada, começa de novo.
- O efeito é só local, na pasta da tarefa: refazer é seguro. Antes de refazer, confere se o arquivo
  esperado já está pronto (aí não chama o Claude de novo).
Verificação: com `arquivo_esperado`, o Python lê o arquivo e confere o conteúdo. Sem ele, a prova é só
"o Claude respondeu sem erro" (mais fraca; fica escrito no método).
"""
from __future__ import annotations

import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agents.claude_cli import FERRAMENTAS_PERMITIDAS, ClaudeCLI, ClaudeErro
from app.core.contracts import Evidence, TaskRequest
from app.core.idempotency import DiarioDeEfeitos
from app.workers.executor import Contexto

MODELOS = {"haiku": "haiku", "sonnet": "sonnet", "opus": "opus"}
SISTEMA = ("Você é um executor local do Secretário. Trabalhe só na pasta atual. Não tente contornar "
           "permissões negadas. Ao terminar, responda em uma linha, em português, o que fez.")
RETOMAR = "O programa foi interrompido. Continue a tarefa anterior de onde parou e termine."


def _relativo_seguro(nome: str) -> str:
    win, pos = PureWindowsPath(nome), PurePosixPath(nome.replace("\\", "/"))
    if win.drive or win.root or pos.is_absolute() or ".." in pos.parts or not pos.parts:
        raise ValueError(f"o arquivo esperado deve ficar dentro da pasta da tarefa: {nome!r}")
    return str(pos)


class PayloadClaude(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instrucao: str = Field(min_length=1, max_length=8000)
    modelo: Literal["haiku", "sonnet", "opus"] = "haiku"
    ferramentas: list[str] = Field(default_factory=lambda: ["Read", "Write", "Edit", "Glob"])
    arquivo_esperado: Optional[str] = Field(default=None, max_length=200)
    conteudo_esperado: Optional[str] = Field(default=None, max_length=2000)
    timeout_s: float = Field(default=300, gt=0, le=900)

    @field_validator("ferramentas")
    @classmethod
    def _so_permitidas(cls, v: list[str]) -> list[str]:
        proibidas = set(v) - FERRAMENTAS_PERMITIDAS
        if proibidas:
            raise ValueError(f"ferramenta não autorizada: {', '.join(sorted(proibidas))}")
        return v

    @field_validator("arquivo_esperado")
    @classmethod
    def _dentro(cls, v: Optional[str]) -> Optional[str]:
        return _relativo_seguro(v) if v else v


class TarefaClaude:
    def __init__(self, cli: Optional[ClaudeCLI] = None):
        self.cli = cli or ClaudeCLI()

    @staticmethod
    def pasta(req: TaskRequest, ctx: Contexto) -> Path:
        return ctx.pasta_trabalho / "claude" / req.request_id

    def _arquivo_pronto(self, p: PayloadClaude, pasta: Path) -> Optional[dict]:
        if not p.arquivo_esperado:
            return None
        arq = pasta / p.arquivo_esperado
        if not arq.is_file():
            return None
        if p.conteudo_esperado and p.conteudo_esperado not in arq.read_text(encoding="utf-8", errors="replace"):
            return None
        return {"texto": "(já estava pronto antes da queda)", "session_id": None, "num_turns": 0,
                "duration_ms": 0, "custo_usd": None, "ja_estava_pronto": True}

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadClaude.model_validate(req.payload)
        pasta = self.pasta(req, ctx)
        pasta.mkdir(parents=True, exist_ok=True)
        diario: DiarioDeEfeitos = ctx.diario
        sid = diario.passo("sessao", lambda: str(uuid.uuid4()))
        retomando = diario.estado("claude") == DiarioDeEfeitos.INICIADO

        def chamar() -> dict[str, Any]:
            base = dict(prompt=p.instrucao, modelo=MODELOS[p.modelo], pasta=pasta, ferramentas=p.ferramentas,
                        sistema=SISTEMA, timeout_s=p.timeout_s)
            if retomando:
                try:
                    r = self.cli.executar(**{**base, "prompt": RETOMAR}, retomar=sid)
                except ClaudeErro as e:
                    if e.codigo != "erro_cli":
                        raise
                    r = self.cli.executar(**base)  # a sessão não chegou a ser gravada: começa de novo
            else:
                r = self.cli.executar(**base, session_id=sid)
            return {"texto": r.texto[:4000], "session_id": r.session_id, "num_turns": r.num_turns,
                    "duration_ms": r.duration_ms, "custo_usd": r.custo_usd, "retomado": retomando,
                    "negadas": len(r.bruto.get("permission_denials") or [])}

        resp = diario.passo("claude", chamar, verificar=lambda: self._arquivo_pronto(p, pasta))
        return {"message": resp["texto"][:300] or "o Claude terminou", "pasta": str(pasta), **resp}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        p = PayloadClaude.model_validate(req.payload)
        pasta = self.pasta(req, ctx)
        if p.arquivo_esperado:
            arq = pasta / p.arquivo_esperado
            existe = arq.is_file()
            texto = arq.read_text(encoding="utf-8", errors="replace") if existe else ""
            ok = existe and (not p.conteudo_esperado or p.conteudo_esperado in texto)
            return Evidence(verified=ok, verification_method="arquivo_conferido_pelo_python",
                            details={"arquivo": str(arq), "existe": existe, "tamanho": len(texto),
                                     "conteudo_confere": ok})
        ok = bool(str(resultado.get("texto", "")).strip())
        return Evidence(verified=ok, verification_method="resposta_do_claude_sem_erro",
                        details={"num_turns": resultado.get("num_turns")})
