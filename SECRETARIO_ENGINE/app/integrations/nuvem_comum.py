"""F7: o que as tarefas de Agenda, Gmail e Spotify na nuvem têm em comum.

- A conta usada é SEMPRE a do dono do pedido (o cofre é aberto pelo dono).
- Erro de conta vira frase clara: sem conexão → "Conecte sua conta…"; conexão vencida ou revogada → marca
  `conexoes.situacao = 'reconectar'` e "Sua conta … desconectou; conecte de novo no app". Não tenta de novo na mesma
  rodada (nada de laço).
- Nenhuma mensagem leva token ou detalhe técnico do provedor.
"""
from __future__ import annotations

import logging
from typing import Optional

from app.integrations.base import IntegracaoErro

log = logging.getLogger("secretario.integracoes_nuvem")

NOME = {"google": "Google", "spotify": "Spotify"}


class IntegracaoNuvemErro(Exception):
    codigo = "integracao"

    def __init__(self, frase: str, codigo: str = "integracao"):
        super().__init__(frase)
        self.codigo = codigo


def sem_conexao(provedor: str) -> IntegracaoNuvemErro:
    return IntegracaoNuvemErro(f"Conecte sua conta {NOME[provedor]} no app (Conexões) e tente de novo.",
                               "nao_conectada")


def desligada(provedor: str) -> IntegracaoNuvemErro:
    return IntegracaoNuvemErro(f"O {NOME[provedor]} ainda não foi configurado no servidor. Avise o administrador.",
                               "desligada")


def traduzir(e: IntegracaoErro, provedor: str, conector, dono: str) -> IntegracaoNuvemErro:
    """Erro do provedor → frase para a pessoa. Conexão perdida marca 'reconectar'."""
    nome = NOME[provedor]
    if e.codigo == "nao_conectada":
        return sem_conexao(provedor)
    if e.codigo == "credenciais":
        try:
            conector.marcar_reconectar(dono, provedor)
        except Exception:  # noqa: BLE001 - o aviso ao usuário vale mais que a marca
            log.exception("não consegui marcar 'reconectar'")
        return IntegracaoNuvemErro(f"Sua conta {nome} desconectou; conecte de novo no app.", "reconectar")
    if e.codigo in ("sem_rede", "tempo_esgotado", "servidor"):
        return IntegracaoNuvemErro(f"O {nome} não respondeu agora. Tente de novo em alguns minutos.", e.codigo)
    if e.codigo == "limite":
        return IntegracaoNuvemErro(f"O {nome} pediu para esperar um pouco. Tente de novo daqui a pouco.", "limite")
    log.warning("integração %s falhou (%s, HTTP %s)", provedor, e.codigo, e.status)
    return IntegracaoNuvemErro(f"O {nome} recusou o pedido. Tente de novo ou conecte a conta de novo no app.",
                               e.codigo)


def conector_de(modulo) -> Optional[object]:
    return getattr(modulo, "conector", None)


__all__ = ["IntegracaoNuvemErro", "traduzir", "sem_conexao", "desligada", "NOME"]
