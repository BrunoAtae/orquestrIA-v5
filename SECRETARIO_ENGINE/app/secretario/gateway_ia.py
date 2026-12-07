"""F5: a "tomada" do Gateway de IA (F2). O Secretário NUNCA chama a Anthropic nem o claude_cli direto.

Quem cumpre esta interface na nuvem é o `Gateway` da F2 (`app/gateway/gateway.py`, função `pedir`, 04/12/2026).
Sem Gateway, o Nível 2 fica desligado: a frase que as regras não entendem recebe "não entendi, diga de outro jeito".
"""
from __future__ import annotations

from typing import Optional, Protocol, runtime_checkable


class GatewayErro(Exception):
    """Recusa ou falha do Gateway (trava anti-abuso, provedor fora, tempo esgotado). Frase curta, sem segredo."""


@runtime_checkable
class GatewayIA(Protocol):
    def pedir(self, *, papel: str, dono: str, espaco: str, sistema: str, texto: str,
              imagem: Optional[tuple[bytes, str]] = None, op_id: str = "") -> str:
        """Manda ao modelo do `papel` (o Secretário usa o Haiku) e devolve o texto da resposta.
        `imagem` = (bytes, tipo_mime). O custo é anotado pelo Gateway no dono e espaço certos."""
        ...


__all__ = ["GatewayIA", "GatewayErro"]
