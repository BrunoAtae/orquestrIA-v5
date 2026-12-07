"""Montagem do Gateway (F2, Tarefa 7) pelo arquivo `gateway.toml` e pelo ambiente. Não mexe no app/config.py.

Quem chama: a F3 (servidor na nuvem) e, no PC, quem ligar o Gateway no motor (F5/F6).
- `ORQUESTRIA_ADMIN_ID` (ambiente, a mesma variável da F3): o único usuário atendido pela assinatura (Claude Code).
  Sem ela, a tomada Claude Code nem é montada: nunca liga "para todo mundo".
- `ANTHROPIC_API_KEY` (ambiente): só quando o dono ligar a API (`api_ligada = true`).
- Os números (cota, trava, alerta) vêm do script `calcular_cota`; zero ou ausente → recusa montar.
"""
from __future__ import annotations

import tempfile
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from app.gateway.contrato import eh_uuid
from app.gateway.cota import CotaMaestro
from app.gateway.gateway import Gateway
from app.gateway.livro import LivroDeCusto
from app.gateway.precos import TabelaPrecos
from app.gateway.tomadas import TomadaApiAnthropic, TomadaClaudeCode, Transporte
from app.gateway.trava import FALTA_NUMERO, AlertaDono, TravaAbuso


def _secao(d: dict, nome: str) -> dict:
    v = d.get(nome)
    if not isinstance(v, dict):
        raise ValueError(f"gateway.toml: falta a seção [{nome}]")
    return v


def _numero(secao: dict, chave: str, nome: str) -> int:
    v = secao.get(chave)
    if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
        raise ValueError(f"gateway.toml: {nome} — {FALTA_NUMERO}")
    return v


def _tabela_texto(d: dict, nome: str) -> dict[str, str]:
    v = d.get(nome)
    if not isinstance(v, dict) or not all(isinstance(k, str) and isinstance(x, str) and x for k, x in v.items()):
        raise ValueError(f"gateway.toml: [{nome}] precisa ser nome = \"texto\"")
    return dict(v)


def montar_gateway(arquivo_config: Path | str, env: Mapping[str, str], livro: LivroDeCusto, cli: Any,
                   avisar_dono: Callable[[str], None], relogio: Callable[[], datetime],
                   pasta_temporaria: Optional[Path | str] = None, transporte_api: Optional[Transporte] = None,
                   permitir_preco_zero: bool = False) -> Gateway:
    arquivo = Path(arquivo_config)
    try:
        d = tomllib.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise ValueError(f"não consegui ler {arquivo.name}: {e}") from None
    caminho_precos = d.get("precos")
    if not isinstance(caminho_precos, str) or not caminho_precos:
        raise ValueError("gateway.toml: falta 'precos' (caminho do JSON de preços)")
    p = Path(caminho_precos)
    precos = TabelaPrecos.de_arquivo(p if p.is_absolute() else arquivo.parent / p, permitir_zero=permitir_preco_zero)
    modelos_por_papel = _tabela_texto(d, "modelos_por_papel")
    api_ligada = d.get("api_ligada", False)
    if not isinstance(api_ligada, bool):
        raise ValueError("gateway.toml: api_ligada precisa ser true ou false")
    modelos_api = _tabela_texto(d, "modelos_api") if api_ligada else dict(d.get("modelos_api") or {})
    trava, alerta, cota = _secao(d, "trava"), _secao(d, "alerta"), _secao(d, "cota")
    cota_mensal = _numero(cota, "mensal_micro_usd", "cota.mensal_micro_usd")
    admin_sem_cota = cota.get("admin_sem_cota", False)
    if not isinstance(admin_sem_cota, bool):
        raise ValueError("gateway.toml: cota.admin_sem_cota precisa ser true ou false")

    admin = (env.get("ORQUESTRIA_ADMIN_ID") or "").strip().lower()
    admin_id = admin if eh_uuid(admin) else None
    tomadas: list = []
    if admin_id and cli is not None:
        pasta = Path(pasta_temporaria) if pasta_temporaria else Path(tempfile.gettempdir()) / "orquestria-gateway"
        tomadas.append(TomadaClaudeCode(cli, pasta))
    tomadas.append(TomadaApiAnthropic(env, ligada=api_ligada, modelos_api=modelos_api, transporte=transporte_api))

    return Gateway(
        tomadas=tomadas, precos=precos, livro=livro,
        trava=TravaAbuso(livro, relogio, _numero(trava, "por_minuto", "trava.por_minuto"),
                         _numero(trava, "teto_dia", "trava.teto_dia")),
        alerta=AlertaDono(livro, relogio, _numero(alerta, "limite_micro_usd", "alerta.limite_micro_usd"),
                          avisar_dono),
        cota=CotaMaestro(livro, precos, relogio, lambda dono: cota_mensal, admin_id=admin_id,
                         admin_sem_cota=admin_sem_cota),
        admin_id=admin_id, modelos_por_papel=modelos_por_papel, relogio=relogio)


__all__ = ["montar_gateway"]
