"""Estado das solicitações em JSON, em 07_SISTEMA_DADOS/ (Vault). Só o Python escreve aqui.

Fonte única: um arquivo por pedido em `requests/REQ-AAAAMMDD-NNNN.json`. A fila não é guardada à
parte: é derivada do status (duas cópias do mesmo dado acabam divergindo).

Proteções:
- gravação atômica; criação sem sobrescrever (o `request_id` nunca é dado duas vezes);
- `salvar` recusa gravação desatualizada (o histórico novo precisa continuar o que está no disco);
- `anomalias()` aponta cópias de conflito do Drive ("REQ-... (1).json"), arquivos ilegíveis e
  temporários que sobraram (observação da P-02).
Origem: ideias de estado do memoria.py da v2 (lá era SQLite).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional

from pydantic import ValidationError

from app.core.contracts import TERMINAIS, Context, Status, TaskRequest, TaskType, formatar_request_id
from app.core.idempotency import DiarioDeEfeitos, Idempotencia
from app.utils.arquivos import criar_exclusivo, gravar_atomico, mover

_RE_ARQUIVO = re.compile(r"^(REQ-\d{8}-\d{4,})\.json$")
log = logging.getLogger("secretario.estado")


class EstadoErro(Exception):
    """Problema ao ler ou gravar o estado (mensagem em português)."""


class Estado:
    def __init__(self, pasta_estado: Path | str):
        self.raiz = Path(pasta_estado)
        self.pasta_pedidos = self.raiz / "requests"
        self.pasta_aprovacoes = self.raiz / "approvals"
        self.pasta_efeitos = self.raiz / "effects"
        self.pasta_idempotencia = self.raiz / "idempotency"
        self.pasta_arquivo = self.raiz / "arquivo"  # terminados há mais de 7 dias: arquivo/AAAA-MM/
        for p in (self.pasta_pedidos, self.pasta_aprovacoes, self.pasta_efeitos, self.pasta_idempotencia,
                  self.pasta_arquivo):
            p.mkdir(parents=True, exist_ok=True)
        self.idempotencia = Idempotencia(self.pasta_idempotencia)

    # ------------------------------------------------------------ caminhos
    def caminho(self, request_id: str) -> Path:
        if not re.fullmatch(r"REQ-\d{8}-\d{4,}", request_id):
            raise EstadoErro(f"request_id inválido: {request_id!r}")
        return self.pasta_pedidos / f"{request_id}.json"

    def _proxima_sequencia(self, quando: datetime) -> int:
        prefixo = f"REQ-{quando:%Y%m%d}-"
        maior = 0
        arquivados = self.pasta_arquivo.glob(f"{quando:%Y-%m}/requests/{prefixo}*.json")
        for p in [*self.pasta_pedidos.glob(f"{prefixo}*.json"), *arquivados]:
            m = _RE_ARQUIVO.match(p.name)
            if m:
                maior = max(maior, int(m.group(1).rsplit("-", 1)[1]))
        return maior + 1

    # ------------------------------------------------------------ criar
    def criar(self, task_type: TaskType | str, payload: dict[str, Any], origem: str, quando: datetime,
              destino: str = "secretario", priority: str = "normal", parent_id: Optional[str] = None,
              vault_refs: Iterable[str] = (), project_id: Optional[str] = None,
              chave_idempotencia: Optional[str] = None, *, dono: Optional[str] = None,
              espaco: Optional[str] = None) -> TaskRequest:
        """Cria um pedido RECEIVED, sem permissões (quem dá é o controlador, ao classificar).
        Com `chave_idempotencia` (ex.: id da mensagem do Telegram), a mesma chave devolve o mesmo pedido."""
        if chave_idempotencia:
            existente = self.idempotencia.reservar(chave_idempotencia)
            if existente == "":
                raise EstadoErro("Pedido igual sendo criado agora; tente de novo em instantes.")
            if existente:
                return self.carregar(existente)
        seq = self._proxima_sequencia(quando)
        while True:
            req = TaskRequest.model_validate({
                "request_id": formatar_request_id(quando, seq), "parent_id": parent_id,
                "from": origem, "to": destino, "task_type": task_type, "priority": priority,
                "created_at": quando, "payload": payload,
                "context": Context(vault_refs=list(vault_refs), project_id=project_id, dono=dono, espaco=espaco),
            })
            if criar_exclusivo(self.caminho(req.request_id), req.to_json()):
                break
            seq += 1  # outro processo pegou este número no mesmo instante
        if chave_idempotencia:
            self.idempotencia.confirmar(chave_idempotencia, req.request_id)
        log.info("pedido criado %s (%s)", req.request_id, req.task_type)
        return req

    # ------------------------------------------------------------ ler e gravar
    def _pasta_mes(self, request_id: str) -> Path:
        return self.pasta_arquivo / f"{request_id[4:8]}-{request_id[8:10]}"

    def carregar(self, request_id: str, dono: Optional[str] = None) -> TaskRequest:
        """Procura na pasta ativa; se não achar, no arquivo (pedidos antigos continuam consultáveis).
        Com `dono`, pedido de outro dono responde igual a "não existe" (F1)."""
        req = self._carregar(request_id)
        if dono is not None and req.context.dono != dono:
            raise EstadoErro(f"Pedido {request_id} não existe.")
        return req

    def _carregar(self, request_id: str) -> TaskRequest:
        p = self.caminho(request_id)
        if not p.exists():
            arquivado = self._pasta_mes(request_id) / "requests" / p.name
            if arquivado.exists():
                p = arquivado
        try:
            return TaskRequest.from_json(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise EstadoErro(f"Pedido {request_id} não existe.") from None
        except (ValidationError, ValueError) as e:
            raise EstadoErro(f"Pedido {request_id} está ilegível: {str(e)[:300]}") from e

    def salvar(self, novo: TaskRequest) -> TaskRequest:
        atual = self.carregar(novo.request_id)
        n = len(atual.history)
        if len(novo.history) <= n or list(novo.history[:n]) != list(atual.history):
            raise EstadoErro(f"Gravação desatualizada de {novo.request_id}: o disco já mudou "
                             f"(disco em '{atual.status}', tentativa a partir de outro ponto).")
        gravar_atomico(self.caminho(novo.request_id), novo.to_json())
        log.info("%s: %s -> %s %s", novo.request_id, atual.status, novo.status,
                 f"({novo.history[-1].motivo})" if novo.history[-1].motivo else "")
        return novo

    def listar(self, status: Optional[Iterable[Status]] = None, dono: Optional[str] = None) -> list[TaskRequest]:
        filtro = set(status) if status is not None else None
        saida = []
        for p in sorted(self.pasta_pedidos.glob("REQ-*.json")):
            if not _RE_ARQUIVO.match(p.name):
                continue
            try:
                req = TaskRequest.from_json(p.read_text(encoding="utf-8"))
            except (ValidationError, ValueError, OSError) as e:
                log.error("pedido ilegível ignorado: %s (%s)", p.name, str(e)[:200])
                continue
            if (filtro is None or req.status in filtro) and (dono is None or req.context.dono == dono):
                saida.append(req)
        return saida

    def proximo_da_fila(self) -> Optional[TaskRequest]:
        """O próximo QUEUED: prioridade, depois o mais antigo (a fila é derivada do status)."""
        from app.workers.queue import ordenar
        fila = ordenar(self.listar({Status.QUEUED}))
        return fila[0] if fila else None

    def diario(self, request_id: str, relogio) -> DiarioDeEfeitos:
        return DiarioDeEfeitos(self.pasta_efeitos, request_id, relogio)

    def contagem(self) -> dict[str, int]:
        cont: dict[str, int] = {}
        for req in self.listar():
            cont[req.status.value] = cont.get(req.status.value, 0) + 1
        return cont

    def arquivar(self, antes_de: datetime) -> list[str]:
        """Move para `arquivo/AAAA-MM/` os pedidos TERMINADOS (concluídos ou falhos) cuja última mudança
        foi antes de `antes_de`, junto com o diário de efeitos e as aprovações. Pendente nunca sai.
        Ordem segura: primeiro os anexos, por último o pedido (se cair no meio, o próximo ciclo termina)."""
        movidos = []
        for req in self.listar(TERMINAIS):
            if req.updated_at >= antes_de:
                continue
            rid = req.request_id
            mes = self._pasta_mes(rid)
            anexos = [(self.pasta_efeitos / f"{rid}.json", mes / "effects"),
                      *[(p, mes / "approvals") for p in self.pasta_aprovacoes.glob(f"{rid}.*.json")],
                      *[(self.raiz / "telegram" / sub / f"{rid}.json", mes / "telegram" / sub)
                        for sub in ("origem", "avisos")]]
            for origem, pasta in anexos:
                if origem.exists():
                    mover(origem, pasta / origem.name)
            mover(self.caminho(rid), mes / "requests" / f"{rid}.json")
            movidos.append(rid)
        if movidos:
            log.info("arquivados %d pedido(s): %s", len(movidos), ", ".join(movidos))
        return movidos

    def contagem_arquivo(self) -> int:
        return sum(1 for _ in self.pasta_arquivo.glob("*/requests/REQ-*.json"))

    def anomalias(self) -> list[str]:
        """Arquivos estranhos na pasta de pedidos (cópias de conflito do Drive, ilegíveis, temporários)."""
        achados = []
        for p in sorted(self.pasta_pedidos.iterdir()):
            if p.name.endswith(".tmp"):
                achados.append(f"temporário que sobrou: {p.name}")
            elif not _RE_ARQUIVO.match(p.name):
                achados.append(f"arquivo fora do padrão (cópia de conflito do Drive?): {p.name}")
            else:
                try:
                    TaskRequest.from_json(p.read_text(encoding="utf-8"))
                except (ValidationError, ValueError, OSError) as e:
                    achados.append(f"pedido ilegível: {p.name} ({str(e)[:120]})")
        return achados
