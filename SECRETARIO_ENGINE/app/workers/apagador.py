"""Apagar e desinstalar no PC (decisão do usuário, 26/11/2026: "tá liberado apagar qualquer coisa, MAS precisa
ter um popup na tela do computador E um aviso no Telegram ... utilize somente a pasta principal").

Quem apaga é ESTE código, nunca o Claude direto (no modo PC ele continua sem rm/del/winget uninstall). O Claude
só diz o que quer apagar; aqui:
- junta tudo na pasta principal (se pediu a pasta e arquivos dentro dela, fica só a pasta);
- recusa o que está protegido (o próprio Windows, a raiz do disco, o motor, o Vault e o que o Secretário usa);
- pasta e arquivo vão para a LIXEIRA do Windows (dá para recuperar); aplicativo é desinstalado pelo winget;
- confere se sumiu mesmo;
- mostra uma janela na tela do PC e manda UM aviso no Telegram com a lista.
"""
from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from app.config import ENGINE_ROOT, PADRAO

log = logging.getLogger("secretario.apagador")

CASA = Path.home()
_PASTAS_RAIZ_PROTEGIDAS = [  # protegidas só elas mesmas (o que está DENTRO pode apagar)
    CASA, CASA / "Desktop", CASA / "Documents", CASA / "Downloads", CASA / "AppData", CASA / "AppData/Local",
    CASA / "AppData/Roaming", CASA / "Meu Drive", Path("C:/Users"), Path("C:/Program Files"),
    Path("C:/Program Files (x86)"), Path("C:/ProgramData"),
]
_PASTAS_INTEIRAS_PROTEGIDAS = [  # protegidas com tudo o que tem dentro
    Path("C:/Windows"), CASA / ".orquestria", CASA / ".claude", CASA / ".ssh",
    ENGINE_ROOT.parent,       # o OrquestrIA-v3 inteiro, achado pelo lugar deste arquivo (nunca digitado)
    Path(PADRAO["vault"]),    # o Vault do padrão; o da sua configuração entra por Apagador(protegidas=...)
]
APPS_PROTEGIDOS = ("claude", "python", "google drive", "powershell", "windows", "microsoft edge webview", "git",
                   "nvidia")
LIMITE_ITENS = 20


@dataclass
class Item:
    tipo: str   # pasta | arquivo | aplicativo
    alvo: str


def _resolver(alvo: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(alvo.strip().strip('"')))).resolve()


def _dentro(p: Path, base: Path) -> bool:
    try:
        p.relative_to(base.resolve())
        return True
    except ValueError:
        return False


def motivo_protegido(p: Path, extras: Iterable[Path] = ()) -> Optional[str]:
    """`extras`: pastas da configuração (Vault, pasta privada, repositório), protegidas com tudo dentro."""
    if p.parent == p:
        return "é a raiz do disco"
    for base in (*_PASTAS_INTEIRAS_PROTEGIDAS, *extras):
        if _dentro(p, base):
            return f"fica em {base} (protegido)"
    for base in _PASTAS_RAIZ_PROTEGIDAS:
        if p == base.resolve():
            return "é uma pasta principal do Windows (o que está dentro dela pode)"
    return None


def so_principais(itens: list[Item]) -> list[Item]:
    """Pasta e arquivos dentro dela: fica só a pasta. Repetidos saem."""
    caminhos = [(i, _resolver(i.alvo)) for i in itens if i.tipo in ("pasta", "arquivo")]
    apps = []
    for i in itens:
        if i.tipo == "aplicativo" and i.alvo.strip().lower() not in {a.alvo.strip().lower() for a in apps}:
            apps.append(Item("aplicativo", i.alvo.strip()))
    saida, vistos = [], []
    for i, p in sorted(caminhos, key=lambda x: len(x[1].parts)):
        if any(p == v or _dentro(p, v) for v in vistos):
            continue
        vistos.append(p)
        saida.append(Item(i.tipo, str(p)))
    return saida + apps


class Apagador:
    def __init__(self, avisar: Optional[Callable[[str], object]] = None, popup: bool = True,
                 rodar=subprocess.run, abrir=subprocess.Popen, protegidas: Iterable[Path] = ()):
        self.avisar = avisar   # o motor liga ao Telegram (enviar_ao_dono)
        self.popup = popup
        self.protegidas = tuple(Path(p) for p in protegidas if str(p))  # o motor passa as pastas da configuração
        self._rodar, self._abrir = rodar, abrir

    # ------------------------------------------------------------ ações
    def _lixeira(self, p: Path) -> None:
        metodo = "DeleteDirectory" if p.is_dir() else "DeleteFile"
        script = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
                  f"[Microsoft.VisualBasic.FileIO.FileSystem]::{metodo}($env:SECRETARIO_ALVO, "
                  "'OnlyErrorDialogs', 'SendToRecycleBin')")
        r = self._rodar(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                        text=True, timeout=300, env={**os.environ, "SECRETARIO_ALVO": str(p)})
        if r.returncode != 0:
            raise RuntimeError((r.stderr or "falhou").strip()[:200])

    def _winget_tem(self, nome: str) -> bool:
        r = self._rodar(["winget", "list", "--name", nome, "--exact", "--accept-source-agreements",
                         "--disable-interactivity"], capture_output=True, text=True, timeout=120)
        return r.returncode == 0 and nome.lower() in (r.stdout or "").lower()

    def _desinstalar(self, nome: str) -> None:
        if not self._winget_tem(nome):
            raise RuntimeError("não achei esse aplicativo instalado (use o nome exato de 'Aplicativos instalados')")
        r = self._rodar(["winget", "uninstall", "--name", nome, "--exact", "--silent", "--accept-source-agreements",
                         "--disable-interactivity"], capture_output=True, text=True, timeout=900)
        if self._winget_tem(nome):
            raise RuntimeError(f"o desinstalador não terminou ({(r.stdout or r.stderr or '').strip()[-150:]})")

    def mostrar_na_tela(self, texto: str, titulo: str = "Secretário v3: apaguei no PC") -> None:
        """Janela por cima de tudo, sem travar o motor (abre num processo à parte)."""
        if not self.popup:
            return
        script = ("Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.MessageBox]::Show("
                  "$env:SECRETARIO_POPUP, $env:SECRETARIO_TITULO, 'OK', 'Information', 'Button1', "
                  "'DefaultDesktopOnly') | Out-Null")
        try:
            self._abrir(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
                        env={**os.environ, "SECRETARIO_POPUP": texto, "SECRETARIO_TITULO": titulo})
        except OSError as e:
            log.warning("não consegui abrir a janela na tela: %s", e)

    # ------------------------------------------------------------ tudo junto
    def executar(self, itens: list[Item]) -> dict:
        feitos, recusados = [], []
        for item in so_principais(itens)[:LIMITE_ITENS]:
            if item.tipo == "aplicativo":
                nome = item.alvo
                if any(p in nome.lower() for p in APPS_PROTEGIDOS):
                    recusados.append(f"aplicativo {nome}: o Secretário depende dele")
                    continue
                try:
                    self._desinstalar(nome)
                    feitos.append(f"aplicativo {nome} (desinstalado)")
                except Exception as e:  # noqa: BLE001
                    recusados.append(f"aplicativo {nome}: {str(e)[:150]}")
                continue
            p = Path(item.alvo)
            motivo = motivo_protegido(p, self.protegidas)
            if motivo:
                recusados.append(f"{p}: {motivo}")
                continue
            if not p.exists():
                recusados.append(f"{p}: já não existia")
                continue
            try:
                self._lixeira(p)
                if p.exists():
                    raise RuntimeError("continua lá depois de apagar")
                feitos.append(f"{'pasta' if item.tipo == 'pasta' else 'arquivo'} {p}")
            except Exception as e:  # noqa: BLE001
                recusados.append(f"{p}: {str(e)[:150]}")
        if len(so_principais(itens)) > LIMITE_ITENS:
            recusados.append(f"mais de {LIMITE_ITENS} itens num pedido só: o resto ficou para outro pedido")
        if feitos or recusados:
            texto = self.texto_aviso(feitos, recusados)
            self.mostrar_na_tela(texto)
            if self.avisar is not None:
                try:
                    self.avisar("🗑️ " + texto)
                except Exception as e:  # noqa: BLE001
                    log.warning("não consegui avisar no Telegram: %s", e)
        return {"apagados": feitos, "nao_apagados": recusados}

    @staticmethod
    def texto_aviso(feitos: list[str], recusados: list[str]) -> str:
        partes = []
        if feitos:
            partes.append("Apaguei (pastas e arquivos foram para a Lixeira):\n" + "\n".join(f"• {f}" for f in feitos))
        if recusados:
            partes.append("Não apaguei:\n" + "\n".join(f"• {r}" for r in recusados))
        return "\n\n".join(partes)


__all__ = ["Apagador", "Item", "motivo_protegido", "so_principais"]
