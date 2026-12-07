"""F1: idempotência e diário de efeitos no Supabase, com a MESMA semântica de `idempotency.py` (arquivos).

- `IdempotenciaSupabase`: a mesma chave de entrada cria um pedido só, por dono. A chave é guardada só como hash
  (`chave_de`), nunca o texto original. Reserva sem pedido há mais de 60 s foi abandonada: é retomada.
- `DiarioSupabase`: cada passo com efeito anotado "iniciado" ANTES e "confirmado" DEPOIS, uma linha por passo.

Erros do banco sobem como `NuvemErro`: quem usa (EstadoSupabase, executor) transforma em `EstadoErro`.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from app.core.idempotency import DiarioDeEfeitos, EfeitoIncerto, chave_de
from app.nuvem.postgrest import ClientePostgrest


def _agora_utc() -> datetime:
    return datetime.now(timezone.utc)


def _quando(texto: str) -> datetime:
    d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


class IdempotenciaSupabase:
    RESERVA_ABANDONADA_S = 60

    def __init__(self, cliente: ClientePostgrest, dono: str, agora: Callable[[], datetime] = _agora_utc):
        self.cliente = cliente
        self.dono = dono
        self.agora = agora

    def _filtro(self, chave: str) -> dict[str, Any]:
        return {"dono": self.dono, "chave_hash": chave_de(chave)}

    def reservar(self, chave: str) -> Optional[str]:
        """None = reservada agora (pode criar). Texto = request_id que já usou a chave.
        "" = outro processo está criando agora."""
        agora = self.agora()
        linha = {**self._filtro(chave), "request_id": "", "reservado_em": agora.isoformat()}
        if self.cliente.inserir("idempotencia", linha, conflito_ignorar=True):
            return None
        achadas = self.cliente.selecionar("idempotencia", self._filtro(chave), limite=1)
        if not achadas:  # sumiu entre o insert e o select: tenta reservar de novo uma vez
            return None if self.cliente.inserir("idempotencia", linha, conflito_ignorar=True) else ""
        atual = achadas[0]
        if atual.get("request_id"):
            return str(atual["request_id"])
        if agora - _quando(atual["reservado_em"]) > timedelta(seconds=self.RESERVA_ABANDONADA_S):
            # retoma só se ninguém mexeu desde que leu (mesmo reservado_em e ainda sem pedido)
            pegou = self.cliente.atualizar("idempotencia", {**self._filtro(chave), "request_id": "",
                                                            "reservado_em": atual["reservado_em"]},
                                           {"reservado_em": agora.isoformat()})
            return None if pegou else ""
        return ""

    def confirmar(self, chave: str, request_id: str) -> None:
        self.cliente.atualizar("idempotencia", self._filtro(chave), {"request_id": request_id})


class DiarioSupabase:
    INICIADO = DiarioDeEfeitos.INICIADO
    CONFIRMADO = DiarioDeEfeitos.CONFIRMADO
    DESCARTADO = DiarioDeEfeitos.DESCARTADO

    def __init__(self, cliente: ClientePostgrest, request_id: str, relogio: Callable[[], datetime]):
        self.cliente = cliente
        self.request_id = request_id
        self._relogio = relogio

    def _linha(self, nome: str) -> Optional[dict]:
        achadas = self.cliente.selecionar("efeitos", {"request_id": self.request_id, "passo": nome}, limite=1)
        return achadas[0] if achadas else None

    def _marcar(self, nome: str, estado: str, resultado: Any = None, atual: Optional[dict] = None) -> None:
        tentativas = int((atual or {}).get("tentativas", 0)) + (1 if estado == self.INICIADO else 0)
        linha = {"request_id": self.request_id, "passo": nome, "estado": estado, "tentativas": tentativas,
                 "resultado": resultado, "em": self._relogio().isoformat(timespec="seconds")}
        self.cliente.inserir("efeitos", linha, mesclar=True)

    def estado(self, nome: str) -> Optional[str]:
        reg = self._linha(nome)
        return reg["estado"] if reg else None

    def passo(self, nome: str, fazer: Callable[[], Any],
              verificar: Optional[Callable[[], Optional[Any]]] = None) -> Any:
        reg = self._linha(nome)
        if reg and reg["estado"] == self.CONFIRMADO:
            return reg.get("resultado")
        if reg and reg["estado"] == self.INICIADO:
            if verificar is None:
                raise EfeitoIncerto(self.request_id, nome)
            achado = verificar()
            if achado is not None:  # a tentativa anterior já tinha valido
                self._marcar(nome, self.CONFIRMADO, achado, reg)
                return achado
        self._marcar(nome, self.INICIADO, None, reg)
        resultado = fazer()
        self._marcar(nome, self.CONFIRMADO, resultado, self._linha(nome))
        return resultado

    def descartar_incertos(self) -> list[str]:
        """Depois que o usuário autoriza refazer: passos 'iniciados' podem rodar de novo."""
        mudados = self.cliente.atualizar("efeitos", {"request_id": self.request_id, "estado": self.INICIADO},
                                         {"estado": self.DESCARTADO})
        return [m["passo"] for m in mudados]
