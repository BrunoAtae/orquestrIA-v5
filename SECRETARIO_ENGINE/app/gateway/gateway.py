"""O Gateway (F2, Tarefa 6): a única porta para a IA.

`Gateway.chamar(pedido)`:
1. `secretario` → trava invisível anti-abuso; `maestro_*` → cota do mês;
2. escolhe a tomada: o admin usa a Claude Code (assinatura); os outros, a API se estiver ligada; senão `sem_ia`.
   A Claude Code NUNCA atende quem não é o admin (regra 10);
3. chama, calcula o custo pela tabela (o modelo precisa ter preço ANTES de chamar) e anota no livro com o papel;
4. com `json_schema`, confere a resposta; torta → `resposta_invalida` (o custo fica anotado: a chamada aconteceu);
5. `secretario` → confere o alerta de gasto ao dono.
Nunca anota nem loga o texto do pedido ou da resposta.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Callable, Mapping, Optional, Sequence

from app.gateway.contrato import PAPEIS, PAPEIS_MAESTRO, GatewayErro, PedidoIA, RespostaIA
from app.gateway.cota import CotaMaestro, EstimativaCota, EstimativaMaestro, SituacaoCota
from app.gateway.livro import LivroDeCusto
from app.gateway.precos import TabelaPrecos
from app.gateway.tomadas import Tomada
from app.gateway.trava import AlertaDono, TravaAbuso

log = logging.getLogger("secretario.gateway")

MAX_TOKENS_PADRAO = {"secretario": 1024, "maestro_planejador": 8192, "maestro_executor": 8192,
                     "maestro_revisor": 4096}


def conferir_json(valor: Any, esquema: dict, caminho: str = "resposta") -> None:
    """Conferência simples de JSON Schema (type, required, properties, items, enum). Sem dependência nova."""
    tipos = {"object": dict, "array": list, "string": str, "boolean": bool}
    t = esquema.get("type")
    if t == "integer":
        ok = isinstance(valor, int) and not isinstance(valor, bool)
    elif t == "number":
        ok = isinstance(valor, (int, float)) and not isinstance(valor, bool)
    elif t in tipos:
        ok = isinstance(valor, tipos[t])
    else:
        ok = True
    if not ok:
        raise ValueError(f"{caminho}: esperava {t}")
    if "enum" in esquema and valor not in esquema["enum"]:
        raise ValueError(f"{caminho}: valor fora da lista")
    if isinstance(valor, dict):
        for k in esquema.get("required", []):
            if k not in valor:
                raise ValueError(f"{caminho}: falta '{k}'")
        for k, sub in (esquema.get("properties") or {}).items():
            if k in valor and isinstance(sub, dict):
                conferir_json(valor[k], sub, f"{caminho}.{k}")
    if isinstance(valor, list) and isinstance(esquema.get("items"), dict):
        for i, item in enumerate(valor):
            conferir_json(item, esquema["items"], f"{caminho}[{i}]")


class Gateway:
    def __init__(self, tomadas: Sequence[Tomada], precos: TabelaPrecos, livro: LivroDeCusto, trava: TravaAbuso,
                 alerta: Optional[AlertaDono], cota: CotaMaestro, admin_id: Optional[str],
                 modelos_por_papel: Mapping[str, str], relogio: Callable[[], datetime],
                 max_tokens_por_papel: Optional[Mapping[str, int]] = None):
        faltando = PAPEIS - set(modelos_por_papel)
        if faltando:
            raise ValueError(f"modelos_por_papel: falta {', '.join(sorted(faltando))}")
        sem_preco = sorted({m for m in modelos_por_papel.values() if not precos.tem(m)})
        if sem_preco:
            raise ValueError(f"modelos sem preço na tabela: {', '.join(sem_preco)}")
        self.tomadas = list(tomadas)
        self.precos = precos
        self.livro = livro
        self.trava = trava
        self.alerta = alerta
        self.cota = cota
        self.admin_id = admin_id.lower() if admin_id else None
        self.modelos_por_papel = dict(modelos_por_papel)
        self.relogio = relogio
        self.max_tokens = {**MAX_TOKENS_PADRAO, **(max_tokens_por_papel or {})}

    # ---- escolha da tomada ------------------------------------------------------------------------------------
    def _tomada_para(self, dono: str) -> Tomada:
        for t in self.tomadas:
            if t.nome == "claude_code":
                if self.admin_id is not None and dono == self.admin_id and t.disponivel():
                    return t
                continue  # regra 10: a assinatura do dono nunca atende outra pessoa
            if t.disponivel():
                return t
        raise GatewayErro("sem_ia")

    # ---- chamada ------------------------------------------------------------------------------------------------
    def chamar(self, pedido: PedidoIA) -> RespostaIA:
        if not isinstance(pedido, PedidoIA):
            raise GatewayErro("entrada_invalida")
        modelo = pedido.modelo or self.modelos_por_papel[pedido.papel]
        if not self.precos.tem(modelo):
            raise GatewayErro("sem_preco")  # antes de chamar: nunca registra custo inventado
        if pedido.papel in PAPEIS_MAESTRO:
            self.cota.conferir_antes_de_chamar(pedido.dono)
        else:
            self.trava.conferir(pedido.dono)
        tomada = self._tomada_para(pedido.dono)
        max_tokens = pedido.max_tokens_saida or self.max_tokens[pedido.papel]
        try:
            bruta = tomada.chamar(pedido, modelo, max_tokens)
        except GatewayErro as e:
            if e.codigo in ("provedor_fora", "resposta_invalida"):
                self._anotar(pedido, tomada.nome, modelo, 0, 0, 0)  # a falha também aparece (sem custo inventado)
            raise
        except Exception:  # noqa: BLE001 - erro inesperado da tomada vira frase, sem detalhe técnico
            log.exception("tomada %s quebrou", tomada.nome)
            self._anotar(pedido, tomada.nome, modelo, 0, 0, 0)
            raise GatewayErro("provedor_fora") from None
        custo = self.precos.custo_micro_usd(modelo, bruta.tokens_entrada, bruta.tokens_saida)
        self._anotar(pedido, tomada.nome, modelo, bruta.tokens_entrada, bruta.tokens_saida, custo)
        if pedido.papel not in PAPEIS_MAESTRO and self.alerta is not None:
            self.alerta.depois_de_chamar()
        if pedido.json_schema is not None:
            try:
                conferir_json(json.loads(bruta.texto), pedido.json_schema)
            except ValueError:
                raise GatewayErro("resposta_invalida") from None
        return RespostaIA(texto=bruta.texto, modelo=modelo, tomada=tomada.nome, tokens_entrada=bruta.tokens_entrada,
                          tokens_saida=bruta.tokens_saida, custo_micro_usd=custo)

    def pedir(self, *, papel: str, dono: str, espaco: str, sistema: str, texto: str,
              imagem: Optional[tuple[bytes, str]] = None, op_id: str = "") -> str:
        """A forma que o Secretário (F5) usa (`app/secretario/gateway_ia.py`): devolve só o texto da resposta.
        Erro → GatewayErro com frase para a pessoa (quem chama não deixa nada pela metade)."""
        dados: dict[str, Any] = {"papel": papel, "dono": dono, "espaco": espaco, "texto": texto,
                                 "sistema": sistema, "op_id": (op_id or f"{papel}-ia")[:120]}
        if imagem is not None:
            dados["imagens"] = [{"dados": imagem[0], "tipo_mime": imagem[1]}]
        try:
            pedido = PedidoIA.model_validate(dados)
        except ValueError:
            raise GatewayErro("entrada_invalida") from None
        return self.chamar(pedido).texto

    def _anotar(self, pedido: PedidoIA, tomada: str, modelo: str, entrada: int, saida: int, custo: int) -> None:
        self.livro.custo(pedido.op_id, pedido.dono, pedido.espaco, tomada, modelo, entrada, saida, custo,
                         papel=pedido.papel)

    # ---- cota do Maestro (para a F6 e a F3 usarem só o Gateway) -----------------------------------------------
    def estimar_maestro(self, dono: str, est: EstimativaMaestro) -> EstimativaCota:
        itens = [i if i.modelo else i.model_copy(update={"modelo": self.modelos_por_papel[i.papel]})
                 for i in est.itens]
        return self.cota.estimar(dono.lower(), EstimativaMaestro(itens=itens))

    def situacao_cota(self, dono: str) -> SituacaoCota:
        return self.cota.situacao(dono.lower())


__all__ = ["Gateway", "conferir_json", "MAX_TOKENS_PADRAO"]
