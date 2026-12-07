"""Supervisor (Fase 7): liga o motor como processo filho e o religa se cair.

- Saída 0 (parada pedida: `main.py parar`, Ctrl+C) = não religa.
- Saída 2 (configuração inválida) = não adianta religar: para e avisa.
- Saída 3 (já existe outra cópia) = outra instância cuida: o supervisor sai.
- Saída 4 (religar: código novo aplicado pelo /programar) = religa na hora, sem aviso de queda.
- Qualquer outra saída (queda, erro) = religa com espera crescente (5 s, 10 s, ... até 5 min). Ficou
  estável por 10 minutos, a espera volta ao começo.
- Cada queda vai para o log e, se o Telegram estiver configurado, avisa o dono (sem segredo).
- O próprio supervisor também tem trava: duas cópias nunca religam o motor ao mesmo tempo.
- P-61: liga também a porta do motor (`main.py porta`, que o app usa) e a religa se cair. Porta já ligada por
  outro (vaga em uso, saída 3) = não briga: confere de novo em 1 min. Motor religado com código novo (saída 4)
  = religa a porta também, para ela conhecer as rotas novas. Supervisor encerrado = desliga a porta.
Origem: supervisor.py da v2 (laço que religa e avisa no Telegram).
"""
from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from app.config import Config, ler_env
from app.lifecycle import CODIGO_CONFIG, CODIGO_JA_RODANDO, CODIGO_RELIGAR, TravaInstancia
from app.utils.logger import configurar_logs

ENGINE = Path(__file__).resolve().parents[1]
ESTAVEL_S = 600
ESPERAS = (5, 10, 30, 60, 120, 300)

log = logging.getLogger("secretario.supervisor")


def arquivo_parar(cfg: Config) -> Path:
    return cfg.pasta_privada / "PARAR"


def comando_motor(config_arquivo: Optional[str]) -> list[str]:
    cmd = [sys.executable.replace("pythonw.exe", "python.exe"), str(ENGINE / "main.py")]
    if config_arquivo:
        cmd += ["--config", config_arquivo]
    return cmd + ["rodar"]


def comando_porta(config_arquivo: Optional[str]) -> list[str]:
    return comando_motor(config_arquivo)[:-1] + ["porta"]


PORTA_OCUPADA = 3  # saída de `main.py porta` quando a vaga já está em uso (outra porta ligada)
ESPERA_OCUPADA_S = 60


class VigiaPorta:
    """Mantém a porta do motor ligada ao lado do motor, num fio separado (não atrapalha o laço do motor)."""

    def __init__(self, cmd: list[str], iniciar: Callable[[list[str]], subprocess.Popen]):
        self.cmd = cmd
        self.iniciar = iniciar
        self._parar = threading.Event()
        self._religar = False
        self._proc: Optional[subprocess.Popen] = None
        self._trava = threading.Lock()
        self._fio: Optional[threading.Thread] = None
        self.ligacoes = 0

    def ligar(self) -> None:
        self._fio = threading.Thread(target=self._laco, name="vigia-porta", daemon=True)
        self._fio.start()

    def _laco(self) -> None:
        nivel = 0
        while not self._parar.is_set():
            inicio = time.monotonic()
            try:
                with self._trava:
                    if self._parar.is_set():
                        return
                    self._proc = self.iniciar(self.cmd)
                    self.ligacoes += 1
                codigo = self._proc.wait()
            except Exception as e:  # noqa: BLE001 - a porta nunca derruba o supervisor
                log.warning("porta do motor não ligou: %s", type(e).__name__)
                codigo = -1
            if self._parar.is_set():
                return
            if self._religar:
                self._religar = False
                nivel = 0
                continue
            if codigo == PORTA_OCUPADA:
                log.info("porta do motor já está ligada por outro; confiro de novo em %s s", ESPERA_OCUPADA_S)
                espera = ESPERA_OCUPADA_S
            else:
                nivel = 0 if time.monotonic() - inicio >= ESTAVEL_S else min(nivel + 1, len(ESPERAS) - 1)
                espera = ESPERAS[nivel]
                log.warning("porta do motor saiu (código %s); religo em %s s", codigo, espera)
            self._parar.wait(espera)

    def _encerrar_proc(self) -> None:
        proc = self._proc
        if proc is None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass

    def religar(self) -> None:
        """Código novo no motor: a porta também precisa recarregar."""
        with self._trava:
            self._religar = True
            self._encerrar_proc()

    def desligar(self, esperar_s: float = 15) -> None:
        self._parar.set()
        with self._trava:
            self._encerrar_proc()
        if self._fio is not None:
            self._fio.join(timeout=esperar_s)


def _avisar_dono(cfg: Config, texto: str) -> None:
    env = ler_env(cfg.env_path)
    token = env.get("TELEGRAM_TOKEN", "").strip()
    if not token:
        return
    try:
        from app.telegram.api import TelegramAPI, TelegramErro
        from app.telegram.vinculos import Dono
        dono = Dono(cfg.pasta_privada / "telegram", env.get("TELEGRAM_USER_ID"), time.time).id()
        if dono:
            TelegramAPI(token).send_message(dono, texto, silencioso=False)
    except Exception as e:  # noqa: BLE001 - aviso nunca derruba o supervisor
        log.warning("não consegui avisar no Telegram: %s", type(e).__name__)


def supervisionar(cfg: Config, config_arquivo: Optional[str] = None, max_reinicios: Optional[int] = None,
                  iniciar: Callable[[list[str]], subprocess.Popen] = None,
                  dormir: Callable[[float], None] = time.sleep,
                  avisar: Callable[[str], None] = None,
                  vigia_porta: Optional[VigiaPorta] = None) -> int:
    configurar_logs(cfg.pasta_logs, segredos=list(ler_env(cfg.env_path).values()))
    de_verdade = iniciar is None  # testes passam um `iniciar` falso: aí a porta só entra se vier `vigia_porta`
    sem_janela = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # início automático: nenhuma janela abre
    iniciar = iniciar or (lambda cmd: subprocess.Popen(cmd, cwd=str(ENGINE), creationflags=sem_janela,
                                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    avisar = avisar or (lambda t: _avisar_dono(cfg, t))
    if vigia_porta is None and de_verdade:
        vigia_porta = VigiaPorta(comando_porta(config_arquivo), iniciar)
    with TravaInstancia(cfg.pasta_travas / "supervisor.lock"):
        arquivo_parar(cfg).unlink(missing_ok=True)  # ligar de novo anula um "parar" antigo
        log.info("supervisor ligado")
        if vigia_porta is not None:
            vigia_porta.ligar()
        try:
            return _laco_motor(cfg, config_arquivo, max_reinicios, iniciar, dormir, avisar, vigia_porta)
        finally:
            if vigia_porta is not None:
                vigia_porta.desligar()


def _laco_motor(cfg, config_arquivo, max_reinicios, iniciar, dormir, avisar, vigia_porta) -> int:
    reinicios, nivel = 0, 0
    while True:
        inicio = time.monotonic()
        proc = iniciar(comando_motor(config_arquivo))
        try:
            codigo = proc.wait()
        except KeyboardInterrupt:
            arquivo_parar(cfg).write_text("ctrl+c", encoding="utf-8")
            try:
                codigo = proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                proc.kill()
                codigo = 0
            log.info("supervisor encerrado (Ctrl+C)")
            return 0
        durou = time.monotonic() - inicio
        if codigo == 0 or arquivo_parar(cfg).exists():
            log.info("motor parou a pedido (código %s); supervisor encerrado", codigo)
            return 0
        if codigo == CODIGO_JA_RODANDO:
            log.info("já existe um motor rodando; supervisor encerrado")
            return CODIGO_JA_RODANDO
        if codigo == CODIGO_RELIGAR:  # saiu de propósito para carregar código novo: religa já, sem aviso de queda
            log.info("motor saiu para religar com código novo; religando agora")
            if vigia_porta is not None:
                vigia_porta.religar()
            nivel = 0
            continue
        if codigo == CODIGO_CONFIG:
            log.error("configuração inválida: não religo")
            avisar("⚠️ O Secretário v3 parou: configuração inválida. Veja o log em ~/.orquestria/logs.")
            return CODIGO_CONFIG
        reinicios += 1
        nivel = 0 if durou >= ESTAVEL_S else min(nivel + 1, len(ESPERAS) - 1)
        espera = ESPERAS[nivel]
        log.error("motor caiu (código %s, após %.0f s). Religando em %s s (reinício %d).",
                  codigo, durou, espera, reinicios)
        avisar(f"⚠️ O Secretário v3 caiu (código {codigo}) e vou religar em {espera} s. "
               "Ao voltar, retomo o que ficou pela metade.")
        if max_reinicios is not None and reinicios > max_reinicios:
            return 1
        dormir(espera)
