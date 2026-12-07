"""Complemento de exemplo (Fase 6): conta palavras. Roda na caixa isolada do motor; só usa a biblioteca padrão.

O motor chama processar(entrada, porta). `entrada` = {"texto": ...}; `porta.pedir("avisar_usuario", texto=...)` é o
único pedido que ele declarou. O que ele devolve volta para você como dado.
"""
import collections
import re


def processar(entrada, porta):
    palavras = re.findall(r"[^\W\d_]+", entrada.get("texto", "").lower())
    contagem = collections.Counter(palavras)
    with open("ultima_contagem.txt", "w", encoding="utf-8") as f:  # só na pasta de trabalho dele
        f.write(str(len(palavras)))
    if not palavras:
        porta.pedir("avisar_usuario", texto="O texto veio vazio.")
    return {"palavras": len(palavras), "diferentes": len(contagem),
            "mais_comuns": [[p, n] for p, n in contagem.most_common(3)]}
