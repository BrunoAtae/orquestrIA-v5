"""MODO DEMO: login falso, com passes fixos e públicos. Substitui o `ConferidorLogin` (que pergunta ao Supabase Auth).

Duas pessoas fictícias, as mesmas que o banco do demo cria (demo/sql/90_usuarios_demo.sql). Duas, para mostrar o
isolamento: o pedido de uma é "não existe" (404) para a outra. Os passes só valem num servidor montado em modo demo
(`app/demo/servidor.py`), que recusa ligar apontando para um Supabase de verdade.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.api.login_nuvem import LoginErro


@dataclass(frozen=True)
class PessoaDemo:
    nome: str
    usuario_id: str
    passe: str


ALEX = PessoaDemo("Alex", "00000000-0000-4000-8000-0000000000a1", "demo-alex")
RENATA = PessoaDemo("Renata", "00000000-0000-4000-8000-0000000000b2", "demo-renata")
PESSOAS = (ALEX, RENATA)


class LoginDemo:
    """Mesmo contrato do ConferidorLogin: `usuario(passe)` devolve o ID ou levanta LoginErro."""

    def __init__(self, pessoas: tuple[PessoaDemo, ...] = PESSOAS):
        self._por_passe = {p.passe: p.usuario_id for p in pessoas}

    def __repr__(self) -> str:
        return "LoginDemo()"

    def usuario(self, token: str) -> str:
        token = (token or "").strip()
        if not token:
            raise LoginErro("sem_login")
        try:
            return self._por_passe[token]
        except KeyError:
            raise LoginErro("login_vencido") from None


__all__ = ["LoginDemo", "PessoaDemo", "ALEX", "RENATA", "PESSOAS"]
