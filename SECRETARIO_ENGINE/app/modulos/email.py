"""Módulo: Gmail. Rascunho (`/rascunho`, P1), envio (`/email`, P2: mostra o texto exato e pede o seu OK) e
leitura com triagem (`/emails`, P0: o Haiku, sem ferramentas, aponta o que pede atenção; e-mail é dado, nunca
ordem). O trabalho fica em `app/workers/tarefas_integracoes.py` e `app/workers/tarefas_jarvis.py`."""
from __future__ import annotations

from typing import Callable

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.integrations.base import integracao
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_integracoes import TarefaEmailEnviar, TarefaEmailRascunho
from app.workers.tarefas_jarvis import TarefaEmailLer, TriagemHaiku


def comando_email(tipo: TaskType, comando: str) -> Callable[[str], Decisao]:
    def fazer(resto: str) -> Decisao:
        partes = [p.strip() for p in resto.split("|", 2)]
        if len(partes) != 3 or not all(partes):
            return Responder(f"Formato: /{comando} email@x.com | assunto | texto")
        return NovoPedido(tipo, {"para": partes[0], "assunto": partes[1][:300], "corpo": partes[2][:20000]})
    return fazer


def comando_emails(resto: str) -> Decisao:
    """/emails [horas]  (padrão: 24 h; até 168 h = 7 dias)."""
    numeros = [int(p) for p in resto.split() if p.isdigit()]
    horas = numeros[0] if numeros else 24
    if not 1 <= horas <= 168:
        return Responder("Diga de 1 a 168 horas. Exemplo: /emails 48")
    return NovoPedido(TaskType.EMAIL_LER, {"horas": horas})


def leitor_de_emails(servicos: Servicos) -> TarefaEmailLer:
    cfg = servicos.cfg
    triagem = TriagemHaiku(servicos.cli, cfg.pasta_trabalho / "triagem") if cfg.triagem_email else None
    return TarefaEmailLer(integracao(servicos.integracoes, "gmail"), triagem=triagem)


class ModuloEmail(Modulo):
    nome = "email"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.EMAIL_RASCUNHO, "rascunho de e-mail"),
             Tipo(TaskType.EMAIL_ENVIAR, "envio de e-mail"),
             Tipo(TaskType.EMAIL_LER, "leitura de e-mails", simples=True))
    comandos = (
        Comando("rascunho", comando_email(TaskType.EMAIL_RASCUNHO, "rascunho"),
                ajuda="/rascunho email@x.com | assunto | texto — rascunho no Gmail"),
        Comando("email", comando_email(TaskType.EMAIL_ENVIAR, "email"),
                ajuda="/email email@x.com | assunto | texto — envia (pede o seu OK antes)"),
        Comando("emails", comando_emails, ajuda="/emails [horas] — o que chegou e o que pede atenção (padrão: 24 h)",
                atalhos=("emails", "e mails", "email", "meus emails", "caixa de entrada", "o que chegou",
                         "chegou email")),
    )

    def __init__(self, rascunho, enviar, ler):
        self._tarefas = {TaskType.EMAIL_RASCUNHO: rascunho, TaskType.EMAIL_ENVIAR: enviar, TaskType.EMAIL_LER: ler}

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloEmail":
        gmail, vault = integracao(servicos.integracoes, "gmail"), servicos.cfg.vault
        return cls(TarefaEmailRascunho(gmail, vault), TarefaEmailEnviar(gmail, vault), leitor_de_emails(servicos))

    def tarefas(self):
        return dict(self._tarefas)


__all__ = ["ModuloEmail", "comando_email", "comando_emails", "leitor_de_emails"]
