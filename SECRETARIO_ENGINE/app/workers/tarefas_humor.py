"""Tarefa do registro de humor (P-56, Fase 2). Mexe só em `07_SISTEMA_DADOS/humor.json` (só acrescenta).

| Tipo | Nível | Prova |
|---|---|---|
| humor_registrar | P1 | o registro com o número deste pedido está no arquivo, com a nota pedida |

A frase passa pelo mesmo filtro de segredo do bloco de notas: o arquivo fica no Drive.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.humor.registro import RegistroHumor, media_txt, nota_txt
from app.workers.executor import Contexto
from app.workers.tarefas_jarvis import _RE_SEGREDO, SegredoRecusado

MAX_TEXTO = 300


class PayloadHumor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nota: int = Field(ge=1, le=5)
    texto: str = Field(default="", max_length=MAX_TEXTO)


class TarefaHumorRegistrar:
    def __init__(self, registro: RegistroHumor, hoje: Callable[[], date]):
        self.registro, self.hoje = registro, hoje

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadHumor.model_validate(req.payload)
        achado = _RE_SEGREDO.search(p.texto)
        if achado:
            raise SegredoRecusado(f"A frase tem a palavra \"{achado.group(0)}\" e pode ser senha ou código: segredo "
                                  "não entra no registro de humor (ele fica no Drive). Nada foi gravado.")
        r = self.registro.do_pedido(req.request_id) or self.registro.registrar(p.nota, p.texto, req.request_id,
                                                                               ctx.relogio())
        media = media_txt(self.registro.media(self.hoje(), 7))
        frase = f" · {r.texto}" if r.texto else ""
        return {"message": f"Humor anotado: {nota_txt(r.nota)}{frase}\nMédia dos últimos 7 dias: {media}",
                "id": r.id, "nota": r.nota}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        r = self.registro.do_pedido(req.request_id)
        ok = r is not None and r.id == resultado["id"] and r.nota == resultado["nota"]
        return Evidence(verified=ok, verification_method="releitura_humor_json",
                        details={"arquivo": "07_SISTEMA_DADOS/humor.json", "id": resultado["id"]})


__all__ = ["TarefaHumorRegistrar", "PayloadHumor", "MAX_TEXTO"]
