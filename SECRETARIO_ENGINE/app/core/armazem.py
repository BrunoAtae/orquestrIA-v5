"""F1: o armazém de pedidos (arquivos no PC, Supabase na nuvem) e a fábrica que escolhe um deles.

`ArmazemPedidos` é a interface que o motor usa. O `Estado` de arquivos (state_manager.py) já cumpre; o
`EstadoSupabase` (estado_supabase.py) cumpre a mesma. Quem escolhe é a configuração `estado_backend`.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Iterable, Mapping, Optional, Protocol, runtime_checkable

from app.core.contracts import Status, TaskRequest, TaskType


@runtime_checkable
class ArmazemPedidos(Protocol):
    def criar(self, task_type: TaskType | str, payload: dict[str, Any], origem: str, quando: datetime,
              destino: str = "secretario", priority: str = "normal", parent_id: Optional[str] = None,
              vault_refs: Iterable[str] = (), project_id: Optional[str] = None,
              chave_idempotencia: Optional[str] = None, *, dono: Optional[str] = None,
              espaco: Optional[str] = None) -> TaskRequest: ...

    def carregar(self, request_id: str, dono: Optional[str] = None) -> TaskRequest: ...

    def salvar(self, novo: TaskRequest) -> TaskRequest: ...

    def listar(self, status: Optional[Iterable[Status]] = None, dono: Optional[str] = None) -> list[TaskRequest]: ...

    def contagem(self) -> dict[str, int]: ...

    def arquivar(self, antes_de: datetime) -> list[str]: ...

    def anomalias(self) -> list[str]: ...

    def proximo_da_fila(self) -> Optional[TaskRequest]: ...

    def diario(self, request_id: str, relogio: Callable[[], datetime]) -> Any: ...


@dataclass(frozen=True)
class Armazem:
    estado: ArmazemPedidos
    aprovacoes: Any       # Aprovacoes (arquivos) ou AprovacoesSupabase: os mesmos 4 métodos
    registros: Any        # Registros (app/core/registros.py)
    cliente: Any = None   # ClientePostgrest no modo supabase (as outras frentes usam); None em arquivos


def montar_armazem(cfg, env: Mapping[str, str] = os.environ, transporte=None,
                   agora: Optional[Callable[[], datetime]] = None) -> Armazem:
    """Escolhe o armazém pela configuração `estado_backend`. Padrão: arquivos (nada muda no PC)."""
    from app.config import ConfigErro
    from app.core.registros import RegistrosMemoria
    if cfg.estado_backend == "arquivos":
        from app.core.permissions import Aprovacoes
        from app.core.state_manager import Estado
        estado = Estado(cfg.pasta_estado)
        return Armazem(estado, Aprovacoes(estado.pasta_aprovacoes, cfg.aprovacao_validade_horas),
                       RegistrosMemoria())
    if cfg.estado_backend != "supabase":
        raise ConfigErro(f"estado_backend desconhecido: {cfg.estado_backend!r}")
    url, chave = (env.get("SUPABASE_URL") or "").strip(), (env.get("SUPABASE_CHAVE_SERVICO") or "").strip()
    if not url or not chave:
        raise ConfigErro("falta SUPABASE_URL/SUPABASE_CHAVE_SERVICO no ambiente")
    from app.core.aprovacoes_supabase import AprovacoesSupabase
    from app.core.estado_supabase import EstadoSupabase
    from app.core.registros import RegistrosSupabase
    from app.nuvem.postgrest import ClientePostgrest, NuvemErro
    try:
        cliente = ClientePostgrest(url, chave, transporte)
    except NuvemErro as e:
        raise ConfigErro(str(e)) from None
    estado = EstadoSupabase(cliente, agora=agora) if agora is not None else EstadoSupabase(cliente)
    return Armazem(estado, AprovacoesSupabase(cliente, cfg.aprovacao_validade_horas),
                   RegistrosSupabase(cliente), cliente)
