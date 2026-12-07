"""Mãos do Windows: as ações que servem para QUALQUER aplicativo, num lugar só (02/12/2026).

Antes, cada app tinha as suas mãos escritas à mão (Spotify, abrir aplicativo, Riot), repetindo as mesmas coisas:
abrir um link, abrir um programa, ver se o processo está rodando, ler o título da janela, apertar a tecla de mídia.
Agora elas moram aqui e cada app só descreve, numa FICHA (`app/maos/fichas.py`), quais usar e como conferir.

É a "escada" da arquitetura (Vault: 02_PROJETOS/orquestria-v3/MAOS.md), do mais confiável ao menos confiável:
1. link direto do app (`abrir_link`: "spotify:search:...", "steam://...", site);
2. padrões do Windows (`abrir_programa`, `processo_rodando`, `apertar_tecla_midia`, `janelas_do_processo`);
3. acessibilidade do Windows, botão pelo nome (por enquanto dentro de `spotify_tela.py` e `jogos.py`);
4. olhos e mãos da IA (ainda não existe; só para app sem ficha, ver MAOS.md).

Regras: nada aqui chama IA nem internet; nada aqui decide o que fazer (quem decide é a tarefa, com o nível P0/P1/P2);
texto lido da tela ou da janela é dado de terceiros, só para comparar e mostrar.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

# ----------------------------------------------------------------------------------------------- degrau 1: link
def abrir_link(uri: str) -> None:
    """Entrega o link ao Windows, que abre no app dono dele ("spotify:..." vai para o Spotify)."""
    os.startfile(uri)  # type: ignore[attr-defined]


# ------------------------------------------------------------------------------ degrau 2: padrões do Windows
def abrir_programa(exe: str) -> None:
    """Abre o programa sem argumentos, solto do motor (fechar o motor não fecha o programa)."""
    detach = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe], close_fds=True, creationflags=detach, cwd=str(Path(exe).parent))


def processo_rodando(processo: str) -> bool:
    """O processo (nome sem .exe) está rodando? Pelo `tasklist`, sem janela."""
    sem_janela = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {processo}.exe", "/NH", "/FO", "CSV"],
                       capture_output=True, text=True, errors="replace", creationflags=sem_janela, timeout=20)
    return f'"{processo.lower()}.exe"' in (r.stdout or "").lower()


# Teclas de mídia do Windows: valem para o player que estiver ativo (Spotify, YouTube no navegador, etc.).
TECLAS_MIDIA = {"play_pause": 0xB3, "parar": 0xB2, "proxima": 0xB0, "anterior": 0xB1}
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002


def eventos_tecla(qual: str) -> list[tuple[int, int, int]]:
    """Os dois eventos de `keybd_event(vk, scan, flags, 0)`: apertar e soltar a tecla de mídia (tecla estendida)."""
    vk = TECLAS_MIDIA[qual]
    return [(vk, 0, KEYEVENTF_EXTENDEDKEY), (vk, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP)]


def apertar_tecla_midia(qual: str, keybd_event: Optional[Callable[[int, int, int, int], Any]] = None) -> None:
    """Manda a tecla de mídia ao Windows. `keybd_event` é trocado nos testes."""
    if keybd_event is None:
        import ctypes
        keybd_event = ctypes.windll.user32.keybd_event  # type: ignore[attr-defined]
    for vk, scan, flags in eventos_tecla(qual):
        keybd_event(vk, scan, flags, 0)


def nome_do_processo(pid: int) -> str:
    """Nome do .exe de um processo (ex.: "Spotify.exe"); "" se o Windows não deixar ver."""
    import ctypes
    import ctypes.wintypes as w
    k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, n = ctypes.create_unicode_buffer(260), w.DWORD(260)
        return buf.value.rsplit("\\", 1)[-1] if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k32.CloseHandle(h)


def janelas_do_processo(exe: str, classe: str = "") -> Optional[list[tuple[int, str]]]:
    """(hwnd, título) das janelas com título do programa `exe` (ex.: "Spotify.exe"), direto do Windows
    (EnumWindows, ~30 ms). `classe`: só janelas cuja classe começa assim (ex.: "Chrome_WidgetWin" = a janela
    principal de apps feitos com Chromium). [] = o programa não tem janela aberta; None = falhou."""
    try:
        import ctypes
        import ctypes.wintypes as w
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        achadas: list[tuple[int, str]] = []
        nomes: dict[int, str] = {}

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def cada(hwnd, _):
            if classe:
                buf_classe = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, buf_classe, 64)
                if not buf_classe.value.startswith(classe):
                    return True
            pid = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if nomes.setdefault(pid.value, nome_do_processo(pid.value)).lower() != exe.lower():
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                achadas.append((int(hwnd), buf.value))
            return True
        user32.EnumWindows(cada, 0)
        return achadas
    except (OSError, AttributeError, ValueError):
        return None


# ------------------------------------------------------------------------------------------------- utilidade
def esperar_ate(cond: Callable[[], bool], prazo_s: float, dormir: Callable[[float], None], passo_s: float = 0.1) -> bool:
    """Confere `cond` a cada `passo_s` até dar certo ou o prazo acabar (conta o tempo pelas esperas, então nos
    testes, com `dormir` falso, também termina). Toda ação das mãos termina numa conferência, nunca numa espera fixa."""
    passou = 0.0
    while True:
        if cond():
            return True
        if passou >= prazo_s:
            return False
        dormir(passo_s)
        passou += passo_s
