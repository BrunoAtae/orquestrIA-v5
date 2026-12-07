"""Módulo: o Secretário na nuvem (F3/F5). Atende os pedidos que só existem no servidor multiusuário.

Só funciona com o estado no Supabase (`estado_backend = "supabase"`): é lá que cada pedido tem dono e espaço.
No PC (arquivos), as tarefas respondem com uma frase clara e não mexem em nada.

- `conversa_nuvem` (P0): a mensagem que chegou do app (`POST /v1/mensagens`). Quem entende é o Secretário
  (`app/secretario/conversa.py`): regras primeiro, Haiku pelo Gateway só no difícil.
- `sec_*` (F5): lembretes, aniversários, contas, compras, notas e "ver" (`app/secretario/tarefas_nuvem.py`).
"""
from __future__ import annotations

from typing import Any

from app.core.contracts import Evidence, TaskRequest, TaskType
from app.modulos.base import Modulo, Servicos, Tipo

SO_NA_NUVEM = "Isto só funciona no servidor na nuvem (estado no Supabase)."


class SoNaNuvem(Exception):
    codigo = "so_na_nuvem"


def cliente_da_nuvem(servicos: Servicos):
    arm = servicos.armazem
    return getattr(arm, "cliente", None) if arm is not None else None


class TarefaConversaNuvem:
    """F3: recebe a mensagem e confirma. A F5 troca `responder` pelo Secretário de verdade."""

    def __init__(self, servicos: Servicos, responder=None):
        self.servicos = servicos
        self.responder = responder

    def executar(self, req: TaskRequest, ctx) -> dict[str, Any]:
        if cliente_da_nuvem(self.servicos) is None or not req.context.dono:
            raise SoNaNuvem(SO_NA_NUVEM)
        texto = str(req.payload.get("texto", "")).strip()
        if self.responder is not None:
            return self.responder(req, texto)
        return {"resposta": "Recebi a sua mensagem.", "tipo": "recebido"}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx) -> Evidence:
        ok = isinstance(resultado.get("resposta"), str) and bool(resultado["resposta"].strip())
        return Evidence(verified=ok, verification_method="resposta_ao_usuario")


class ModuloSecretarioNuvem(Modulo):
    nome = "secretario_nuvem"
    mexe_no_pc = False
    tipos = (
        Tipo(TaskType.CONVERSA_NUVEM, "conversa pelo app", simples=True),
        # F5: o Secretário do dia a dia (app/secretario/)
        Tipo(TaskType.SEC_LEMBRETE_CRIAR, "criar lembrete", simples=True),
        Tipo(TaskType.SEC_LEMBRETE_PARAR, "parar lembrete", simples=True),
        Tipo(TaskType.SEC_ANIVERSARIO_CRIAR, "anotar aniversário", simples=True),
        Tipo(TaskType.SEC_CONTA_CRIAR, "anotar conta", simples=True),
        Tipo(TaskType.SEC_CONTA_PAGA, "marcar conta paga", simples=True),
        Tipo(TaskType.SEC_COMPRAS_ADICIONAR, "pôr na lista de compras", simples=True),
        Tipo(TaskType.SEC_COMPRAS_COMPREI, "tirar da lista de compras", simples=True),
        Tipo(TaskType.SEC_NOTA_ANOTAR, "anotar nota", simples=True),
        Tipo(TaskType.SEC_VER, "ver o que tenho", simples=True),
        Tipo(TaskType.SEC_FOTO_LER, "ler foto (receita ou boleto)", simples=True),
        Tipo(TaskType.SEC_FOTO_CONFIRMAR, "confirmar a foto lida", simples=True),
    )

    def __init__(self, servicos: Servicos):
        from app.secretario.conversa import ResponderSecretario   # aqui dentro: o Secretário importa este módulo
        from app.secretario.tarefas_nuvem import TarefaSecretario
        self.servicos = servicos
        self.conversa = TarefaConversaNuvem(servicos, responder=ResponderSecretario(
            servicos, gateway=getattr(servicos, "gateway", None)))   # sem Gateway (F2): só as regras
        self._sec = {t.tipo: TarefaSecretario(servicos, t.tipo) for t in self.tipos
                     if t.tipo is not TaskType.CONVERSA_NUVEM}

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloSecretarioNuvem":
        return cls(servicos)

    def tarefas(self):
        return {TaskType.CONVERSA_NUVEM: self.conversa, **self._sec}
