"""Abrir jogo da Riot (28/11/2026, pedido do usuário: "liga o TFT" e "ensine a clicar em Jogar").

Por que existe: a Riot desligou a abertura automática por comando (sinal `autoLaunch.disabled` no registro do
Riot Client). O comando `--launch-product` só leva o Riot Client à página do jogo; falta apertar "Jogar".

Como faz (sem IA, sem senha, sem chave):
1. Se o jogo já está aberto, só avisa.
2. Abre o Riot Client na página do jogo.
3. Acha o botão "Jogar" pela acessibilidade do Windows (UI Automation, a mesma dos leitores de tela) e o aperta.
   É o mesmo que você clicar; o mouse não se mexe.
4. Só conclui quando o processo do jogo aparece (prova). Sem botão (tela de login), diz o que falta.
5. Se no lugar de Jogar aparecer Atualizar/Instalar/Retomar, aperta (pedido do usuário, 28/11/2026: "faça o que
   estiver no botão PARA abrir o jogo"), responde na hora, e um vigia aperta Jogar quando terminar e avisa.
   Motivo do vigia: atualizar leva minutos, e o motor faz um pedido por vez; ele não pode ficar parado esperando.

A lista de jogos e a de botões são fechadas: nada da mensagem entra no comando.
"""
from __future__ import annotations

import base64
import json
import logging
import subprocess
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest

log = logging.getLogger("secretario.jogos")

RIOT = r"C:\Riot Games\Riot Client\RiotClientServices.exe"


@dataclass(frozen=True)
class Jogo:
    produto: str                # nome do jogo para a Riot (pasta C:/ProgramData/Riot Games/Metadata)
    nome: str                   # como aparece para você
    processos: tuple[str, ...]  # nomes do processo do jogo (a prova de que abriu). O anti-cheat esconde o caminho


JOGOS = {
    "tft": Jogo("teamfighttactics", "TFT (Teamfight Tactics)", ("TFTClient", "TFTClient-Win64-Shipping")),
    "lol": Jogo("league_of_legends", "League of Legends", ("LeagueClient", "LeagueClientUx", "League of Legends")),
    "valorant": Jogo("valorant", "VALORANT", ("VALORANT", "VALORANT-Win64-Shipping")),
    "runeterra": Jogo("bacon", "Legends of Runeterra", ("LoR", "Legends of Runeterra")),  # "bacon" para a Riot
    # o jogo de luta ("lion" para a Riot). Nome do processo ainda não conferido: confirmar depois de instalar
    "2xko": Jogo("lion", "2XKO (jogo de luta)", ("2XKO", "2XKO-Win64-Shipping")),
}
APELIDOS = {"tft": "tft", "teamfight": "tft", "teamfight tactics": "tft", "teamfighttactics": "tft",
            "lol": "lol", "league": "lol", "league of legends": "lol", "liga": "lol",
            "valorant": "valorant", "valo": "valorant", "val": "valorant",
            "runeterra": "runeterra", "lor": "runeterra", "legends of runeterra": "runeterra",
            "2xko": "2xko", "luta": "2xko", "jogo de luta": "2xko", "o de luta": "2xko"}

JOGAR = ("Jogar", "Play")
PREPARAR = ("Atualizar", "Update", "Instalar", "Install", "Retomar", "Resume")  # o que vem antes de Jogar
EM_ANDAMENTO = ("Pausar", "Pause")  # o Riot já está baixando: não aperta nada, só vigia (rótulo ainda não visto ao vivo)


def texto_para_o_pc() -> str:
    """O trecho do texto do agente do PC sobre a Riot, montado daqui (um lugar só para o caminho e a lista)."""
    nomes = ", ".join(f"{j.nome} = {j.produto}" for j in JOGOS.values())
    primeiro, *outros = JOGOS
    riot = PureWindowsPath(RIOT).as_posix()  # barra normal, como antes: o comando passa pelo Bash e pelo porteiro
    return (f"Jogos da Riot abrem pelo {riot} com --launch-product=<jogo> --launch-patchline=live, e o nome do jogo "
            f"é o da pasta C:/ProgramData/Riot Games/Metadata ({nomes}). A Riot desligou a abertura automática: o comando só abre o Riot Client na página do jogo. Não tente "
            "outros jeitos; diga no resumo que o Riot está aberto na página do jogo e que, da próxima vez, o comando "
            f"/jogo {primeiro} (ou {', '.join(outros)}) abre o jogo e aperta Jogar sozinho, e também instala ou "
            "atualiza antes, se precisar.")


def qual_jogo(texto: str) -> Optional[str]:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii").lower()
    t = " ".join(t.replace("o jogo", " ").split()).strip(" .!?")
    return APELIDOS.get(t)


# Um script só, com os valores fixos das listas (nunca texto da mensagem). Devolve uma linha JSON.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$riot = '__RIOT__'; $produto = '__PRODUTO__'; $processos = @(__PROCESSOS__)
$jogar = @(__JOGAR__); $preparar = @(__PREPARAR__); $pararAoPreparar = $__PARAR_AO_PREPARAR__
function Rodando { @(Get-Process -Name $processos -ErrorAction SilentlyContinue).Count -gt 0 }
$saida = @{ ja_aberto = $false; clicou = $false; preparou = ''; confirmou = ''; abriu = $false; botoes = @(); erro = '' }
$cliquesPreparar = 0; $jaApertado = ''; $fimConfirmar = Get-Date
try {
  if (Rodando) { $saida.ja_aberto = $true; $saida.abriu = $true; ConvertTo-Json $saida -Compress; exit 0 }
  if (-not (Test-Path -LiteralPath $riot)) { $saida.erro = 'riot_nao_instalado'; ConvertTo-Json $saida -Compress; exit 0 }
  Start-Process -FilePath $riot -ArgumentList "--launch-product=$produto", '--launch-patchline=live'
  Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
  $A = [System.Windows.Automation.AutomationElement]
  $fim = (Get-Date).AddSeconds(__ESPERA_BOTAO__)
  while (-not $saida.clicou -and (Get-Date) -lt $fim) {
    Start-Sleep -Milliseconds 1500
    if (Rodando) { break }  # abriu por outro caminho (você clicou, ou já estava indo)
    foreach ($p in @(Get-Process -Name 'Riot Client' -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 })) {
      $jan = $A::FromHandle($p.MainWindowHandle)
      if (-not $jan) { continue }
      $r = $jan.Current.BoundingRectangle
      $cond = New-Object System.Windows.Automation.PropertyCondition($A::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
      $vistos = @(); $bJogar = $null; $bPreparar = $null
      foreach ($b in $jan.FindAll([System.Windows.Automation.TreeScope]::Descendants, $cond)) {
        $c = $b.Current
        $nome = "$($c.Name)".Trim()
        if ($nome) { $vistos += $nome }
        if ($c.IsOffscreen -or -not $c.IsEnabled) { continue }
        $br = $c.BoundingRectangle
        if ($br.Top -lt $r.Top -or $br.Bottom -gt $r.Bottom -or $br.Left -lt $r.Left -or $br.Right -gt $r.Right) { continue }
        if (-not $bJogar -and $jogar -contains $nome) { $bJogar = $b }
        elseif ($preparar -contains $nome -and "$br" -ne $jaApertado) { $bPreparar = $b }  # o último: janela de confirmar vem por cima
      }
      if ($vistos.Count) { $saida.botoes = @($vistos | Select-Object -Unique -First 40) }
      if ($bJogar) {  # Jogar sempre vem primeiro
        $bJogar.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        $saida.clicou = $true; break
      }
      # Atualizar/Instalar/Retomar: no máximo 2 por rodada, e o 2º só se for OUTRO botão (a janela "Local da
      # instalação" traz um Instalar de confirmar). O mesmo botão nunca é apertado duas vezes (pausaria).
      if ($bPreparar -and $cliquesPreparar -lt 2) {
        $nomeP = "$($bPreparar.Current.Name)".Trim()
        $jaApertado = "$($bPreparar.Current.BoundingRectangle)"
        $bPreparar.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        $cliquesPreparar += 1
        if ($cliquesPreparar -eq 1) { $saida.preparou = $nomeP; $fimConfirmar = (Get-Date).AddSeconds(12) }
        else { $saida.confirmou = $nomeP }
      }
    }
    if ($pararAoPreparar -and $saida.preparou -and ($saida.confirmou -or (Get-Date) -gt $fimConfirmar)) { break }
  }
  if ($saida.clicou) {
    $fim = (Get-Date).AddSeconds(__ESPERA_JOGO__)
    while (-not (Rodando) -and (Get-Date) -lt $fim) { Start-Sleep -Seconds 2 }
  }
  $saida.abriu = Rodando
} catch { $saida.erro = $_.Exception.Message }
ConvertTo-Json $saida -Compress
"""


def _lista_ps(nomes) -> str:
    return ", ".join(f"'{n}'" for n in nomes)


def montar_script(jogo: Jogo, espera_botao_s: int = 60, espera_jogo_s: int = 90,
                  parar_ao_preparar: bool = True) -> str:
    for v in (RIOT, jogo.produto, *jogo.processos, *JOGAR, *PREPARAR):
        if "'" in v:  # os valores são fixos; isto só protege contra um erro de digitação nas listas
            raise ValueError("valor com aspas na lista de jogos")
    return (SCRIPT.replace("__RIOT__", RIOT).replace("__PRODUTO__", jogo.produto)
            .replace("__PROCESSOS__", _lista_ps(jogo.processos)).replace("__JOGAR__", _lista_ps(JOGAR))
            .replace("__PREPARAR__", _lista_ps(PREPARAR))
            .replace("__PARAR_AO_PREPARAR__", "true" if parar_ao_preparar else "false")
            .replace("__ESPERA_BOTAO__", str(int(espera_botao_s))).replace("__ESPERA_JOGO__", str(int(espera_jogo_s))))


def rodar_powershell(script: str, timeout_s: float) -> dict:
    cod = base64.b64encode(script.encode("utf-16-le")).decode()
    sem_janela = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-EncodedCommand", cod], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout_s, creationflags=sem_janela)
    linhas = [x for x in (r.stdout or "").strip().splitlines() if x.strip().startswith("{")]
    if not linhas:
        return {"erro": (r.stderr or r.stdout or f"código {r.returncode}").strip()[:300]}
    return json.loads(linhas[-1])


class JogoNaoAbriu(Exception):
    codigo = "jogo_nao_abriu"


class PayloadJogo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    jogo: str = Field(min_length=2, max_length=20)


def _mensagem(jogo: Jogo, r: dict) -> str:
    if r.get("ja_aberto"):
        return f"🎮 O {jogo.nome} já está aberto."
    if r.get("abriu") and r.get("clicou"):
        return f"🎮 Abri o {jogo.nome}: apertei Jogar no Riot Client e o jogo já está rodando."
    if r.get("abriu"):
        return f"🎮 O {jogo.nome} está aberto."
    if r.get("erro") == "riot_nao_instalado":
        return "🎮 Não achei o Riot Client em C:/Riot Games. Ele está instalado em outro lugar?"
    if r.get("clicou"):
        return (f"🎮 Apertei Jogar no Riot Client, mas o {jogo.nome} não apareceu em 90 segundos. "
                "Olhe a janela do Riot.")
    extra = f" Erro: {r['erro'][:200]}" if r.get("erro") else ""
    return (f"🎮 Abri o Riot Client na página do {jogo.nome}, mas não achei o botão Jogar nem Atualizar. Se ele "
            f"pedir login, entre com a sua conta (eu não mexo em senhas) e clique em Jogar.{extra}")


Avisar = Callable[[str, str], None]  # (request_id, texto): o motor manda no Telegram e anota na conversa


class TarefaAbrirJogo:
    def __init__(self, rodar: Callable[[str, float], dict] = rodar_powershell,
                 espera_botao_s: int = 60, espera_jogo_s: int = 90, vigia_max_s: float = 3 * 3600,
                 vigia_volta_s: int = 600, iniciar: Optional[Callable[[Callable[[], None]], None]] = None):
        self.rodar, self.espera_botao_s, self.espera_jogo_s = rodar, espera_botao_s, espera_jogo_s
        self.vigia_max_s, self.vigia_volta_s = vigia_max_s, vigia_volta_s
        self.avisar: Optional[Avisar] = None          # ligado no motor, quando o Telegram existe
        self.parar: Optional[threading.Event] = None  # o motor desligando para o vigia
        self.iniciar = iniciar or (lambda f: threading.Thread(target=f, name="vigia-jogo", daemon=True).start())
        self._vigias: set[str] = set()
        self._trava = threading.Lock()

    def _rodar(self, jogo: Jogo, espera_botao_s: int, parar_ao_preparar: bool) -> dict:
        script = montar_script(jogo, espera_botao_s, self.espera_jogo_s, parar_ao_preparar)
        try:  # refazer é seguro: se o jogo já abriu, o script só confere e avisa
            r = self.rodar(script, espera_botao_s + self.espera_jogo_s + 60)
        except subprocess.TimeoutExpired:
            r = {"erro": "demorou demais"}
        return {k: r.get(k) for k in ("ja_aberto", "clicou", "preparou", "confirmou", "abriu", "botoes", "erro")}

    def executar(self, req: TaskRequest, ctx) -> dict[str, Any]:
        p = PayloadJogo.model_validate(req.payload or {})
        if p.jogo not in JOGOS:
            raise ValueError(f"jogo fora da lista: {p.jogo}")
        jogo = JOGOS[p.jogo]
        r = self._rodar(jogo, self.espera_botao_s, parar_ao_preparar=True)
        log.info("abrir jogo %s: %s", p.jogo, {k: v for k, v in r.items() if k != "botoes"})
        if r.get("abriu"):
            return {"message": _mensagem(jogo, r), "jogo": p.jogo, **r}
        if r.get("preparou"):
            botao = r["preparou"] + (f"' e depois '{r['confirmou']}" if r.get("confirmou") else "")
            if self.avisar is None:
                msg = (f"🎮 O {jogo.nome} precisava de '{botao}': apertei. Quando terminar, clique em Jogar "
                       "(sem o Telegram ligado eu não consigo te avisar).")
            else:
                self._ligar_vigia(p.jogo, req.request_id)
                horas = round(self.vigia_max_s / 3600)
                msg = (f"🎮 O {jogo.nome} precisava de '{botao}': apertei, e o Riot está fazendo isso agora. "
                       f"Quando terminar, eu aperto Jogar sozinho e te aviso aqui (fico de olho por até {horas} h).")
            return {"message": msg, "jogo": p.jogo, **r}
        visto = next((b for b in r.get("botoes") or [] if b in EM_ANDAMENTO), "")
        if self.avisar is not None and visto:
            self._ligar_vigia(p.jogo, req.request_id)  # já está baixando (ex.: pedido de novo depois de religar)
            return {"message": f"🎮 O Riot já está instalando ou atualizando o {jogo.nome}. Quando terminar, eu "
                               "aperto Jogar sozinho e te aviso aqui.", "jogo": p.jogo, **r, "em_andamento": visto}
        raise JogoNaoAbriu(_mensagem(jogo, r))  # sem prova, não é concluído: vai a frase do que falta

    def verificar(self, req, resultado, ctx) -> Evidence:
        """Prova, uma de três: o processo do jogo rodando; o botão Atualizar/Instalar apertado por mim; ou o botão
        Pausar visto na janela do Riot (ele já estava baixando). Nos dois últimos, o vigia segue e aperta Jogar."""
        if resultado.get("abriu"):
            ok, metodo = True, "processo_do_jogo_rodando"
        elif resultado.get("preparou"):
            ok, metodo = True, "atualizacao_iniciada"
        elif resultado.get("em_andamento") in EM_ANDAMENTO:
            ok, metodo = True, "atualizacao_em_andamento_vista"
        else:
            ok, metodo = False, "sem_prova"
        return Evidence(verified=ok, verification_method=metodo,
                        details={k: resultado.get(k) for k in ("jogo", "ja_aberto", "clicou", "preparou",
                                                               "em_andamento", "abriu", "erro")})

    # ---------------------------------------------------------------- vigia: espera Atualizar/Instalar terminar
    def _ligar_vigia(self, chave: str, rid: str) -> None:
        with self._trava:
            if chave in self._vigias:  # já tem um de olho neste jogo
                return
            self._vigias.add(chave)
        self.iniciar(lambda: self._vigiar(chave, rid))

    def _vigiar(self, chave: str, rid: str) -> None:
        jogo = JOGOS[chave]
        fim = time.monotonic() + self.vigia_max_s
        try:
            while time.monotonic() < fim:
                if self.parar is not None and self.parar.is_set():
                    log.info("vigia do %s parou: o motor está desligando", chave)
                    return
                r = self._rodar(jogo, self.vigia_volta_s, parar_ao_preparar=False)
                log.info("vigia do %s: %s", chave, {k: v for k, v in r.items() if k != "botoes"})
                if r.get("abriu"):
                    self._avisar(rid, f"🎮 Pronto: terminou de preparar, apertei Jogar e o {jogo.nome} está aberto."
                                 if r.get("clicou") else f"🎮 O {jogo.nome} está aberto.")
                    return
                if r.get("erro") == "riot_nao_instalado":
                    self._avisar(rid, _mensagem(jogo, r))
                    return
            self._avisar(rid, f"🎮 Fiquei {round(self.vigia_max_s / 3600)} h de olho e o botão Jogar do "
                         f"{jogo.nome} não apareceu. Olhe a janela do Riot quando puder.")
        except Exception:  # noqa: BLE001 - o vigia nunca derruba o motor
            log.exception("vigia do %s quebrou", chave)
        finally:
            with self._trava:
                self._vigias.discard(chave)

    def _avisar(self, rid: str, texto: str) -> None:
        if self.avisar is not None:
            try:
                self.avisar(rid, texto)
            except Exception:  # noqa: BLE001
                log.exception("vigia: não consegui avisar")


__all__ = ["TarefaAbrirJogo", "JOGOS", "qual_jogo", "montar_script"]
