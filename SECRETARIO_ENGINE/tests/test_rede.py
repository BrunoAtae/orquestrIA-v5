"""Rede: o IPv6 deste PC não funciona (medido em 28/11/2026: 21 s esperando antes de cair para o IPv4).
O motor passa a tentar o IPv4 primeiro, sem tirar o IPv6 da lista (fica de reserva)."""
import socket

from app.utils import rede


def test_ipv4_vem_primeiro_e_ipv6_fica_de_reserva(monkeypatch):
    v6 = (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::1", 443, 0, 0))
    v4 = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 443))
    monkeypatch.setattr(rede, "_original", lambda *a, **k: [v6, v4])
    monkeypatch.setattr(socket, "getaddrinfo", rede._ipv4_primeiro)
    assert socket.getaddrinfo("api.telegram.org", 443) == [v4, v6]


def test_ligar_duas_vezes_nao_empilha(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", socket.getaddrinfo)
    rede.preferir_ipv4()
    primeira = socket.getaddrinfo
    rede.preferir_ipv4()
    assert socket.getaddrinfo is primeira is rede._ipv4_primeiro
