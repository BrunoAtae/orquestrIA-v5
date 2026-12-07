"""Responder em áudio (Jarvis, parte 4, 26/11/2026). Tudo no PC, sem internet e sem instalar nada:

- Voz: a voz em português do próprio Windows ("Microsoft Maria Desktop"), pelo System.Speech (PowerShell).
- Formato do Telegram (OGG/Opus): convertido pelo PyAV, que já veio com o Whisper.
- Só fala quando VOCÊ mandou áudio. O texto continua indo junto; o áudio é um a mais.
- Antes de falar: tira emojis, links, marcações e números de pedido; corta textos longos.
"""
from __future__ import annotations

import logging
import re
import subprocess
import uuid
from pathlib import Path

log = logging.getLogger("secretario.voz")

LIMITE_FALA = 700  # caracteres; o resto fica só no texto


class FalaErro(Exception):
    pass


def texto_para_falar(texto: str) -> str:
    t = re.sub(r"https?://\S+", "", texto or "")
    t = re.sub(r"REQ-\d{8}-\d{4,}", "", t)
    t = re.sub(r"[*_`#>|•]", " ", t)
    t = "".join(c for c in t if c.isalnum() or c.isspace() or c in ".,;:!?()-/%$'\"")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\s*\n\s*", ". ", t).strip(" .")
    t = re.sub(r"(\.\s*){2,}", ". ", t)
    if len(t) > LIMITE_FALA:
        corte = t.rfind(". ", 0, LIMITE_FALA)
        t = t[:corte if corte > 200 else LIMITE_FALA].rstrip(" .,") + ". O resto está no texto."
    return t


def wav_para_ogg(wav: Path, ogg: Path) -> None:
    import av
    with av.open(str(wav)) as ent, av.open(str(ogg), "w", format="ogg") as sai:
        st = sai.add_stream("libopus", rate=48000)
        st.layout = "mono"
        rs = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for quadro in ent.decode(audio=0):
            for q in rs.resample(quadro):
                for pacote in st.encode(q):
                    sai.mux(pacote)
        for q in rs.resample(None):
            for pacote in st.encode(q):
                sai.mux(pacote)
        for pacote in st.encode(None):
            sai.mux(pacote)


class Falador:
    def __init__(self, pasta: Path, voz: str = "Microsoft Maria Desktop", velocidade: int = 1, timeout_s: float = 60):
        self.pasta, self.voz, self.velocidade, self.timeout_s = Path(pasta), voz, velocidade, timeout_s

    def falar(self, texto: str) -> Path:
        """Devolve o .ogg pronto para mandar. Quem chama apaga depois de enviar."""
        fala = texto_para_falar(texto)
        if len(fala) < 2:
            raise FalaErro("nada para falar")
        self.pasta.mkdir(parents=True, exist_ok=True)
        base = self.pasta / uuid.uuid4().hex
        txt, wav, ogg = base.with_suffix(".txt"), base.with_suffix(".wav"), base.with_suffix(".ogg")
        txt.write_text(fala, encoding="utf-8")  # o texto vai por arquivo: nada dele entra no comando
        script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"$s.SelectVoice('{self.voz}'); $s.Rate = {int(self.velocidade)}; "
                  f"$s.SetOutputToWaveFile('{wav}'); "
                  f"$s.Speak([IO.File]::ReadAllText('{txt}', [Text.Encoding]::UTF8)); $s.Dispose()")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                               capture_output=True, text=True, timeout=self.timeout_s)
            if r.returncode != 0 or not wav.exists():
                raise FalaErro(f"a voz do Windows falhou: {(r.stderr or '').strip()[:200]}")
            wav_para_ogg(wav, ogg)
            return ogg
        except subprocess.TimeoutExpired:
            raise FalaErro("a voz do Windows demorou demais") from None
        finally:
            txt.unlink(missing_ok=True)
            wav.unlink(missing_ok=True)


__all__ = ["Falador", "FalaErro", "texto_para_falar"]
