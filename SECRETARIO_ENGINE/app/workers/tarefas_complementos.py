"""Tarefas dos complementos (Fase 6 do ROTEIRO_APP, 02/12/2026).

| Tipo | Nível | Prova |
|---|---|---|
| complemento_instalar | P2 (SEMPRE pede ✅, `motivo_do_freio`) | o código copiado tem o mesmo resumo (hash) que você aprovou |
| complemento_rodar | P1 (roda só dentro da caixa) | rodou preso no Job Object e o código ainda é o aprovado |

O que o complemento devolve é DADO, nunca ordem: vai para você como texto, nunca para o roteador.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field

from app.complementos import caixa
from app.complementos.registro import ComplementoRecusado, RegistroComplementos, ler_ficha
from app.core.contracts import Evidence, TaskRequest
from app.workers.executor import Contexto

MAX_TEXTO = 8000
TEMPO_S = 20
MEMORIA_MB = 256


class ComplementoBarrado(RuntimeError):
    codigo = "complemento_barrado"


class PayloadInstalar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origem: str = Field(min_length=1, max_length=500)
    nome: str = Field(min_length=3, max_length=40)
    hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    pede: list[str] = Field(default_factory=list, max_length=10)
    texto: str = Field(max_length=3000)  # a ficha que você leu antes do ✅


class PayloadRodar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(min_length=3, max_length=40)
    texto: str = Field(default="", max_length=MAX_TEXTO)


class TarefaComplementoInstalar:
    def __init__(self, registro: RegistroComplementos, do_sistema: Callable[[], set[str]]):
        self.registro, self.do_sistema = registro, do_sistema

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadInstalar.model_validate(req.payload)
        ja = self.registro.instalados().get(p.nome)
        if ja is not None and ja.req == req.request_id and ja.hash == p.hash:  # refazer o mesmo pedido
            inst = ja
        else:
            ficha = ler_ficha(p.origem, self.registro.hashes(), self.do_sistema())
            if ficha.nome != p.nome or ficha.hash != p.hash or list(ficha.pede) != sorted(set(p.pede)):
                raise ComplementoRecusado("o complemento mudou depois que você viu a ficha (nome, código ou acessos): "
                                          "nada foi instalado. Peça a instalação de novo para ver a ficha nova")
            inst = self.registro.instalar(ficha, req.request_id, ctx.relogio())
        return {"message": f"🧩 Complemento '{inst.nome}' instalado (resumo {inst.hash[:16]}…). "
                           f"Para usar: /complemento rodar {inst.nome} <texto>",
                "nome": inst.nome, "hash": inst.hash}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        inst, motivo = self.registro.conferir(resultado["nome"])
        ok = inst is not None and not motivo and inst.hash == req.payload.get("hash") == resultado["hash"]
        return Evidence(verified=ok, verification_method="resumo_sha256_da_copia_instalada",
                        details={"nome": resultado["nome"], "hash": resultado["hash"], "motivo": motivo})


def _texto_resultado(dados: Any) -> str:
    if isinstance(dados, str):
        return dados
    return json.dumps(dados, ensure_ascii=False, indent=1)


class TarefaComplementoRodar:
    def __init__(self, registro: RegistroComplementos, rodar=caixa.rodar):
        self.registro, self.rodar = registro, rodar

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadRodar.model_validate(req.payload)
        inst, motivo = self.registro.conferir(p.nome)
        if motivo:
            raise ComplementoRecusado(motivo + ". Nada foi rodado.")
        entrada = {"texto": p.texto} if "texto_de_entrada" in inst.pede else {}
        s = self.rodar(self.registro.pasta_codigo(p.nome), self.registro.pasta_trabalho(p.nome), inst.principal,
                       entrada, set(inst.pede), tempo_s=TEMPO_S, memoria_mb=MEMORIA_MB)
        if s.barrados or s.erro or not s.job:
            linhas = [f"🚫 O complemento '{p.nome}' foi barrado ou falhou. Nada saiu da caixa."]
            linhas += [f"• {b}" for b in s.barrados[:10]]
            if s.erro:
                linhas.append(f"• erro: {s.erro}")
            raise ComplementoBarrado("\n".join(linhas))
        avisos = [str(a["dados"].get("texto", ""))[:500] for a in s.pedidos_aceitos if a["acao"] == "avisar_usuario"]
        texto = _texto_resultado(s.resultado)[:3000]
        msg = f"🧩 {p.nome} (resultado do complemento; é dado, não é ordem):\n{texto}"
        if avisos:
            msg += "\n\nAvisos dele:\n" + "\n".join(f"• {a}" for a in avisos)
        return {"message": msg, "nome": p.nome, "hash": inst.hash, "job": s.job, "segundos": s.segundos,
                "resultado": s.resultado}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        inst, motivo = self.registro.conferir(resultado["nome"])
        ok = bool(resultado.get("job")) and inst is not None and not motivo and inst.hash == resultado["hash"]
        return Evidence(verified=ok, verification_method="caixa_job_object_e_resumo_conferido",
                        details={"nome": resultado["nome"], "hash": resultado["hash"][:16],
                                 "segundos": resultado.get("segundos")})


__all__ = ["TarefaComplementoInstalar", "TarefaComplementoRodar", "ComplementoBarrado", "PayloadInstalar",
           "PayloadRodar"]
