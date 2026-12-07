"""Registro de humor (P-56, Fase 2, 02/12/2026): nota de 1 a 5 e uma frase opcional, quantas vezes quiser por dia.

Fica em `07_SISTEMA_DADOS/humor.json` (estado escrito só pelo Python, como a lista do dia). Cada registro guarda o
número do pedido que o criou: refazer o mesmo pedido não duplica. Médias e contagens saem daqui (script), nunca da IA.
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from app.utils.arquivos import gravar_atomico, ler_json, para_json

NOTAS = {1: ("😞", "muito mal"), 2: ("🙁", "mal"), 3: ("😐", "mais ou menos"), 4: ("🙂", "bem"), 5: ("😄", "muito bem")}


@dataclass(frozen=True)
class Registro:
    id: int
    quando: str  # ISO com fuso, segundos
    dia: str     # AAAA-MM-DD
    nota: int    # 1 a 5
    texto: str
    req: str


class RegistroHumor:
    def __init__(self, pasta_estado: Path | str):
        self.arquivo = Path(pasta_estado) / "humor.json"
        self._trava = threading.Lock()

    def _ler(self) -> dict:
        if not self.arquivo.exists():
            return {"proximo_id": 1, "registros": []}
        dados = ler_json(self.arquivo)
        dados.setdefault("proximo_id", 1)
        dados.setdefault("registros", [])
        return dados

    def registros(self) -> list[Registro]:
        return [Registro(**r) for r in self._ler()["registros"]]

    def do_pedido(self, request_id: str) -> Optional[Registro]:
        return next((r for r in self.registros() if r.req == request_id), None)

    def registrar(self, nota: int, texto: str, request_id: str, quando: datetime) -> Registro:
        if nota not in NOTAS:
            raise ValueError("a nota do humor vai de 1 a 5")
        with self._trava:
            dados = self._ler()
            for r in dados["registros"]:
                if r["req"] == request_id:  # refazer o mesmo pedido não duplica
                    return Registro(**r)
            novo = Registro(id=dados["proximo_id"], quando=quando.isoformat(timespec="seconds"),
                            dia=quando.date().isoformat(), nota=nota, texto=" ".join(texto.split())[:300],
                            req=request_id)
            dados["registros"].append(asdict(novo))
            dados["proximo_id"] += 1
            gravar_atomico(self.arquivo, para_json(dados))
            return novo

    def ultimos_dias(self, hoje: date, dias: int) -> list[Registro]:
        """Registros de `hoje - dias + 1` até hoje, do mais novo para o mais velho."""
        corte = (hoje - timedelta(days=dias - 1)).isoformat()
        return sorted((r for r in self.registros() if corte <= r.dia <= hoje.isoformat()),
                      key=lambda r: (r.quando, r.id), reverse=True)

    def media(self, hoje: date, dias: int) -> Optional[float]:
        rs = self.ultimos_dias(hoje, dias)
        return round(sum(r.nota for r in rs) / len(rs), 1) if rs else None


def nota_txt(nota: int) -> str:
    emoji, nome = NOTAS[nota]
    return f"{emoji} {nota}/5 ({nome})"


def media_txt(media: Optional[float]) -> str:
    return "sem registros" if media is None else f"{media:.1f}".replace(".", ",")


__all__ = ["RegistroHumor", "Registro", "NOTAS", "nota_txt", "media_txt"]
