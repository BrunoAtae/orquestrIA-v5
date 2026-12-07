"""F1: aprovações no Supabase, com os mesmos 4 métodos e o mesmo comportamento de `permissions.Aprovacoes`.

No PC, "o primeiro arquivo criado vence" (clique repetido não decide duas vezes). Aqui é o mesmo efeito com
`insert … on conflict do nothing` e depois a leitura da linha que ficou. Cada decisão nova também vai para a
auditoria (`registro_auditoria`, só inserção).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from app.core.contracts import Status, TaskRequest
from app.core.permissions import Decisao, PermissaoErro, Situacao, hash_conteudo, rodada
from app.core.state_manager import EstadoErro
from app.nuvem.postgrest import ClientePostgrest, NuvemErro


class AprovacoesSupabase:
    def __init__(self, cliente: ClientePostgrest, validade_horas: float = 168):
        self.cliente = cliente
        self.validade = timedelta(hours=validade_horas)

    # ------------------------------------------------------------ banco
    def _ler(self, request_id: str, n: int, tipo: str) -> Optional[dict]:
        try:
            achadas = self.cliente.selecionar("aprovacoes", {"request_id": request_id, "rodada": n, "tipo": tipo},
                                              limite=1)
        except NuvemErro as e:
            raise EstadoErro(f"Banco indisponível: {e}") from None
        return achadas[0]["dados"] if achadas else None

    def _criar(self, req: TaskRequest, n: int, tipo: str, dados: dict) -> bool:
        """True = esta chamada gravou; False = já existia (o primeiro vence)."""
        linha = {"request_id": req.request_id, "rodada": n, "tipo": tipo, "dados": dados,
                 "dono": req.context.dono, "espaco": req.context.espaco}
        try:
            return bool(self.cliente.inserir("aprovacoes", linha, conflito_ignorar=True))
        except NuvemErro as e:
            raise EstadoErro(f"Banco indisponível: {e}") from None

    # ------------------------------------------------------------ os 4 métodos de Aprovacoes
    def solicitar(self, req: TaskRequest, motivo: str, agora: datetime, tipo: str = "p2") -> dict:
        if not req.context.dono or not req.context.espaco:
            raise PermissaoErro(f"{req.request_id} não tem dono ou espaço: aprovação recusada.")
        n = rodada(req) + 1
        dados = {"request_id": req.request_id, "rodada": n, "tipo": tipo, "motivo": motivo,
                 "task_type": req.task_type.value, "payload": req.payload, "hash": hash_conteudo(req),
                 "pedido_em": agora.isoformat(timespec="seconds"),
                 "expira_em": (agora + self.validade).isoformat(timespec="seconds")}
        if not self._criar(req, n, "pedido", dados):
            dados = self._ler(req.request_id, n, "pedido") or dados
        return dados

    def pedido_atual(self, request_id: str, n: int) -> Optional[dict]:
        return self._ler(request_id, n, "pedido")

    def decidir(self, req: TaskRequest, aprovado: bool, por: str, agora: datetime,
                hash_visto: Optional[str] = None) -> Decisao:
        if req.status is not Status.AWAITING_APPROVAL:
            raise PermissaoErro(f"{req.request_id} não está aguardando aprovação (está '{req.status}').")
        n = rodada(req)
        pedido = self.pedido_atual(req.request_id, n)
        if pedido is None:
            raise PermissaoErro(f"{req.request_id} não tem pedido de aprovação gravado.")
        if hash_visto is not None and hash_visto != pedido["hash"]:
            raise PermissaoErro("O conteúdo mudou desde que a aprovação foi pedida. Nada foi aprovado.")
        existente = self._ler(req.request_id, n, "decisao")
        if existente is None and agora > datetime.fromisoformat(pedido["expira_em"]):
            raise PermissaoErro("Esse pedido de aprovação venceu. Nada foi aprovado; peça de novo se ainda quiser.")
        nova = {"aprovado": aprovado, "por": por, "em": agora.isoformat(timespec="seconds")}
        criou = existente is None and self._criar(req, n, "decisao", nova)
        d = nova if criou else (existente or self._ler(req.request_id, n, "decisao"))
        if criou:
            self._auditar(req, aprovado, por, n)
        return Decisao(aprovado=bool(d["aprovado"]), por=str(d["por"]),
                       em=datetime.fromisoformat(d["em"]), ja_existia=not criou)

    def _auditar(self, req: TaskRequest, aprovado: bool, por: str, n: int) -> None:
        linha = {"op_id": req.request_id, "dono": req.context.dono, "espaco": req.context.espaco,
                 "ator": por[:80] or "?", "acao": "aprovou" if aprovado else "negou", "alvo": req.request_id,
                 "detalhes": {"rodada": n, "task_type": req.task_type.value}}
        try:
            self.cliente.inserir("registro_auditoria", linha)
        except NuvemErro as e:  # a decisão já valeu; a falha da auditoria vira erro visível, não silêncio
            raise EstadoErro(f"Decisão gravada, mas a auditoria falhou: {e}") from None

    def situacao(self, req: TaskRequest, agora: datetime) -> tuple[Situacao, Optional[dict]]:
        n = rodada(req)
        pedido = self.pedido_atual(req.request_id, n)
        if pedido is None:
            raise PermissaoErro(f"{req.request_id} não tem pedido de aprovação gravado.")
        if pedido["hash"] != hash_conteudo(req):
            return Situacao.ALTERADO, pedido
        expira = datetime.fromisoformat(pedido["expira_em"])
        d = self._ler(req.request_id, n, "decisao")
        if d is None:
            return (Situacao.EXPIRADO if agora > expira else Situacao.PENDENTE), pedido
        if datetime.fromisoformat(d["em"]) > expira:
            return Situacao.EXPIRADO, pedido
        return (Situacao.APROVADO if d["aprovado"] else Situacao.NEGADO), pedido
