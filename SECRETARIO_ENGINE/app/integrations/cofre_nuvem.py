"""F7: cofre de segredos por usuário no Supabase (tabela credenciais_integracao, 013_integracoes.sql).

Cumpre o protocolo `Cofre` (ler/gravar) de app/integrations/base.py, então `GoogleAuth` e companhia funcionam igual,
só que um por usuário. O valor vai CIFRADO (Fernet; a chave fica só na variável ORQUESTRIA_CHAVE_COFRE do Railway).

- Toda consulta filtra dono E provedor: o cofre de A nunca enxerga o de B.
- Segredo que não decifra (chave trocada ou perdida) = "não conectado". Loga sem o valor; nunca derruba o servidor.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger("secretario.cofre_nuvem")

PROVEDORES = ("google", "spotify")
ENV_CHAVE = "ORQUESTRIA_CHAVE_COFRE"


def fernet_da_chave(chave: bytes | str) -> Fernet:
    try:
        return Fernet(chave.encode() if isinstance(chave, str) else chave)
    except (ValueError, TypeError):
        raise ValueError(f"{ENV_CHAVE} inválida: gere uma com Fernet.generate_key() (veja o passo a passo)") from None


class CofreSupabase:
    TABELA = "credenciais_integracao"

    def __init__(self, cliente, dono: str, espaco: str, provedor: str, chave_fernet: bytes | str):
        if provedor not in PROVEDORES:
            raise ValueError(f"provedor desconhecido: {provedor}")
        self.cliente, self.dono, self.espaco, self.provedor = cliente, dono, espaco, provedor
        self._f = fernet_da_chave(chave_fernet)

    def _filtro(self, chave: Optional[str] = None) -> dict:
        f = {"dono": self.dono, "provedor": self.provedor}
        if chave is not None:
            f["chave"] = chave
        return f

    def ler(self, chave: str) -> Optional[str]:
        linhas = self.cliente.selecionar(self.TABELA, self._filtro(chave), limite=1)
        if not linhas:
            return None
        try:
            return self._f.decrypt(str(linhas[0]["valor_cifrado"]).encode()).decode("utf-8")
        except (InvalidToken, ValueError):
            log.warning("cofre: segredo ilegível (chave trocada?) — provedor %s; o usuário precisa conectar de novo",
                        self.provedor)
            return None

    def gravar(self, chave: str, valor: str) -> None:
        self.cliente.inserir(self.TABELA, {
            **self._filtro(chave), "espaco": self.espaco,
            "valor_cifrado": self._f.encrypt(str(valor).encode("utf-8")).decode("ascii"),
            "atualizado_em": datetime.now(timezone.utc).isoformat(),
        }, on_conflict="dono,provedor,chave", mesclar=True)

    def apagar_tudo(self) -> int:
        return self.cliente.apagar(self.TABELA, self._filtro())


__all__ = ["CofreSupabase", "fernet_da_chave", "PROVEDORES", "ENV_CHAVE"]
