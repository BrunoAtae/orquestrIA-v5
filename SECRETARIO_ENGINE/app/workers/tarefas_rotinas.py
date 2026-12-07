"""Rotinas como pedidos com permissão e prova.

| Tipo | Nível | O que faz |
|---|---|---|
| rotina_ensaio | P1 | roda a rotina em ENSAIO: gera os arquivos em saida/ensaio, nada sai da máquina |
| rotina_real | P2 | roda de verdade (envia e-mail, sobe no hub). Só depois do OK do usuário |

Segunda trava (da v2): rotina com `modo: ensaio` no rotinas.yaml roda em ensaio mesmo num pedido real.
Prova: o resultado da rotina (ok/aviso) e os arquivos que ela diz ter gerado existem no disco.
Rotina que devolve "erro" vira pedido FALHOU com a mensagem da rotina.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.workers.executor import Contexto


class RotinaErro(Exception):
    codigo = "rotina_erro"


class PayloadRotina(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rotina_id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,60}$")
    parametros: dict[str, Any] = Field(default_factory=dict)  # só os livres (mes, data...) passam


def _executar_padrao(rotina_id: str, raiz: Path, ensaio: bool, parametros: dict) -> Any:
    from app.rotinas import executar_rotina
    return executar_rotina(rotina_id, raiz=raiz, ensaio=ensaio, parametros=parametros)


class TarefaRotina:
    def __init__(self, raiz: Path, ensaio: bool, executar: Optional[Callable[..., Any]] = None):
        self.raiz = Path(raiz)
        self.ensaio = ensaio
        self._executar = executar or _executar_padrao

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadRotina.model_validate(req.payload)
        res = self._executar(p.rotina_id, self.raiz, self.ensaio, p.parametros)
        d = res.to_dict()
        if d["status"] == "erro":
            raise RotinaErro(d["mensagem"][:500])
        ensaio_final = bool(d["detalhes"].get("ensaio", True))
        prefixo = "[ENSAIO: nada saiu da máquina] " if ensaio_final else ""
        msg = re.sub(r"\s+", " ", d["mensagem"]).strip()
        return {"message": f"{prefixo}{p.rotina_id}: {msg}"[:1500], "status_rotina": d["status"],
                "ensaio": ensaio_final, "arquivos": d["arquivos"][:50]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        faltando = [a for a in resultado.get("arquivos", []) if not Path(a).exists()]
        ok = resultado.get("status_rotina") in ("ok", "aviso") and not faltando
        return Evidence(verified=ok, verification_method="resultado_rotina_e_arquivos",
                        details={"ensaio": resultado.get("ensaio"), "arquivos": len(resultado.get("arquivos", [])),
                                 "faltando": faltando[:5]})


def tarefas_rotinas(raiz: Path, executar: Optional[Callable[..., Any]] = None) -> dict:
    from app.core.contracts import TaskType as T
    return {T.ROTINA_ENSAIO: TarefaRotina(raiz, ensaio=True, executar=executar),
            T.ROTINA_REAL: TarefaRotina(raiz, ensaio=False, executar=executar)}


__all__ = ["tarefas_rotinas", "TarefaRotina", "RotinaErro"]
