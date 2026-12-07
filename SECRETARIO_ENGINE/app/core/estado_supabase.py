"""F1: o estado dos pedidos no Supabase, com a MESMA interface do `Estado` de arquivos (state_manager.py).

Regras:
- Todo pedido nasce com `dono` e `espaco`; sem os dois, é recusado.
- O número vem da função `novo_request_id` (contador atômico): dois pedidos no mesmo instante nunca repetem.
- `salvar` grava só se a `versao` no banco ainda é a que foi lida (= tamanho do histórico). Outro trabalhador
  gravou antes → `EstadoErro("Gravação desatualizada…")`. Nunca sobrescreve.
- `carregar(rid, dono=X)` de um pedido de outro dono responde igual a "não existe".
- Arquivar = marca `arquivado` (some de `listar`, `carregar` continua achando).
- Qualquer erro do banco vira `EstadoErro("Banco indisponível: …")`: o laço do motor tenta de novo na próxima volta.
- Dono da execução (F1, 4b): pedido em execução grava `executando_por` (este processo) e `vivo_em`. `bater()`
  renova o `vivo_em`; na partida, só é tratado como órfão o que está parado há mais de 2 minutos
  (`em_voo_orfaos`), para uma cópia nova do servidor não derrubar o trabalho da outra.
"""
from __future__ import annotations

import logging
import os
import socket
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Optional

from pydantic import ValidationError

from app.core.contracts import NAO_TERMINAIS, TERMINAIS, Context, Status, TaskRequest, TaskType
from app.core.idempotencia_supabase import DiarioSupabase, IdempotenciaSupabase
from app.core.state_manager import EstadoErro
from app.nuvem.postgrest import ClientePostgrest, NuvemErro

log = logging.getLogger("secretario.estado_supabase")

EM_VOO = (Status.RUNNING, Status.VERIFYING)
ORFAO_APOS = timedelta(minutes=2)


def _agora_utc() -> datetime:
    return datetime.now(timezone.utc)


class _Banco:
    """Transforma NuvemErro em EstadoErro (frase curta, sem segredo)."""

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, _tb):
        if isinstance(valor, NuvemErro):
            raise EstadoErro(f"Banco indisponível: {valor}") from None
        return False


class EstadoSupabase:
    def __init__(self, cliente: ClientePostgrest, agora: Callable[[], datetime] = _agora_utc,
                 processo: Optional[str] = None):
        self.cliente = cliente
        self.agora = agora
        self.processo = processo or f"{socket.gethostname()[:40]}-{os.getpid()}-{uuid.uuid4().hex[:6]}"

    # ------------------------------------------------------------ conversões
    @staticmethod
    def _dados(req: TaskRequest) -> dict[str, Any]:
        return req.model_dump(mode="json", by_alias=True)

    def _linha(self, req: TaskRequest) -> dict[str, Any]:
        em_voo = req.status in EM_VOO
        return {"request_id": req.request_id, "dono": req.context.dono, "espaco": req.context.espaco,
                "status": req.status.value, "priority": req.priority, "task_type": req.task_type.value,
                "created_at": req.created_at.isoformat(), "updated_at": req.updated_at.isoformat(),
                "versao": len(req.history), "dados": self._dados(req),
                "executando_por": self.processo if em_voo else None,
                "vivo_em": self.agora().isoformat() if em_voo else None}

    @staticmethod
    def _ler(linha: dict) -> TaskRequest:
        return TaskRequest.model_validate(linha["dados"])

    # ------------------------------------------------------------ criar
    def criar(self, task_type: TaskType | str, payload: dict[str, Any], origem: str, quando: datetime,
              destino: str = "secretario", priority: str = "normal", parent_id: Optional[str] = None,
              vault_refs: Iterable[str] = (), project_id: Optional[str] = None,
              chave_idempotencia: Optional[str] = None, *, dono: Optional[str] = None,
              espaco: Optional[str] = None) -> TaskRequest:
        if not dono or not espaco:
            raise EstadoErro("Pedido sem dono ou espaço.")
        with _Banco():
            idem = IdempotenciaSupabase(self.cliente, dono, self.agora) if chave_idempotencia else None
            if idem is not None:
                existente = idem.reservar(chave_idempotencia)
                if existente == "":
                    raise EstadoErro("Pedido igual sendo criado agora; tente de novo em instantes.")
                if existente:
                    return self.carregar(existente)
            for _ in range(3):
                rid = self.cliente.rpc("novo_request_id", {"dia": quando.date().isoformat()})
                req = TaskRequest.model_validate({
                    "request_id": rid, "parent_id": parent_id, "from": origem, "to": destino,
                    "task_type": task_type, "priority": priority, "created_at": quando, "payload": payload,
                    "context": Context(vault_refs=list(vault_refs), project_id=project_id, dono=dono,
                                       espaco=espaco),
                })
                if self.cliente.inserir("pedidos", self._linha(req), conflito_ignorar=True):
                    break
            else:
                raise EstadoErro("Não consegui um número novo para o pedido; tente de novo.")
            if idem is not None:
                idem.confirmar(chave_idempotencia, req.request_id)
        log.info("pedido criado %s (%s)", req.request_id, req.task_type)
        return req

    # ------------------------------------------------------------ ler e gravar
    def carregar(self, request_id: str, dono: Optional[str] = None) -> TaskRequest:
        filtros: dict[str, Any] = {"request_id": request_id}
        if dono is not None:
            filtros["dono"] = dono
        with _Banco():
            achadas = self.cliente.selecionar("pedidos", filtros, limite=1)
        if not achadas:
            raise EstadoErro(f"Pedido {request_id} não existe.")
        try:
            return self._ler(achadas[0])
        except (ValidationError, ValueError, KeyError) as e:
            raise EstadoErro(f"Pedido {request_id} está ilegível: {str(e)[:300]}") from e

    def salvar(self, novo: TaskRequest) -> TaskRequest:
        atual = self.carregar(novo.request_id)
        n = len(atual.history)
        if len(novo.history) <= n or list(novo.history[:n]) != list(atual.history):
            raise EstadoErro(f"Gravação desatualizada de {novo.request_id}: o banco já mudou "
                             f"(banco em '{atual.status}', tentativa a partir de outro ponto).")
        linha = self._linha(novo)
        linha.pop("request_id")
        linha.pop("dono")      # dono e espaço nunca mudam depois de criado
        linha.pop("espaco")
        with _Banco():
            mudou = self.cliente.atualizar("pedidos", {"request_id": novo.request_id, "versao": n}, linha)
        if not mudou:
            raise EstadoErro(f"Gravação desatualizada de {novo.request_id}: outro trabalhador gravou antes.")
        log.info("%s: %s -> %s %s", novo.request_id, atual.status, novo.status,
                 f"({novo.history[-1].motivo})" if novo.history[-1].motivo else "")
        return novo

    def _linhas(self, status: Optional[Iterable[Status]], dono: Optional[str] = None,
                arquivados: bool = False) -> list[dict]:
        filtros: dict[str, Any] = {} if arquivados else {"arquivado": False}
        if status is not None:
            filtros["status"] = ("in", sorted(Status(s).value for s in status))
        if dono is not None:
            filtros["dono"] = dono
        with _Banco():
            return self.cliente.selecionar("pedidos", filtros, ordem="created_at.asc,request_id.asc")

    def listar(self, status: Optional[Iterable[Status]] = None, dono: Optional[str] = None) -> list[TaskRequest]:
        saida = []
        for linha in self._linhas(status, dono):
            try:
                saida.append(self._ler(linha))
            except (ValidationError, ValueError, KeyError) as e:
                log.error("pedido ilegível ignorado: %s (%s)", linha.get("request_id"), str(e)[:200])
        return saida

    def contagem(self) -> dict[str, int]:
        cont: dict[str, int] = {}
        for req in self.listar():
            cont[req.status.value] = cont.get(req.status.value, 0) + 1
        return cont

    def arquivar(self, antes_de: datetime) -> list[str]:
        """Terminados (concluídos ou falhos) cuja última mudança foi antes de `antes_de` saem da lista ativa."""
        with _Banco():
            mudados = self.cliente.atualizar(
                "pedidos", {"status": ("in", sorted(s.value for s in TERMINAIS)), "arquivado": False,
                            "updated_at": ("lt", antes_de.isoformat())}, {"arquivado": True})
        movidos = sorted(m["request_id"] for m in mudados)
        if movidos:
            log.info("arquivados %d pedido(s): %s", len(movidos), ", ".join(movidos))
        return movidos

    def anomalias(self) -> list[str]:
        achados = []
        for linha in self._linhas(None):
            try:
                self._ler(linha)
            except (ValidationError, ValueError, KeyError) as e:
                achados.append(f"pedido ilegível: {linha.get('request_id')} ({str(e)[:120]})")
        return achados

    def proximo_da_fila(self) -> Optional[TaskRequest]:
        with _Banco():
            dados = self.cliente.rpc("pegar_proximo_pedido", {})
        return TaskRequest.model_validate(dados) if dados else None

    def diario(self, request_id: str, relogio: Callable[[], datetime]) -> DiarioSupabase:
        return DiarioSupabase(self.cliente, request_id, relogio)

    # ------------------------------------------------------------ dono da execução (4b)
    def bater(self) -> int:
        """Renova o `vivo_em` dos pedidos que ESTE processo está rodando. Chamar a cada ~30 s."""
        with _Banco():
            return len(self.cliente.atualizar("pedidos", {"executando_por": self.processo,
                                                          "status": ("in", [s.value for s in EM_VOO])},
                                              {"vivo_em": self.agora().isoformat()}))

    def em_voo_orfaos(self) -> list[TaskRequest]:
        """Em execução, mas sem sinal de vida há mais de 2 min (ou de um processo que já não existe)."""
        limite = self.agora() - ORFAO_APOS
        saida = []
        for linha in self._linhas(EM_VOO):
            vivo = linha.get("vivo_em")
            if vivo and linha.get("executando_por") != self.processo:
                quando = datetime.fromisoformat(str(vivo).replace("Z", "+00:00"))
                if quando.tzinfo is None:
                    quando = quando.replace(tzinfo=timezone.utc)
                if quando > limite:
                    continue  # outro servidor está vivo e rodando este pedido: não mexe
            try:
                saida.append(self._ler(linha))
            except (ValidationError, ValueError, KeyError):
                continue
        return saida
