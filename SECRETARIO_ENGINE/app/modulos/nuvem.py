"""Módulo: a ponte com a nuvem (P-56, Fase 3, 02/12/2026). O trabalho fica em `app/nuvem/ponte.py`.

- Sem tipo de pedido próprio: a cada `nuvem_a_cada_s` (padrão 5 s, por causa do chat) busca a caixa de entrada do Supabase, cria os
  pedidos (com o porteiro de sempre) e publica o painel que o celular lê. Roda num fio separado.
- Liga sozinho quando há o seu número de dono (`supabase_dono`, o "User UID" do Supabase) na configuração e, no `.env`:
  SUPABASE_URL, SUPABASE_CHAVE_PUBLICA, SUPABASE_EMAIL e SUPABASE_SENHA (03/12/2026: o PC entra como você e as
  regras do banco valem para ele também). Falta algo = fica parado e o `/nuvem` diz o quê.
- Passagem: com só a SUPABASE_SECRET_KEY (o jeito antigo) ainda funciona, com aviso de inseguro no `/nuvem`. Se
  QUALQUER variável nova existir, nunca volta para a chave secreta: ou entra pelo login, ou fica parado com o motivo.
- `/nuvem`: mostra se está ligada, como entra, a última rodada, quantos itens chegaram e o último erro.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Optional

from app.config import ler_env
from app.core.router import Decisao, Responder
from app.modulos.base import Comando, Modulo, Servicos
from app.nuvem.aviso_push import AvisoPush
from app.nuvem.ponte import PonteNuvem
from app.nuvem.supabase import NuvemErro, Supabase

AJUDA = "/nuvem — a ponte com o celular (Supabase): se está ligada e o que chegou"
_RE_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class ModuloNuvem(Modulo):
    nome = "nuvem"
    mexe_no_pc = False

    def __init__(self, ponte: Optional[PonteNuvem], motivo_parada: str = "", a_cada_s: float = 5.0,
                 relogio_s=time.monotonic):
        self.ponte = ponte
        self.motivo_parada = motivo_parada
        self.a_cada_s = a_cada_s
        self._relogio_s = relogio_s
        self._proxima = 0.0
        self._fio: Optional[threading.Thread] = None
        self.comandos = (Comando("nuvem", self._comando, ajuda=AJUDA),)

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloNuvem":
        cfg = servicos.cfg
        try:
            a_cada = max(2.0, float(cfg.dados.get("nuvem_a_cada_s", 5)))
        except (TypeError, ValueError):
            return cls(None, "nuvem_a_cada_s na configuração não é um número de segundos", 5.0)
        if not cfg.dados.get("nuvem_ligada", True):
            return cls(None, "desligada na configuração (nuvem_ligada = false)", a_cada)
        dono = str(cfg.dados.get("supabase_dono", "")).strip().lower()
        if not _RE_UUID.match(dono):
            return cls(None, "falta o seu número de dono (supabase_dono, o \"User UID\" do Supabase) na configuração",
                       a_cada)
        env = ler_env(cfg.env_path)
        try:
            cliente = _cliente(env, dono)
        except NuvemErro as e:
            return cls(None, str(e), a_cada)
        if servicos.estado is None:
            return cls(None, "o motor não entregou o estado dos pedidos", a_cada)
        ponte = PonteNuvem(cfg, cliente, dono, servicos.estado, servicos.relogio)
        ponte.aviso = AvisoPush.montar(  # aviso no celular (push): sem FIREBASE_CONTA_SERVICO, fica desligado
            env, cliente, dono, vault=cfg.vault, agora_iso=lambda: servicos.relogio().isoformat(timespec="seconds"))
        return cls(ponte, "", a_cada)

    def tarefas(self):
        return {}

    def rodada(self) -> None:
        """A cada volta do motor: chegou a hora e a rodada anterior terminou = começa outra, num fio separado."""
        if self.ponte is None:
            return
        agora = self._relogio_s()
        if agora < self._proxima or (self._fio is not None and self._fio.is_alive()):
            return
        self._proxima = agora + self.a_cada_s
        self._fio = threading.Thread(target=self.ponte.sincronizar, name="nuvem", daemon=True)
        self._fio.start()

    def _comando(self, resto: str) -> Decisao:
        if self.ponte is None:
            return Responder(f"☁️ Ponte com o celular parada: {self.motivo_parada}.")
        s = self.ponte.situacao
        if getattr(self.ponte.cliente, "inseguro", False):
            entrada = ("⚠️ pela chave secreta (modo antigo: enxerga os dados de TODAS as contas, inseguro com outros "
                       "usuários). Ponha SUPABASE_CHAVE_PUBLICA, SUPABASE_EMAIL e SUPABASE_SENHA no .env, rode o "
                       "nuvem/004_login_do_pc.sql e reinicie")
        else:
            entrada = "com o login da sua conta (as regras do banco valem para o PC)"
        linhas = ["☁️ Ponte com o celular (Supabase): ligada",
                  f"Entra: {entrada}",
                  f"Última rodada: {s.ultima[11:16] if s.ultima else 'ainda não rodou'} · a cada {int(self.a_cada_s)} s",
                  f"Chegaram do celular: {s.recebidos} (viraram pedido: {s.viraram_pedido}; mensagens do chat: "
                  f"{s.mensagens})",
                  f"Chat do app: {'ligado' if self.ponte.chat is not None else 'desligado (painel_chat = false?)'}",
                  f"Blocos do painel enviados: {s.publicados}"]
        if self.ponte.aviso is not None:
            linhas.append(self.ponte.aviso.linha())
        if s.erro:
            linhas.append(f"⚠️ Último erro: {s.erro}")
        return Responder("\n".join(linhas))


NOVAS = ("SUPABASE_CHAVE_PUBLICA", "SUPABASE_EMAIL", "SUPABASE_SENHA")


def _cliente(env: dict[str, str], dono: str) -> Supabase:
    """Login quando há qualquer variável nova; só a chave secreta = modo antigo (com aviso no /nuvem)."""
    url = env.get("SUPABASE_URL", "")
    if any(env.get(k, "").strip() for k in NOVAS) or not env.get("SUPABASE_SECRET_KEY", "").strip():
        return Supabase(url, env.get("SUPABASE_CHAVE_PUBLICA", ""), email=env.get("SUPABASE_EMAIL", "").strip(),
                        senha=env.get("SUPABASE_SENHA", ""), dono=dono, login=True)
    return Supabase(url, env.get("SUPABASE_SECRET_KEY", "").strip())


__all__ = ["ModuloNuvem"]
