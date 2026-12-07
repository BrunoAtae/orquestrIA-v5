"""Tarefa do bloco de notas. Mexe só em `01_MEMORIA/BLOCO_DE_NOTAS.md` (só acrescenta).

| Tipo | Nível | Prova |
|---|---|---|
| nota_anotar | P1 | a nota com o número deste pedido está no arquivo, debaixo do assunto |

A resposta devolve o texto INTEIRO que foi anotado: quem ditou por áudio confere o que ficou escrito.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.memory.bloco_notas import BlocoDeNotas
from app.workers.executor import Contexto
from app.workers.tarefas_jarvis import _RE_SEGREDO, LIMITE_TELEGRAM, SegredoRecusado

MAX_NOTA = 6000  # um áudio de 5 minutos dá uns 4 mil caracteres


class PayloadNotaAnotar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assunto: str = Field(min_length=1, max_length=120)
    nota: str = Field(min_length=2, max_length=MAX_NOTA)


class TarefaNotaAnotar:
    def __init__(self, bloco: BlocoDeNotas):
        self.bloco = bloco

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadNotaAnotar.model_validate(req.payload)
        achado = _RE_SEGREDO.search(p.nota) or _RE_SEGREDO.search(p.assunto)
        if achado:
            raise SegredoRecusado(f"A nota tem a palavra \"{achado.group(0)}\" e pode ser senha ou código: segredo "
                                  "não entra no bloco de notas (ele fica no Drive). Nada foi gravado. Se não era "
                                  "segredo, mande de novo trocando essa palavra.")
        guardado = {}
        ctx.diario.passo("anotar", lambda: guardado.setdefault(
            "assunto", self.bloco.anotar(p.assunto, p.nota, req.request_id, ctx.relogio())) or True,
            verificar=lambda: True if self.bloco.tem(req.request_id) else None)
        assunto = guardado.get("assunto") or next(
            (n["assunto"] for n in self.bloco.notas() if n["request_id"] == req.request_id), p.assunto)
        total = len(self.bloco.do_assunto(assunto))
        nota = " ".join(p.nota.split())
        topo = f"📝 Anotei no bloco de notas · {assunto} ({total} {'nota' if total == 1 else 'notas'})"
        pe = f"\n\nPara ver o assunto inteiro: /notas {assunto}"
        cabe = LIMITE_TELEGRAM - len(topo) - len(pe) - 10
        corpo = nota if len(nota) <= cabe else nota[:cabe - 1].rstrip() + "…"
        return {"message": f"{topo}\n\n{corpo}{pe}", "assunto": assunto}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        achada = next((n for n in self.bloco.notas() if n["request_id"] == req.request_id), None)
        return Evidence(verified=achada is not None, verification_method="releitura_do_vault",
                        details={"arquivo": "01_MEMORIA/BLOCO_DE_NOTAS.md",
                                 "assunto": achada["assunto"] if achada else None})


__all__ = ["TarefaNotaAnotar", "PayloadNotaAnotar"]
