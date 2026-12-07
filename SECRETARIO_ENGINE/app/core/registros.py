"""F1: registros — operação (a Central de Atividades), auditoria (só inserção) e custo de cada chamada de IA.

`Registros` é a interface. `RegistrosSupabase` grava nas tabelas do `010_corpo.sql`; `RegistrosMemoria` serve aos
testes e ao modo arquivos (PC), onde a Central ainda não existe.

Regras:
- `resumo` em linguagem simples, até 300 caracteres. Falha SEMPRE com `situacao="falhou"`.
- `detalhes` passa por `limpar_detalhes`: chave com nome de segredo vira "***" (em qualquer nível), texto acima de
  500 caracteres é cortado e o JSON final não pode passar de 8 KB.
- Nunca guardar senha, token nem conteúdo inteiro de conversa ou documento.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from typing import Any, Collection, Literal, Optional, Protocol, runtime_checkable

from app.nuvem.postgrest import ClientePostgrest

SENSIVEIS = ("token", "senha", "secret", "authorization", "api_key", "apikey", "password", "cookie")
MAX_TEXTO = 500
MAX_DETALHES = 8192
MAX_RESUMO = 300
SITUACOES = ("ok", "falhou", "andamento")
Situacao = Literal["ok", "falhou", "andamento"]


def _sensivel(chave: str) -> bool:
    k = chave.lower()
    return any(s in k for s in SENSIVEIS)


def _limpar(v: Any) -> Any:
    if isinstance(v, dict):
        return {str(k): ("***" if _sensivel(str(k)) else _limpar(x)) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_limpar(x) for x in v]
    if isinstance(v, str) and len(v) > MAX_TEXTO:
        return v[:MAX_TEXTO] + "…"
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    if isinstance(v, str):
        return v
    return _limpar(str(v))


def limpar_detalhes(d: Optional[dict]) -> Optional[dict]:
    if d is None:
        return None
    limpo = _limpar(d)
    if len(json.dumps(limpo, ensure_ascii=False).encode("utf-8")) > MAX_DETALHES:
        raise ValueError("detalhes do registro passam de 8 KB")
    return limpo


def _resumo(texto: str) -> str:
    texto = " ".join(str(texto or "").split()) or "(sem resumo)"
    return texto[:MAX_RESUMO]


def _conferir(situacao: str) -> None:
    if situacao not in SITUACOES:
        raise ValueError(f"situação inválida: {situacao!r} (use ok, falhou ou andamento)")


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


@runtime_checkable
class Registros(Protocol):
    def operacao(self, op_id: str, dono: str, espaco: str, tipo: str, situacao: Situacao, resumo: str,
                 detalhes: Optional[dict] = None) -> None: ...

    def auditoria(self, dono: str, espaco: str, ator: str, acao: str, alvo: str,
                  detalhes: Optional[dict] = None) -> None: ...

    def custo(self, op_id: str, dono: str, espaco: str, provedor: str, modelo: str, tokens_entrada: int,
              tokens_saida: int, custo_micro_usd: int, papel: Optional[str] = None) -> None: ...

    # Somas para o Gateway (F2): dono None = todos; papeis None = todos os papéis.
    def consumo_micro_usd(self, dono: Optional[str], desde: datetime,
                          papeis: Optional[Collection[str]] = None) -> int: ...

    def chamadas(self, dono: str, desde: datetime, papeis: Optional[Collection[str]] = None) -> int: ...

    def atividades(self, dono: str, limite: int = 50, antes_de_id: Optional[int] = None) -> list[dict]: ...


def _linha_operacao(op_id, dono, espaco, tipo, situacao, resumo, detalhes) -> dict:
    _conferir(situacao)
    return {"op_id": str(op_id)[:120], "dono": dono, "espaco": espaco, "tipo": str(tipo)[:60],
            "situacao": situacao, "resumo": _resumo(resumo), "detalhes": limpar_detalhes(detalhes)}


def _linha_auditoria(dono, espaco, ator, acao, alvo, detalhes) -> dict:
    return {"dono": dono, "espaco": espaco, "ator": str(ator)[:80] or "?", "acao": str(acao)[:60],
            "alvo": str(alvo)[:200] or "?", "detalhes": limpar_detalhes(detalhes)}


def _linha_custo(op_id, dono, espaco, provedor, modelo, ent, sai, micro, papel=None) -> dict:
    for n in (ent, sai, micro):
        if int(n) < 0:
            raise ValueError("tokens e custo não podem ser negativos")
    linha = {"op_id": str(op_id), "dono": dono, "espaco": espaco, "provedor": provedor, "modelo": modelo,
             "tokens_entrada": int(ent), "tokens_saida": int(sai), "custo_micro_usd": int(micro)}
    if papel:  # coluna do 017_custo_por_papel.sql
        linha["papel"] = str(papel)[:40]
    return linha


def _utc(d: datetime) -> datetime:
    return d if d.tzinfo is not None else d.replace(tzinfo=timezone.utc)


class RegistrosMemoria:
    def __init__(self):
        self.operacoes: list[dict] = []
        self.auditorias: list[dict] = []
        self.custos: list[dict] = []
        self._id = 0
        self._trava = threading.Lock()

    def _proximo(self) -> int:
        self._id += 1
        return self._id

    def operacao(self, op_id, dono, espaco, tipo, situacao, resumo, detalhes=None) -> None:
        linha = _linha_operacao(op_id, dono, espaco, tipo, situacao, resumo, detalhes)
        with self._trava:
            self.operacoes.append({"id": self._proximo(), **linha, "em": _agora()})

    def auditoria(self, dono, espaco, ator, acao, alvo, detalhes=None) -> None:
        linha = _linha_auditoria(dono, espaco, ator, acao, alvo, detalhes)
        with self._trava:
            self.auditorias.append({"id": self._proximo(), **linha, "em": _agora()})

    def custo(self, op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd,
              papel=None) -> None:
        linha = _linha_custo(op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd,
                             papel)
        with self._trava:
            self.custos.append({"id": self._proximo(), **linha, "em": _agora()})

    def _custos(self, dono, desde, papeis) -> list[dict]:
        with self._trava:
            linhas = list(self.custos)
        desde = _utc(desde)
        return [x for x in linhas if datetime.fromisoformat(x["em"]) >= desde
                and (dono is None or x["dono"] == dono) and (papeis is None or x.get("papel") in papeis)]

    def consumo_micro_usd(self, dono, desde, papeis=None) -> int:
        return sum(int(x["custo_micro_usd"]) for x in self._custos(dono, desde, papeis))

    def chamadas(self, dono, desde, papeis=None) -> int:
        return len(self._custos(dono, desde, papeis))

    def atividades(self, dono: str, limite: int = 50, antes_de_id: Optional[int] = None) -> list[dict]:
        linhas = [x for x in self.operacoes if x["dono"] == dono and (antes_de_id is None or x["id"] < antes_de_id)]
        return [dict(x) for x in sorted(linhas, key=lambda x: x["id"], reverse=True)[: max(1, min(limite, 100))]]

    def atividade(self, dono: str, id_: int) -> Optional[dict]:
        return next((dict(x) for x in self.operacoes if x["dono"] == dono and x["id"] == int(id_)), None)


class RegistrosSupabase:
    def __init__(self, cliente: ClientePostgrest):
        self.cliente = cliente

    def operacao(self, op_id, dono, espaco, tipo, situacao, resumo, detalhes=None) -> None:
        self.cliente.inserir("registro_operacao", _linha_operacao(op_id, dono, espaco, tipo, situacao, resumo,
                                                                  detalhes))

    def auditoria(self, dono, espaco, ator, acao, alvo, detalhes=None) -> None:
        self.cliente.inserir("registro_auditoria", _linha_auditoria(dono, espaco, ator, acao, alvo, detalhes))

    def custo(self, op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd,
              papel=None) -> None:
        self.cliente.inserir("registro_custo", _linha_custo(op_id, dono, espaco, provedor, modelo, tokens_entrada,
                                                            tokens_saida, custo_micro_usd, papel))

    def _somar(self, dono, desde, papeis) -> dict:
        """Função `somar_custo` do 017_custo_por_papel.sql (a soma é feita no banco)."""
        linhas = self.cliente.rpc("somar_custo", {"p_dono": dono, "p_desde": _utc(desde).isoformat(),
                                                  "p_papeis": sorted(papeis) if papeis is not None else None})
        linha = (linhas[0] if isinstance(linhas, list) and linhas else linhas) or {}
        return {"custo": int(linha.get("custo_micro_usd") or 0), "chamadas": int(linha.get("chamadas") or 0)}

    def consumo_micro_usd(self, dono, desde, papeis=None) -> int:
        return self._somar(dono, desde, papeis)["custo"]

    def chamadas(self, dono, desde, papeis=None) -> int:
        return self._somar(dono, desde, papeis)["chamadas"]

    def atividades(self, dono: str, limite: int = 50, antes_de_id: Optional[int] = None) -> list[dict]:
        filtros: dict[str, Any] = {"dono": dono}
        if antes_de_id is not None:
            filtros["id"] = ("lt", int(antes_de_id))
        return self.cliente.selecionar("registro_operacao", filtros, ordem="id.desc", limite=max(1, min(limite, 100)))

    def atividade(self, dono: str, id_: int) -> Optional[dict]:
        achadas = self.cliente.selecionar("registro_operacao", {"dono": dono, "id": int(id_)}, limite=1)
        return achadas[0] if achadas else None
