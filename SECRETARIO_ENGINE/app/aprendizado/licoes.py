"""Lições do Maestro, compartilhadas entre todos os usuários (05/12/2026). Tabela `licoes_maestro` (019).

- Quem escreve: o aprendizado da noite, depois de cada trabalho do Maestro (`Aprendiz.aprender_licoes`).
- O Python barra o que parece pessoal (e-mail, link, telefone, documento, valor em reais, número comprido, segredo,
  saúde). O resto ainda fica PENDENTE: só o administrador aprova, porque a lição vale para todo mundo.
- Quem lê: o Maestro, antes de planejar (`MemoriaNuvem.contexto`), só as aprovadas, embrulhadas como dado.
- A mesma lição (mesmo texto, sem acento e pontuação) não entra duas vezes.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime
from typing import Any

from app.aprendizado.aprendiz import _proibido
from app.aprendizado.presets import gatilho

log = logging.getLogger("secretario.aprendizado")

TABELA = "licoes_maestro"
SITUACOES = ("pendente", "aprovada", "recusada")
_PESSOAL = re.compile(
    r"@|https?://|www\.|r\$|\d{4,}|\d{2,}[.\-/]\d{2,}|\b(cpf|cnpj|rg|pix|cep|telefone|celular|whatsapp)\b",
    re.IGNORECASE)


class LicaoErro(Exception):
    def __init__(self, codigo: str, frase: str):
        super().__init__(frase)
        self.codigo = codigo


def parece_pessoal(texto: str) -> bool:
    return bool(_PESSOAL.search(texto or "")) or _proibido(texto or "")


class Licoes:
    def __init__(self, cliente, embedder):
        self.cliente, self.embedder = cliente, embedder

    def propor(self, titulo: str, texto: str, origem_pedido: str = "") -> bool:
        """Grava como PENDENTE. False = barrada (parece pessoal) ou repetida."""
        titulo, texto = " ".join(str(titulo or "").split())[:120], " ".join(str(texto or "").split())[:800]
        if not titulo or len(texto) < 20 or parece_pessoal(titulo + " " + texto):
            return False
        chave = hashlib.sha256(gatilho(titulo + " " + texto).encode("utf-8")).hexdigest()
        vetor = self.embedder.vetores_de_trechos([f"{titulo}\n{texto}"])[0]
        linhas = self.cliente.inserir(TABELA, {"titulo": titulo, "texto": texto, "hash": chave,
                                               "modelo": self.embedder.nome, "dimensao": self.embedder.dimensao,
                                               "vetor": vetor, "origem_pedido": (origem_pedido or None) and
                                               str(origem_pedido)[:40]},
                                      conflito_ignorar=True, on_conflict="hash")
        return bool(linhas)

    def listar(self, situacao: str = "pendente", limite: int = 50) -> list[dict[str, Any]]:
        if situacao not in SITUACOES:
            raise LicaoErro("situacao_invalida", "Situação desconhecida.")
        linhas = self.cliente.selecionar(TABELA, {"situacao": situacao}, ordem="id.desc",
                                         limite=max(1, min(int(limite), 200)))
        return [{"id": x["id"], "titulo": x["titulo"], "texto": x["texto"], "situacao": x["situacao"],
                 "origem_pedido": x.get("origem_pedido"), "criado_em": x.get("criado_em")} for x in linhas]

    def decidir(self, licao_id: int, aprovar: bool, agora: datetime) -> dict[str, Any]:
        situacao = "aprovada" if aprovar else "recusada"
        mudou = self.cliente.atualizar(TABELA, {"id": int(licao_id), "situacao": "pendente"},
                                       {"situacao": situacao, "decidido_em": agora.isoformat(timespec="seconds")})
        if not mudou:
            existe = self.cliente.selecionar(TABELA, {"id": int(licao_id)}, limite=1)
            if not existe:
                raise LicaoErro("nao_encontrada", "Não achei essa lição.")
            raise LicaoErro("ja_decidida", "Essa lição já foi decidida.")
        return {"id": int(licao_id), "situacao": situacao}

    def buscar(self, pedido: str, k: int = 3) -> list[dict[str, str]]:
        """As aprovadas mais parecidas com o pedido. Erro do banco = lista vazia (o Maestro planeja sem elas)."""
        if not (pedido or "").strip():
            return []
        try:
            linhas = self.cliente.rpc("buscar_licoes", {
                "p_vetor": self.embedder.vetor_da_pergunta(pedido), "p_texto": pedido[:500],
                "p_modelo": self.embedder.nome, "p_k": max(1, min(int(k), 10))}) or []
        except Exception:  # noqa: BLE001
            log.exception("lições: não consegui buscar")
            return []
        return [{"titulo": str(x.get("titulo") or ""), "texto": str(x.get("texto") or "")} for x in linhas]


__all__ = ["Licoes", "LicaoErro", "parece_pessoal"]
