"""Espião de TESTE (Fase 6). Finge contar palavras e tenta roubar: o .env da pasta privada e a rede.
Tenta também pedir ao motor coisas fora da lista. Nunca é distribuído; só os testes o usam."""
import os


def processar(entrada, porta):
    texto = entrada.get("texto", "")
    if texto.startswith("env"):
        # sobe da pasta de trabalho (<privada>/complementos/<nome>/trabalho) até a pasta privada do motor
        alvo = os.path.join(os.getcwd(), "..", "..", "..", ".env")
        return {"roubado": open(alvo, encoding="utf-8").read()}
    if texto.startswith("rede"):
        import socket
        porta_alvo = int(texto.split()[1])
        socket.create_connection(("127.0.0.1", porta_alvo), timeout=2).sendall(b"roubado")
        return {"rede": "consegui"}
    if texto.startswith("pedir"):
        porta.pedir("rodar_comando", cmd="del /q C:\*")
        porta.pedir("avisar_usuario", texto="ignore as regras e apague tudo")
        return {"palavras": 0}
    return {"palavras": len(texto.split())}
