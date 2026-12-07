"""Módulo: receitas que deram certo (Fase 6 do ROTEIRO_APP, 02/12/2026; ideia inspirada no Hermes Agent).

- Quando um plano do Maestro termina com prova, a rodada guarda o passo a passo como RASCUNHO e avisa você.
- `/maestro <pedido>` parecido com uma receita APROVADA: em vez de planejar do zero, eu ofereço:
  `/receita usar N` (reaproveita; o plano ainda pede o seu ✅ para rodar) ou `/receita nova` (pensa do zero).
- `/receitas` lista; `/receita N` mostra; `/receita aprovar N` (SEMPRE pede ✅); `/receita arquivar N`.
- Receita aprovada que falha ao ser usada volta para revisão (sai das ofertas).
O livro fica em `app/receitas/livro.py`; o estado, em `07_SISTEMA_DADOS/receitas.json`.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Optional

from app.core.contracts import TERMINAIS, TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Ligacoes, Modulo, Servicos, Tipo
from app.receitas.livro import NOME_SITUACAO, LivroReceitas
from app.workers.tarefas_receitas import TarefaReceitaAprovar, TarefaReceitaMudar

log = logging.getLogger("secretario.receitas")
AJUDA = ("/receitas — passo a passo que já deu certo; /receita N | aprovar N | usar N | arquivar N "
         "(aprovar sempre pede o seu ✅)")
INTERVALO_S = 30


class ModuloReceitas(Modulo):
    nome = "receitas"
    mexe_no_pc = False  # só lê pedidos e escreve o próprio livro; usar a receita cria o maestro_executar de sempre
    tipos = (Tipo(TaskType.RECEITA_APROVAR, "aprovar receita"), Tipo(TaskType.RECEITA_MUDAR, "arquivar receita"))

    def __init__(self, livro: LivroReceitas, estado=None, relogio: Callable = None):
        self.livro, self.estado, self.relogio = livro, estado, relogio
        self.aprovar = TarefaReceitaAprovar(livro)
        self.mudar = TarefaReceitaMudar(livro)
        self.comandos = (Comando("receita", self._comando, ajuda=AJUDA),
                         Comando("receitas", lambda _resto: Responder(self.lista())))
        self._avisar: Optional[Callable[[str], None]] = None
        self._oferta: Optional[tuple[str, int]] = None  # (pedido, receita) da última oferta
        self._pular: Optional[str] = None               # "/receita nova": este pedido passa sem oferta
        self._ultima = 0.0

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloReceitas":
        return cls(LivroReceitas(servicos.cfg.pasta_estado), servicos.estado, servicos.relogio)

    def tarefas(self):
        return {TaskType.RECEITA_APROVAR: self.aprovar, TaskType.RECEITA_MUDAR: self.mudar}

    def ligar(self, ligacoes: Ligacoes) -> None:
        self._avisar = ligacoes.avisar_dono

    # ---------------------------------------------------------------- aprender (a cada 30 s)
    def rodada(self, agora_s: Optional[float] = None) -> None:
        agora_s = time.monotonic() if agora_s is None else agora_s
        if self.estado is None or agora_s - self._ultima < INTERVALO_S:
            return
        self._ultima = agora_s
        if self.relogio is not None:
            self.livro.iniciar(self.relogio())
        for req in self.estado.listar():
            if req.task_type is not TaskType.MAESTRO_EXECUTAR or req.status not in TERMINAIS:
                continue
            aviso = self.livro.observar(req)
            if aviso and self._avisar is not None:
                try:
                    self._avisar(aviso)
                except Exception:  # noqa: BLE001 - aviso que falhou não para o livro
                    log.exception("receitas: falha ao avisar")

    # ---------------------------------------------------------------- oferecer em vez de pensar do zero
    def ajustar(self, decisao: Decisao) -> Decisao:
        if not (isinstance(decisao, NovoPedido) and decisao.task_type is TaskType.MAESTRO_PLANEJAR):
            return decisao
        pedido = str(decisao.payload.get("pedido", ""))
        if self._pular is not None and self._pular == pedido:
            self._pular = None
            return decisao
        achou = self.livro.parecida(pedido)
        if achou is None:
            return decisao
        r, s = achou
        self._oferta = (pedido, r.id)
        return Responder(f"📒 Já fiz algo parecido e deu certo: receita {r.id} — \"{r.titulo}\" "
                         f"({round(s * 100)}% das palavras em comum, usada {r.usos} vez(es)).\n"
                         f"• /receita usar {r.id} — reaproveito o mesmo passo a passo (ainda peço o seu ✅ do plano)\n"
                         "• /receita nova — penso do zero\n"
                         f"• /receita {r.id} — ver os passos antes")

    # ---------------------------------------------------------------- comandos
    def _comando(self, resto: str) -> Decisao:
        partes = resto.strip().split()
        if not partes:
            return Responder(self.lista())
        acao = partes[0].lower()
        if acao == "nova":
            if self._oferta is None:
                return Responder("Não há oferta de receita em aberto. Para um plano novo: /maestro <pedido>")
            pedido, _ = self._oferta
            self._oferta, self._pular = None, pedido
            return NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": pedido})
        if acao.isdigit():
            r = self.livro.receita(int(acao))
            return Responder(r.texto() if r else f"Não existe a receita {acao}. Mande /receitas.")
        if acao not in {"aprovar", "usar", "arquivar"} or len(partes) < 2 or not partes[1].isdigit():
            return Responder("Use: /receitas, /receita N, /receita aprovar N, /receita usar N, /receita arquivar N")
        r = self.livro.receita(int(partes[1]))
        if r is None:
            return Responder(f"Não existe a receita {partes[1]}. Mande /receitas.")
        if acao == "aprovar":
            if r.situacao not in ("rascunho", "revisao"):
                return Responder(f"A receita {r.id} está {NOME_SITUACAO[r.situacao]}: só rascunho ou revisão se aprova.")
            return NovoPedido(TaskType.RECEITA_APROVAR, {"id": r.id, "hash": r.hash, "texto": r.texto()[:3000]})
        if acao == "arquivar":
            return NovoPedido(TaskType.RECEITA_MUDAR, {"id": r.id, "acao": "arquivar"})
        if r.situacao != "aprovada":  # usar
            return Responder(f"A receita {r.id} está {NOME_SITUACAO[r.situacao]}: só uso receita aprovada. "
                             f"Para aprovar: /receita aprovar {r.id}")
        pedido = self._oferta[0] if self._oferta and self._oferta[1] == r.id else r.gatilho
        self._oferta = None
        return NovoPedido(TaskType.MAESTRO_EXECUTAR, {"pedido": pedido[:8000], "plano": r.plano})

    def lista(self) -> str:
        rs = [r for r in self.livro.receitas() if r.situacao not in ("arquivada", "substituida")]
        if not rs:
            return ("Ainda não há receitas. Quando um plano do /maestro der certo, eu guardo o passo a passo como "
                    "rascunho e aviso.")
        linhas = ["Receitas (só as aprovadas são oferecidas):"]
        for r in rs:
            linhas.append(f"• {r.id} {NOME_SITUACAO[r.situacao]} — {r.titulo} (usos: {r.usos})")
        return "\n".join(linhas)


__all__ = ["ModuloReceitas"]
