"""Player do Spotify do PC (05/12/2026), para o cartão "Tocando agora" do app.

Lê o título da janela do Spotify ("Artista - Música") e aperta a tecla de mídia do Windows. A tecla vai DIRETO pela
porta, sem pedido na fila do motor: pela fila o botão levaria segundos, e a tecla de mídia é inofensiva e desfazível
(é o mesmo que o teclado faz). Só as três teclas do player; "parar" e o resto ficam de fora.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, Optional

log = logging.getLogger("porta.player")

TECLAS_PLAYER = ("play_pause", "proxima", "anterior")
ESPERA_DEPOIS_S = 0.35   # o Spotify troca o título da janela logo depois da tecla


def _ler_titulos_real() -> Optional[list[str]]:
    from app.workers.tarefas_playlist import titulos_do_spotify
    return titulos_do_spotify()


def _apertar_real(qual: str) -> None:
    from app.maos import apertar_tecla_midia
    apertar_tecla_midia(qual)


class PlayerPC:
    def __init__(self, ler_titulos: Callable[[], Optional[list[str]]] = _ler_titulos_real,
                 apertar: Callable[[str], Any] = _apertar_real, esperar: Callable[[float], Any] = time.sleep):
        self.ler_titulos, self.apertar, self.esperar = ler_titulos, apertar, esperar

    def agora(self) -> dict[str, str]:
        from app.workers.tarefas_playlist import TITULOS_PARADO, TITULOS_SEM_JANELA, classificar_titulos
        try:
            titulos = self.ler_titulos()
        except Exception:  # noqa: BLE001 - sem win32, janela sumindo no meio: não sabe, não inventa
            log.warning("player: não consegui ler a janela do Spotify", exc_info=True)
            titulos = None
        vazio = {"estado": "desconhecido", "musica": "", "artista": ""}
        if titulos is None:
            return vazio
        if not titulos:
            return {**vazio, "estado": "fechado"}
        estado = classificar_titulos(titulos)
        if estado != "tocando":
            return {**vazio, "estado": estado}
        titulo = next(t.strip() for t in titulos if t.strip().lower() not in TITULOS_SEM_JANELA | TITULOS_PARADO)
        artista, traco, musica = titulo[:150].partition(" - ")
        if not traco:
            artista, musica = "", artista
        return {"estado": "tocando", "musica": musica.strip(), "artista": artista.strip()}

    def tecla(self, qual: str) -> dict[str, str]:
        if qual not in TECLAS_PLAYER:
            raise ValueError(f"tecla fora do player: {qual}")
        self.apertar(qual)
        self.esperar(ESPERA_DEPOIS_S)
        return self.agora()


__all__ = ["PlayerPC", "TECLAS_PLAYER"]
