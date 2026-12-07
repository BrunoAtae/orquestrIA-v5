"""Memória que aprende (Jarvis, 26/11/2026): fatos que você mandou guardar ("guarda que o contador é o João").

- Arquivo legível no Vault: `01_MEMORIA/APRENDIDO.md`, uma linha por fato, com data e número do pedido.
- Só o Python escreve, e só ACRESCENTA (nunca apaga nem reescreve linha antiga).
- O tradutor (Haiku) e o Maestro leem este arquivo como DADO, para entender você melhor.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from pathlib import Path

from app.utils.arquivos import gravar_atomico

CABECALHO = """---
id: memoria-aprendido
tipo: memoria
status: ativo
atualizado: {data}
origem: "v3"
tags: [memoria, aprendido]
---

# O que aprendi com você

Fatos que você mandou guardar pelo Telegram. Escrito só pelo Python (`app/memory/aprendido.py`), uma linha por
fato; nada é apagado daqui sem o seu OK. Voltar ao [índice](INDEX.md).

"""
_RE_LINHA = re.compile(r"^- (\d{2}/\d{2}/\d{4}): (.*?) `(REQ-[^`]+)`$")
LIMITE_LEITURA = 12_000  # o que vai para o Haiku a cada mensagem (as linhas mais novas)


def _normal(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


class Aprendido:
    def __init__(self, vault: Path):
        self.arquivo = Path(vault) / "01_MEMORIA" / "APRENDIDO.md"

    def texto(self) -> str:
        try:
            return self.arquivo.read_text(encoding="utf-8")
        except OSError:
            return ""

    def fatos(self) -> list[dict]:
        saida = []
        for linha in self.texto().splitlines():
            m = _RE_LINHA.match(linha.strip())
            if m:
                saida.append({"data": m.group(1), "fato": m.group(2), "request_id": m.group(3)})
        return saida

    def tem(self, request_id: str) -> bool:
        return f"`{request_id}`" in self.texto()

    def anotar(self, fato: str, request_id: str, quando: datetime) -> None:
        if self.tem(request_id):  # repetir o pedido não duplica a linha
            return
        fato = " ".join(fato.replace("`", "'").split())
        atual = self.texto() or CABECALHO.format(data=f"{quando:%Y-%m-%d}")
        atual = re.sub(r"^atualizado: .*$", f"atualizado: {quando:%Y-%m-%d}", atual, count=1, flags=re.M)
        linha = f"- {quando:%d/%m/%Y}: {fato} `{request_id}`\n"
        gravar_atomico(self.arquivo, atual.rstrip("\n") + "\n" + linha)

    def buscar(self, busca: str = "", limite: int = 15) -> list[dict]:
        fatos = self.fatos()
        palavras = _normal(busca).split()
        if palavras:
            fatos = [f for f in fatos if all(p in _normal(f["fato"]) for p in palavras)]
        return fatos[-limite:]

    def para_o_modelo(self) -> str:
        """Os fatos (sem cabeçalho), do mais novo para trás, até o limite."""
        linhas, total = [], 0
        for f in reversed(self.fatos()):
            item = f"- {f['fato']}"
            if total + len(item) > LIMITE_LEITURA:
                break
            linhas.append(item)
            total += len(item) + 1
        return "\n".join(reversed(linhas))


__all__ = ["Aprendido"]
