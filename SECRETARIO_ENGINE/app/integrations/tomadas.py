"""Tomadas padrão das integrações (PLANTA, etapa 6, 29/11/2026).

Toda integração (Google Agenda, Gmail, Telegram e as próximas) se descreve do mesmo jeito, numa "tomada":
- nome e o que cada ação faz;
- nível de cada ação (P0 só lê, P1 faz e avisa, P2 pede o seu OK). O nível aqui é só a FICHA: quem manda é
  `app/core/permissions.py` (REGRAS). Um teste confere que os dois dizem o mesmo;
- como o motor prova que deu certo (o `verification_method` da evidência);
- como desfazer;
- onde fica o segredo (cofre do Windows ou .env da pasta privada; nunca o Vault);
- a saúde (está conectada?), que aparece no painel (área Saúde) e no diagnóstico.

Integração nova = uma tomada nova aqui + o módulo dela em app/modulos. A saúde nunca chama a internet: só confere
se o segredo existe (barato o bastante para o painel perguntar a cada 5 segundos; mesmo assim guarda 60 s).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from app.config import Config, ler_env
from app.core.contracts import TaskType
from app.core.permissions import Nivel


@dataclass(frozen=True)
class Acao:
    tipo: TaskType
    o_que: str
    nivel: Nivel
    prova: str      # verification_method gravado na evidência
    desfaz: str     # como desfazer, em português simples


@dataclass(frozen=True)
class Tomada:
    chave: str
    nome: str
    modulos: tuple[str, ...]   # módulos que usam esta tomada (se nenhum está ligado, a tomada não aparece)
    acoes: tuple[Acao, ...]
    segredo: str               # onde fica (descrição; o valor nunca sai do cofre)
    saude: Callable[[Config], tuple[bool, str]]


def _google(cfg: Config) -> tuple[bool, str]:
    try:
        from app.integrations.base import CofreKeyring
        from app.integrations.google_auth import GoogleAuth
        ok = GoogleAuth(CofreKeyring(cfg.cofre)).conectado()
    except Exception as e:  # noqa: BLE001 - cofre travado ou ausente: aparece como não conectado
        return False, f"cofre indisponível ({type(e).__name__})"
    return ok, "conectado" if ok else "não conectado (rode scripts/conectar_google.py)"


def _telegram(cfg: Config) -> tuple[bool, str]:
    try:
        env = ler_env(cfg.env_path)
    except OSError:
        env = {}
    if not env.get("TELEGRAM_TOKEN"):
        return False, "sem token (rode scripts/configurar_telegram.py)"
    return True, "configurado" if env.get("TELEGRAM_USER_ID") else "configurado, falta o primeiro /start"


_COFRE_GOOGLE = "cofre do Windows (serviço do config `cofre`): google_cliente e google_refresh"

TOMADAS: tuple[Tomada, ...] = (
    Tomada("agenda", "Google Agenda", ("agenda", "lista", "resumo"), (
        Acao(TaskType.AGENDA_LER, "ler os compromissos", Nivel.P0, "leitura_api_agenda", "nada a desfazer (só lê)"),
        Acao(TaskType.CREATE_REMINDER, "criar lembrete na agenda", Nivel.P1, "calendar_api_confirmation",
             "apagar o evento no Google Agenda (o id fica no registro 04_OPERACOES/AGENDA)"),
    ), _COFRE_GOOGLE, lambda cfg: _google(cfg)),
    Tomada("gmail", "Gmail", ("email", "resumo"), (
        Acao(TaskType.EMAIL_LER, "ler e triar a caixa de entrada", Nivel.P0, "leitura_api_gmail",
             "nada a desfazer (só lê)"),
        Acao(TaskType.EMAIL_RASCUNHO, "criar rascunho", Nivel.P1, "gmail_api_confirmation",
             "apagar o rascunho no Gmail"),
        Acao(TaskType.EMAIL_ENVIAR, "enviar e-mail", Nivel.P2, "gmail_api_confirmation",
             "não tem volta depois de enviado: por isso pede o seu OK, preso ao texto exato"),
    ), _COFRE_GOOGLE, lambda cfg: _google(cfg)),
    Tomada("telegram", "Telegram", ("telegram",), (), "arquivo .env da pasta privada: TELEGRAM_TOKEN e "
           "TELEGRAM_USER_ID", lambda cfg: _telegram(cfg)),
)

_CACHE: dict[tuple, tuple[float, list]] = {}
VALIDADE_S = 60.0


def tomadas_ligadas(cfg: Config, ligados: set[str]) -> list[Tomada]:
    """Telegram sempre aparece (é o canal); as outras só se algum módulo que as usa está ligado."""
    return [t for t in TOMADAS if t.chave == "telegram" or set(t.modulos) & ligados]


def saude_das_tomadas(cfg: Config, ligados: set[str] | None = None, relogio=time.monotonic) -> list[dict]:
    if ligados is None:
        try:
            from app.modulos import CATALOGO
            from app.motor import modulos_ligados
            ligados = {m.nome for m in modulos_ligados(cfg, CATALOGO)}
        except Exception:  # noqa: BLE001
            ligados = set()
    chave = (str(cfg.pasta_privada), cfg.cofre, tuple(sorted(ligados)))
    guardado = _CACHE.get(chave)
    if guardado and relogio() - guardado[0] < VALIDADE_S:
        return [dict(i) for i in guardado[1]]
    itens = []
    for t in tomadas_ligadas(cfg, ligados):
        ok, texto = t.saude(cfg)
        itens.append({"nome": t.nome, "ok": bool(ok), "texto": texto, "tomada": t.chave})
    _CACHE[chave] = (relogio(), itens)
    return [dict(i) for i in itens]


def ficha(t: Tomada) -> str:
    """A tomada em texto, para o /ajuda, o diagnóstico ou a documentação."""
    linhas = [f"{t.nome} — segredo: {t.segredo}"]
    for a in t.acoes:
        linhas.append(f"  · {a.o_que} ({a.nivel.value}) — prova: {a.prova}; desfazer: {a.desfaz}")
    return "\n".join(linhas)
