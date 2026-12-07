"""MODO DEMO: o passe (JWT HS256) com que o servidor fala com o PostgREST local como `service_role`.

No Supabase de verdade essa é a SUPABASE_CHAVE_SERVICO, que o painel entrega pronta. Aqui o servidor a assina na
partida com o mesmo segredo dado ao PostgREST (variável ORQUESTRIA_DEMO_JWT do compose.yaml). Só biblioteca padrão.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Optional

MINIMO_SEGREDO = 32   # o PostgREST recusa segredo HS256 com menos de 32 caracteres


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


def assinar(declaracoes: dict, segredo: str) -> str:
    if len(segredo or "") < MINIMO_SEGREDO:
        raise ValueError(f"o segredo do passe do demo precisa de pelo menos {MINIMO_SEGREDO} caracteres")
    cabeca = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    corpo = _b64(json.dumps(declaracoes, separators=(",", ":"), sort_keys=True).encode())
    assinatura = hmac.new(segredo.encode("utf-8"), f"{cabeca}.{corpo}".encode("ascii"), hashlib.sha256).digest()
    return f"{cabeca}.{corpo}.{_b64(assinatura)}"


def passe_servico(segredo: str, agora: Optional[float] = None, validade_s: int = 30 * 24 * 3600) -> str:
    """O passe do servidor: papel service_role (ignora o RLS, como a chave de serviço do Supabase)."""
    emitido = int(time.time() if agora is None else agora)
    return assinar({"role": "service_role", "iss": "orquestria-demo", "iat": emitido, "exp": emitido + validade_s},
                   segredo)


__all__ = ["assinar", "passe_servico", "MINIMO_SEGREDO"]
