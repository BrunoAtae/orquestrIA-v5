"""Saúde do servidor para o DONO (admin): o que está ligado no Railway e um teste de verdade do Haiku.

- `GET /v1/admin/saude`: lê só o que já foi montado (Gateway, tomadas, Maestro, memória, aviso no celular).
  Nunca mostra chave, token nem número da trava.
- `POST /v1/admin/testar_ia`: UMA chamada curta ao papel "secretario" (o Haiku), pelo Gateway de sempre: o custo é
  anotado como qualquer outra chamada e a trava anti-abuso vale. Limite próprio: 5 por minuto.

Quem não é o admin recebe 403, igual às outras rotas de administração.
"""
from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request

TEXTO_TESTE = "Teste de saúde do OrquestrIA. Responda só com a palavra: ok"
SISTEMA_TESTE = "Você é um teste de conexão. Responda só com a palavra ok, em minúsculas, sem mais nada."


def _tomadas(gateway: Any) -> dict[str, bool]:
    nomes = {getattr(t, "nome", "?"): bool(t.disponivel()) for t in getattr(gateway, "tomadas", [])}
    return {"assinatura": nomes.get("claude_code", False), "api_paga": nomes.get("api_anthropic", False)}


def resumo_saude(app_state: Any, motor_modulos: list[str]) -> dict[str, Any]:
    gateway = getattr(app_state, "gateway", None)
    tomadas = _tomadas(gateway) if gateway is not None else {"assinatura": False, "api_paga": False}
    avisador = getattr(app_state, "avisador", None)
    saude = {
        "ia_ligada": gateway is not None and (tomadas["assinatura"] or tomadas["api_paga"]),
        "gateway": gateway is not None,
        **tomadas,
        "modelos": dict(getattr(gateway, "modelos_por_papel", {}) or {}),
        "maestro": "maestro" in motor_modulos,
        "memoria": getattr(app_state, "memoria", None) is not None,
        "aviso_no_celular": avisador is not None,
    }
    saude["frase"] = _frase(saude)
    return saude


def _frase(s: dict[str, Any]) -> str:
    if not s["gateway"]:
        return ("A IA está desligada no servidor: falta a variável ORQUESTRIA_GATEWAY_TOML no Railway. "
                "O Secretário responde só com as regras.")
    if not s["ia_ligada"]:
        return ("O Gateway subiu, mas sem tomada: falta CLAUDE_CODE_OAUTH_TOKEN (assinatura) ou a API paga "
                "(api_ligada = true e ANTHROPIC_API_KEY).")
    via = "pela sua assinatura" if s["assinatura"] else "pela API paga"
    return f"A IA está ligada {via}. Use \"Testar o Haiku\" para conferir com uma chamada de verdade."


def rotas_saude(ctx) -> APIRouter:
    from app.api.nuvem import ApiErro, dono_logado
    r = APIRouter(prefix="/v1/admin")
    ultimas: list[float] = []

    def _so_admin(dono: str) -> None:
        if not ctx.admin(dono):
            raise ApiErro(403, "sem_permissao", "Só o administrador pode ver isso.")

    def _modulos(request: Request) -> list[str]:
        motor = getattr(request.app.state, "motor", None)
        return [m.nome for m in getattr(motor, "modulos", [])]

    @r.get("/saude")
    def saude(request: Request, dono: str = Depends(dono_logado)):
        _so_admin(dono)
        return resumo_saude(request.app.state, _modulos(request))

    @r.post("/testar_ia")
    def testar_ia(request: Request, dono: str = Depends(dono_logado)):
        _so_admin(dono)
        agora = ctx.monotonic()
        ultimas[:] = [x for x in ultimas if agora - x < 60]
        if len(ultimas) >= 5:
            raise ApiErro(429, "devagar", "Muitos testes em pouco tempo. Espere um minuto.")
        ultimas.append(agora)
        gateway = getattr(request.app.state, "gateway", None)
        if gateway is None:
            return {"ok": False, "frase": _frase(resumo_saude(request.app.state, _modulos(request)))}
        inicio = time.monotonic()
        try:
            texto = gateway.pedir(papel="secretario", dono=dono, espaco=ctx.espaco_pessoal(dono),
                                  sistema=SISTEMA_TESTE, texto=TEXTO_TESTE, op_id=f"saude-{uuid.uuid4().hex[:8]}")
        except Exception as e:  # noqa: BLE001 - a frase do Gateway já é para a pessoa; o resto vira frase simples
            return {"ok": False, "frase": getattr(e, "frase", None) or "A IA não respondeu.",
                    "segundos": round(time.monotonic() - inicio, 1)}
        return {"ok": True, "modelo": gateway.modelos_por_papel.get("secretario"),
                "resposta": str(texto).strip()[:200], "segundos": round(time.monotonic() - inicio, 1)}

    return r


__all__ = ["rotas_saude", "resumo_saude"]
