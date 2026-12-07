"""Serviço do Telegram: lê o bot numa linha de execução separada e avisa a partir do laço principal.

- Leitura (getUpdates com espera longa): cada atualização vai para a Recepção; o offset é gravado
  DEPOIS de tratar (queda no meio = a mesma mensagem chega de novo, e a idempotência segura).
- Erro de programação ao tratar uma atualização não derruba o serviço: vai para o log e segue
  (senão a mesma mensagem derrubaria o bot para sempre).
- 409 "Conflict": outro programa (ex.: o secretário da v2) está lendo o MESMO bot. Avisa no log e
  espera; não briga.
Origem: canal_telegram.py da v2 (polling com bootstrap_retries=-1).
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from app.core.permissions import Aprovacoes
from app.core.router import Roteador
from app.core.state_manager import Estado
from app.telegram.api import API, TelegramErro
from app.telegram.avisos import Avisador
from app.telegram.callbacks import Botoes
from app.telegram.handlers import Recepcao
from app.telegram.vinculos import Dono, Offset, Vinculos

log = logging.getLogger("secretario.telegram")


class ServicoTelegram:
    def __init__(self, api: API, estado: Estado, aprovacoes: Aprovacoes, roteador: Roteador,
                 pasta_privada: Path, id_dono_env: Optional[str], relogio: Callable[[], datetime],
                 parar: threading.Event, espera_longa_s: int = 25, transcritor=None, falador=None):
        pasta_tg = Path(pasta_privada) / "telegram"
        self.api = api
        self.parar = parar
        self.espera_longa_s = espera_longa_s
        self.dono = Dono(pasta_tg, id_dono_env, relogio)
        self.vinculos = Vinculos(estado.raiz)
        self.offset = Offset(pasta_tg)
        self._marca_menu = pasta_tg / "menu_v1"
        botoes = Botoes(api, estado, aprovacoes, relogio)
        self.recepcao = Recepcao(api, estado, roteador, self.dono, self.vinculos, botoes, relogio,
                                 transcritor=transcritor, pasta_voz=Path(pasta_privada) / "trabalho" / "voz",
                                 falador=falador, pasta_anexos=Path(pasta_privada) / "trabalho" / "anexos")
        self.avisador = Avisador(api, estado, aprovacoes, self.dono, self.vinculos, falador=falador)
        self._linha: Optional[threading.Thread] = None
        self.ultimo_erro: Optional[str] = None

    # ---- leitura
    def ler_uma_vez(self, espera_s: Optional[int] = None) -> int:
        """Busca e trata um lote de atualizações. Devolve quantas tratou."""
        lote = self.api.get_updates(self.offset.ler(), timeout=self.espera_longa_s if espera_s is None else espera_s)
        for u in lote:
            try:
                self.recepcao.tratar(u)
            except Exception:  # noqa: BLE001 - nunca deixar uma mensagem derrubar o bot
                log.exception("erro tratando a atualização %s", u.get("update_id"))
            finally:
                if "update_id" in u:
                    self.offset.gravar(int(u["update_id"]) + 1)
        return len(lote)

    def _laco(self) -> None:
        espera = 5.0
        while not self.parar.is_set():
            try:
                self.ler_uma_vez()
                espera = 5.0
                self.ultimo_erro = None
            except TelegramErro as e:
                self.ultimo_erro = str(e)
                if e.codigo == 409:
                    log.error("Outro programa está lendo este mesmo bot (provavelmente o secretário da v2). "
                              "Use um bot só para a v3 ou desligue o outro. Tento de novo em 60 s.")
                    espera = 60.0
                elif e.codigo == 401:
                    log.error("O Telegram recusou o token (401). Confira o TELEGRAM_TOKEN no .env.")
                    espera = 300.0
                else:
                    log.warning("leitura do Telegram falhou (%s). Tento de novo em %.0f s.", e, espera)
                self.parar.wait(espera)
                espera = min(espera * 2, 300.0)
            except Exception:  # noqa: BLE001
                log.exception("erro inesperado lendo o Telegram")
                self.parar.wait(espera)

    @staticmethod
    def _aquecer_voz(voz) -> None:
        try:
            voz._garantir_modelo()
            log.info("voz pronta (%s)", voz.dispositivo_usado)
        except Exception:  # noqa: BLE001 - sem voz, o resto segue
            log.exception("não consegui carregar o modelo de voz")

    def mandar_menu_uma_vez(self) -> bool:
        """Coloca o menu de botões no Telegram do dono, só na primeira vez (marca em telegram/menu_v1)."""
        dono = self.dono.id()
        if dono is None or self._marca_menu.exists():
            return False
        try:
            self.api.mostrar_menu(dono, "Agora tem botões aqui embaixo, sem precisar de barra. Também dá para "
                                        "escrever normal ou mandar áudio. Mande /ajuda para ver o que "
                                        "está ligado.", self.recepcao.roteador.menu())
        except TelegramErro as e:
            log.warning("não consegui mandar o menu: %s", e)
            return False
        self._marca_menu.parent.mkdir(parents=True, exist_ok=True)
        self._marca_menu.write_text("ok", encoding="utf-8")
        return True

    def iniciar(self) -> None:
        self.mandar_menu_uma_vez()
        voz = self.recepcao.transcritor
        if voz is not None and hasattr(voz, "_garantir_modelo"):  # Whisper pronto antes do 1º áudio
            threading.Thread(target=self._aquecer_voz, args=(voz,), name="voz-aquecer", daemon=True).start()
        if self._linha is None:
            self._linha = threading.Thread(target=self._laco, name="telegram-leitura", daemon=True)
            self._linha.start()

    # ---- do laço principal
    def avisar(self) -> int:
        try:
            return self.avisador.verificar()
        except Exception:  # noqa: BLE001 - aviso nunca derruba o motor
            log.exception("erro no avisador do Telegram")
            return 0

    def enviar_ao_dono(self, texto: str, silencioso: bool = True) -> bool:
        dono = self.dono.id()
        if dono is None:
            return False
        try:
            self.api.send_message(dono, texto, silencioso=silencioso)
            return True
        except TelegramErro as e:
            log.warning("não consegui avisar o dono: %s", e)
            return False
