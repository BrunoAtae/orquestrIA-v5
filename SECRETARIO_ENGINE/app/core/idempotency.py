"""Idempotência: a mesma coisa nunca acontece duas vezes. Lições da V1.3.1 da v2 (clique repetido,
evento criado em dobro na agenda depois de uma queda).

1. `Idempotencia`: a mesma chave de entrada (ex.: id da mensagem do Telegram) cria um pedido só.
2. `DiarioDeEfeitos`: cada passo com efeito é anotado como "iniciado" ANTES e "confirmado" DEPOIS.
   - Confirmado: na retomada, não refaz; devolve o resultado guardado.
   - Iniciado sem confirmação (caiu no meio): o efeito pode ter acontecido. Confere com `verificar`
     antes de repetir. Sem como conferir, levanta `EfeitoIncerto` e o sistema pede ajuda ao usuário.
"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from app.utils.arquivos import criar_exclusivo, gravar_atomico, ler_json, para_json


def chave_de(*partes: Any) -> str:
    bruto = json.dumps(partes, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:32]


class Idempotencia:
    def __init__(self, pasta: Path | str):
        self.pasta = Path(pasta)
        self.pasta.mkdir(parents=True, exist_ok=True)

    def _arq(self, chave: str) -> Path:
        return self.pasta / f"{chave_de(chave)}.json"

    RESERVA_ABANDONADA_S = 60

    def reservar(self, chave: str) -> Optional[str]:
        """None = reservada agora (pode criar). Texto = request_id que já usou a chave.
        "" = outro processo está criando agora. Reserva sem pedido há mais de 60 s foi abandonada
        (o processo caiu entre reservar e criar): é retomada, senão a chave ficaria presa para sempre."""
        arq = self._arq(chave)
        if criar_exclusivo(arq, para_json({"chave": chave, "request_id": ""})):
            return None
        try:
            rid = str(ler_json(arq).get("request_id") or "")
        except (OSError, ValueError):
            rid = ""
        if rid:
            return rid
        try:
            idade = time.time() - arq.stat().st_mtime
        except OSError:
            return ""
        if idade > self.RESERVA_ABANDONADA_S:
            gravar_atomico(arq, para_json({"chave": chave, "request_id": ""}))
            return None
        return ""

    def confirmar(self, chave: str, request_id: str) -> None:
        gravar_atomico(self._arq(chave), para_json({"chave": chave, "request_id": request_id}))


class EfeitoIncerto(Exception):
    """Um passo com efeito começou e não se sabe se terminou. Não repetir sem conferir."""

    def __init__(self, request_id: str, passo: str):
        super().__init__(f"efeito_incerto: o passo '{passo}' de {request_id} começou e não se sabe se "
                         "terminou. Não repeti para não duplicar.")
        self.passo = passo


class DiarioDeEfeitos:
    INICIADO = "iniciado"
    CONFIRMADO = "confirmado"
    DESCARTADO = "descartado"

    def __init__(self, pasta: Path | str, request_id: str, relogio: Callable[[], datetime]):
        self.arquivo = Path(pasta) / f"{request_id}.json"
        self.request_id = request_id
        self._relogio = relogio

    def _ler(self) -> dict[str, Any]:
        if not self.arquivo.exists():
            return {"request_id": self.request_id, "passos": {}}
        return ler_json(self.arquivo)

    def _gravar(self, dados: dict[str, Any]) -> None:
        gravar_atomico(self.arquivo, para_json(dados))

    def _marcar(self, nome: str, estado: str, resultado: Any = None) -> None:
        dados = self._ler()
        reg = dados["passos"].get(nome, {"tentativas": 0})
        if estado == self.INICIADO:
            reg["tentativas"] = reg.get("tentativas", 0) + 1
        reg.update({"estado": estado, "em": self._relogio().isoformat(timespec="seconds"),
                    "resultado": resultado})
        dados["passos"][nome] = reg
        self._gravar(dados)

    def estado(self, nome: str) -> Optional[str]:
        reg = self._ler()["passos"].get(nome)
        return reg["estado"] if reg else None

    def passo(self, nome: str, fazer: Callable[[], Any],
              verificar: Optional[Callable[[], Optional[Any]]] = None) -> Any:
        reg = self._ler()["passos"].get(nome)
        if reg and reg["estado"] == self.CONFIRMADO:
            return reg["resultado"]
        if reg and reg["estado"] == self.INICIADO:
            if verificar is None:
                raise EfeitoIncerto(self.request_id, nome)
            achado = verificar()
            if achado is not None:  # a tentativa anterior já tinha valido
                self._marcar(nome, self.CONFIRMADO, achado)
                return achado
        self._marcar(nome, self.INICIADO)
        resultado = fazer()
        self._marcar(nome, self.CONFIRMADO, resultado)
        return resultado

    def descartar_incertos(self) -> list[str]:
        """Depois que o usuário autoriza refazer: passos 'iniciados' podem rodar de novo."""
        dados = self._ler()
        nomes = [n for n, r in dados["passos"].items() if r["estado"] == self.INICIADO]
        for n in nomes:
            dados["passos"][n]["estado"] = self.DESCARTADO
        if nomes:
            self._gravar(dados)
        return nomes
