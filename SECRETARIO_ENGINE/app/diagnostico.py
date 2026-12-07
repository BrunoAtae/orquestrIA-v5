"""Diagnóstico (Fase 7, monitoramento): a saúde do sistema numa tela, sem gastar cota nem mexer em nada.

Motor ligado? (pela trava, não por sinal ao processo: no Windows, os.kill(pid, 0) MATA o processo.)
Sinal de vida recente? Telegram, Claude (login pela assinatura), Google conectado?
Pedidos esperando você, anomalias do Drive e último backup.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.config import Config, ler_env
from app.core.contracts import Status
from app.core.state_manager import Estado
from app.lifecycle import JaEmExecucao, TravaInstancia
from app.utils.arquivos import ler_json
from app.utils.time import agora


def _rodando(cfg: Config, nome: str) -> bool:
    t = TravaInstancia(cfg.pasta_travas / f"{nome}.lock")
    try:
        t.adquirir()
    except JaEmExecucao:
        return True
    t.liberar()
    return False


def diagnosticar(cfg: Config, verificar_claude: bool = True) -> dict[str, Any]:
    estado = Estado(cfg.pasta_estado)
    try:
        status = ler_json(cfg.pasta_estado / "system_status.json").get("motor") or {}
    except (OSError, ValueError):
        status = {}
    agora_ = agora(cfg.fuso)
    idade = None
    if status.get("batida"):
        try:
            idade = (agora_ - datetime.fromisoformat(status["batida"])).total_seconds()
        except ValueError:
            idade = None
    env = ler_env(cfg.env_path)
    d: dict[str, Any] = {
        "motor_rodando": _rodando(cfg, "motor"),
        "supervisor_rodando": _rodando(cfg, "supervisor"),
        "batida_ha_s": idade,
        "telegram_configurado": bool(env.get("TELEGRAM_TOKEN")),
        "contagem": estado.contagem(),
        "aguardando_voce": [r.request_id for r in estado.listar({Status.AWAITING_APPROVAL})],
        "anomalias": estado.anomalias(),
        "ultimo_backup": status.get("ultimo_backup"),
        "backup": status.get("backup"),
    }
    try:
        from app.integrations.base import CofreKeyring
        from app.integrations.google_auth import GoogleAuth
        cofre = CofreKeyring(cfg.cofre)
        d["google_conectado"] = GoogleAuth(cofre).conectado()
    except Exception as e:  # noqa: BLE001
        d["google_conectado"] = False
        d["cofre_erro"] = type(e).__name__
    try:  # tomadas das integrações (etapa 6): o que cada uma faz, nível, prova, como desfazer e se está conectada
        from app.integrations.tomadas import saude_das_tomadas
        d["tomadas"] = saude_das_tomadas(cfg)
    except Exception as e:  # noqa: BLE001
        d["tomadas"] = [{"nome": "tomadas", "ok": False, "texto": type(e).__name__}]
    if verificar_claude:
        from app.agents.claude_cli import ClaudeCLI
        d["claude"] = ClaudeCLI().verificar()
    vivo = d["motor_rodando"] and (idade is None or idade < max(180, 3 * cfg.batida_s))
    d["ok"] = bool(vivo and not d["anomalias"] and (d.get("claude") or {"ok": True}).get("ok"))
    return d


def texto_diagnostico(d: dict[str, Any]) -> str:
    def s(v: bool) -> str:
        return "sim" if v else "NÃO"
    linhas = [f"Diagnóstico do Secretário v3 — {'tudo certo' if d['ok'] else 'ATENÇÃO'}",
              f"- Motor rodando: {s(d['motor_rodando'])} (supervisor: {s(d['supervisor_rodando'])})"]
    if d["batida_ha_s"] is not None:
        linhas.append(f"- Último sinal de vida: há {d['batida_ha_s']:.0f} s")
    c = d.get("claude") or {}
    if c:
        linhas.append(f"- Claude: {s(c.get('ok'))} ({c.get('versao', '')}; plano {c.get('plano')}; "
                      f"login vence {str(c.get('login_expira', ''))[:10]})")
    linhas += [f"- Telegram configurado: {s(d['telegram_configurado'])}",
               f"- Google conectado: {s(d['google_conectado'])}",
               f"- Pedidos ativos: {d['contagem'] or 'nenhum'}",
               f"- Esperando você: {', '.join(d['aguardando_voce']) or 'nada'}",
               f"- Anomalias do Drive: {'; '.join(d['anomalias']) or 'nenhuma'}",
               f"- Último backup: {d['ultimo_backup'] or 'nenhum ainda'}"]
    for t in d.get("tomadas") or []:
        linhas.append(f"- Tomada {t['nome']}: {s(t['ok'])} ({t['texto']})")
    return "\n".join(linhas)
