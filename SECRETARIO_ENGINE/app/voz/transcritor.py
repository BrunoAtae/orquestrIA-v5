"""Voz: transcrição do áudio do Telegram (OGG/Opus) com faster-whisper.

Tenta a placa de vídeo (cuda, int8); se falhar (DLL ausente, por exemplo), cai para a CPU e anota o
motivo. Sem ffmpeg: o PyAV decodifica o OGG. O modelo carrega uma vez, na primeira mensagem de voz.
Origem: voz.py da v2 (mesma lógica; só mudou o lugar das DLLs, agora o venv da v3).
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
import warnings
from pathlib import Path
from typing import Any, Optional

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
warnings.filterwarnings("ignore", message=".*(HF_TOKEN|unauthenticated requests).*")

log = logging.getLogger("secretario.voz")


class VozErro(Exception):
    """Erro de voz: mensagem em português, para o usuário."""


_lock_dlls = threading.Lock()
_dlls_registradas: Optional[list[str]] = None


def preparar_dlls_cuda() -> list[str]:
    """Registra as DLLs CUDA dos pacotes pip nvidia-* do venv (Windows). Idempotente."""
    global _dlls_registradas
    with _lock_dlls:
        if _dlls_registradas is not None:
            return list(_dlls_registradas)
        pastas: list[str] = []
        base = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
        if sys.platform == "win32" and hasattr(os, "add_dll_directory") and base.is_dir():
            for bin_ in sorted(base.glob("*/bin")):
                try:
                    os.add_dll_directory(str(bin_))
                    pastas.append(str(bin_))
                except OSError as e:
                    log.warning("não consegui registrar a pasta de DLL %s: %s", bin_, e)
            if pastas:
                os.environ["PATH"] = os.pathsep.join(pastas + [os.environ.get("PATH", "")])
        _dlls_registradas = pastas
        return list(pastas)


class Transcritor:
    """Carrega o modelo uma vez (na primeira transcrição) e transcreve. Seguro em linhas de execução."""

    def __init__(self, modelo: str = "small", dispositivo: str = "auto", compute_type: str = "int8",
                 idioma: str = "pt"):
        if dispositivo not in ("auto", "cuda", "cpu"):
            raise VozErro(f"Dispositivo de voz inválido: {dispositivo!r} (use auto, cuda ou cpu).")
        self.modelo = modelo
        self.dispositivo = dispositivo
        self.compute_type = compute_type
        self.idioma = idioma
        self.dispositivo_usado: Optional[str] = None
        self.ultimo_tempo_s: Optional[float] = None
        self.motivo_queda: Optional[str] = None
        self._modelo_obj: Any = None
        self._lock = threading.Lock()

    def _criar(self, device: str) -> Any:
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError("faster-whisper não está instalado") from e
        return WhisperModel(self.modelo, device=device, compute_type=self.compute_type)

    def _criar_cpu(self) -> None:
        try:
            self._modelo_obj = self._criar("cpu")
        except Exception as e:
            log.exception("falha ao carregar o modelo de voz em CPU")
            raise VozErro("Não consegui carregar o modelo de voz.") from e
        self.dispositivo_usado = "cpu"

    def _cair_para_cpu(self, erro: Exception, etapa: str) -> None:
        self.motivo_queda = f"{type(erro).__name__}: {erro}"
        log.warning("placa de vídeo indisponível (%s); usando CPU. Motivo: %s", etapa, self.motivo_queda)
        self._modelo_obj = None
        self._criar_cpu()

    def _garantir_modelo(self) -> None:
        if self._modelo_obj is not None:
            return
        with self._lock:
            if self._modelo_obj is not None:
                return
            if self.dispositivo == "cpu":
                self._criar_cpu()
                return
            try:
                preparar_dlls_cuda()
                self._modelo_obj = self._criar("cuda")
                self.dispositivo_usado = "cuda"
            except Exception as e:  # noqa: BLE001
                self._cair_para_cpu(e, "ao carregar")

    def _executar(self, caminho: Path) -> str:
        self._garantir_modelo()
        inicio = time.perf_counter()
        segmentos, _info = self._modelo_obj.transcribe(str(caminho), language=self.idioma, beam_size=5, vad_filter=True)
        texto = " ".join(s.text.strip() for s in segmentos if s.text.strip()).strip()
        self.ultimo_tempo_s = time.perf_counter() - inicio
        return texto

    def _erro_audio(self, erro: Exception, caminho: Path) -> VozErro:
        log.error("falha ao transcrever %s: %s: %s", caminho, type(erro).__name__, erro)
        if type(erro).__module__.startswith("av"):
            return VozErro("Não consegui abrir o áudio.")
        return VozErro("Não consegui transcrever o áudio.")

    def transcrever(self, caminho: str | Path) -> str:
        """Texto do áudio ('' se não houver fala). Levanta VozErro em falha."""
        caminho = Path(caminho)
        if not caminho.is_file() or caminho.stat().st_size == 0:
            raise VozErro("Não achei o arquivo de áudio.")
        try:
            return self._executar(caminho)
        except VozErro:
            raise
        except Exception as e:  # noqa: BLE001
            if self.dispositivo_usado != "cuda":
                raise self._erro_audio(e, caminho) from e
            with self._lock:  # a DLL da placa só acusa na hora de transcrever: refaz na CPU
                if self.dispositivo_usado == "cuda":
                    self._cair_para_cpu(e, "na transcrição")
        try:
            return self._executar(caminho)
        except Exception as e2:  # noqa: BLE001
            raise self._erro_audio(e2, caminho) from e2


class TranscritorFalso:
    """Para os testes: não carrega modelo nem abre áudio."""

    def __init__(self, texto: str = "", erro: Optional[str] = None):
        self.texto = texto
        self.erro = erro
        self.chamadas: list[str] = []

    def transcrever(self, caminho: str | Path) -> str:
        self.chamadas.append(str(caminho))
        if self.erro:
            raise VozErro(self.erro)
        return self.texto.strip()


__all__ = ["Transcritor", "TranscritorFalso", "VozErro", "preparar_dlls_cuda"]
