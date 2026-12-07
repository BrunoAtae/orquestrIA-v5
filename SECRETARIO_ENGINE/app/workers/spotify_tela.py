"""Clicar no play de uma playlist do Spotify pela acessibilidade do Windows (pedido do usuário, 02/12/2026:
"o bot não consegue abrir meu spotify e clicar no play?").

O Spotify do PC expõe os botões da tela ao Windows (UI Automation), cada um com nome: "Tocar Esquenta Sertanejo",
"Pausar ...". O motor acha o botão pelo NOME e manda o clique (Invoke), sem mexer no mouse e sem ver a tela.
Medido ao vivo em 02/12/2026: listar os botões ~0,3 s; achar um botão pelo nome ~0,05 s; do clique até o título
da janela virar a música ~1,5 s no total.

- Só vale como playlist o "Tocar <nome>" cujo <nome> tem uma linha "<nome> Playlist • <dono>" (a lista da
  Sua Biblioteca, na lateral). Os outros "Tocar ..." da tela são músicas soltas e são ignorados.
- Se a playlist já está tocando, o botão dela vira "Pausar <nome>": aí NÃO clica (pausaria).
- A acessibilidade do Spotify só liga quando alguém pergunta: a primeira leitura pode vir vazia (quem chama tenta de
  novo). Com o Spotify escondido na bandeja a lista também vem vazia: quem chama abre o Spotify antes.
- Nomes lidos da tela são dados de terceiros: servem só para comparar e mostrar, nunca viram ordem.
- Usa o pacote `uiautomation` (importado só aqui, na hora de usar: nos testes nada disto roda).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from app.maos import janelas_do_processo

log = logging.getLogger("secretario.playlist")

PROCESSO_SPOTIFY = "Spotify.exe"
PREFIXO_TOCAR = "Tocar "
PREFIXO_PAUSAR = "Pausar "
MARCA_PLAYLIST = "Playlist"
_TREE_SCOPE_DESCENDENTES = 4


def janelas_do_spotify() -> Optional[list[tuple[int, str]]]:
    """(hwnd, título) das janelas PRINCIPAIS do Spotify (classe Chrome_WidgetWin*, com título), pelas mãos comuns
    (`app/maos`). [] = o Spotify não está aberto; None = falhou."""
    return janelas_do_processo(PROCESSO_SPOTIFY, classe="Chrome_WidgetWin")


@dataclass
class Biblioteca:
    """O que a tela mostra agora: playlists com botão "Tocar" e as que estão tocando (botão "Pausar")."""
    paradas: list[str] = field(default_factory=list)
    tocando: list[str] = field(default_factory=list)

    @property
    def todas(self) -> list[str]:
        return self.paradas + [n for n in self.tocando if n not in self.paradas]


def ler_biblioteca(nomes_dos_botoes: list[str]) -> Biblioteca:
    """Nomes dos botões da janela -> playlists da Sua Biblioteca. Um "Tocar X"/"Pausar X" só conta se existir a linha
    "X Playlist • dono" (ou "X Fixado Playlist • ..."): assim as músicas soltas da tela ficam de fora."""
    linhas = [n for n in nomes_dos_botoes if MARCA_PLAYLIST in n]

    def e_playlist(x: str) -> bool:
        return bool(x.strip()) and any(l.startswith(x) and MARCA_PLAYLIST in l[len(x):] for l in linhas)

    def com(prefixo: str) -> list[str]:
        vistos: list[str] = []
        for n in nomes_dos_botoes:
            x = n[len(prefixo):] if n.startswith(prefixo) else None
            if x is not None and x not in vistos and e_playlist(x):
                vistos.append(x)
        return vistos
    return Biblioteca(paradas=com(PREFIXO_TOCAR), tocando=com(PREFIXO_PAUSAR))


class TelaSpotify:
    """Lê os botões e clica pelo nome. Toda falha vira resposta vazia/False (quem chama decide o que dizer)."""

    def _janela(self):
        import uiautomation as auto
        for hwnd, _ in janelas_do_spotify() or []:
            c = auto.ControlFromHandle(hwnd)
            if c is not None:
                return auto, c
        return auto, None

    def nomes_dos_botoes(self) -> list[str]:
        try:
            import uiautomation as auto
            with auto.UIAutomationInitializerInThread():
                auto, janela = self._janela()
                if janela is None:
                    return []
                ui = auto.uiautomation._AutomationClient.instance().IUIAutomation
                cond = ui.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, auto.ControlType.ButtonControl)
                arr = janela.Element.FindAll(_TREE_SCOPE_DESCENDENTES, cond)
                return [str(arr.GetElement(i).CurrentName or "") for i in range(arr.Length)]
        except Exception as e:  # noqa: BLE001 - sem acessibilidade = lista vazia; o motor segue e avisa
            log.warning("spotify: não consegui ler os botões da tela: %s", type(e).__name__)
            return []

    def biblioteca(self) -> Biblioteca:
        return ler_biblioteca(self.nomes_dos_botoes())

    def clicar_tocar(self, nome: str) -> bool:
        """Clica no botão "Tocar <nome>" (nome EXATO, como veio de `biblioteca()`). True = o clique foi entregue."""
        try:
            import uiautomation as auto
            with auto.UIAutomationInitializerInThread():
                auto, janela = self._janela()
                if janela is None:
                    return False
                # Não filtra pelo nome no Windows: com emoji no nome ("ESQUENTA SERTANEJO 2024 🔥") a condição de
                # nome não acha nada e devolve um ponteiro vazio (visto ao vivo em 02/12/2026). Lista os botões e
                # compara aqui, no Python.
                ui = auto.uiautomation._AutomationClient.instance().IUIAutomation
                cond = ui.CreatePropertyCondition(auto.PropertyId.ControlTypeProperty, auto.ControlType.ButtonControl)
                arr = janela.Element.FindAll(_TREE_SCOPE_DESCENDENTES, cond)
                alvo = PREFIXO_TOCAR + nome
                for i in range(arr.Length if arr else 0):
                    el = arr.GetElement(i)
                    if not el or el.CurrentName != alvo:
                        continue
                    controle = auto.Control.CreateControlFromElement(el)
                    invocar = controle.GetInvokePattern() if controle is not None else None
                    if invocar is None:
                        return False
                    invocar.Invoke()
                    return True
                return False
        except Exception as e:  # noqa: BLE001
            log.warning("spotify: o clique em Tocar falhou: %s", type(e).__name__)
            return False


def _normal(t: str) -> str:
    from app.memory.playlists import normal
    return normal(t)


def texto_da_area(nome_da_area: str) -> Optional[str]:
    """O Spotify chama a área de resultados de "Busque <texto> | Spotify" (visto ao vivo em 02/12/2026), com "+" no
    lugar dos espaços ("Busque legiao+urbana | Spotify"). Devolve o <texto> com espaços, ou None se não é a área."""
    if not nome_da_area.startswith("Busque ") or not nome_da_area.endswith("| Spotify"):
        return None
    from urllib.parse import unquote_plus
    return unquote_plus(nome_da_area[len("Busque "):-len("| Spotify")]).strip()


def e_area_da_busca(nome_da_area: str, busca: str) -> bool:
    """Só a área da busca ATUAL conta: a de uma busca anterior tem outro texto."""
    texto = texto_da_area(nome_da_area)
    return texto is not None and bool(_normal(busca)) and _normal(texto) == _normal(busca)


def primeiro_tocar(nomes_dos_botoes: list[str]) -> Optional[str]:
    """O primeiro "Tocar X"/"Pausar X" da área de resultados = o "melhor resultado" do Spotify."""
    return next((n for n in nomes_dos_botoes if n.startswith((PREFIXO_TOCAR, PREFIXO_PAUSAR))), None)


def _topo_da_area(self, busca: Optional[str] = None, clicar: bool = False,
                  diferente_de: Optional[str] = None) -> Optional[str]:
    """O primeiro botão "Tocar X"/"Pausar X" da área de resultados da busca.
    - `busca` = None: de qualquer área de busca (serve para anotar o que está na tela ANTES de buscar).
    - `busca` dada: só da área "Busque <busca> | Spotify"; ainda não apareceu = None.
    - `diferente_de`: o topo anotado antes de buscar. O Spotify troca o NOME da área antes do conteúdo (visto ao vivo
      em 02/12/2026: "Busque legiao+urbana" ainda mostrando GOT7 por ~2 a 5 s); igual ao anotado = ainda velho = None.
    - `clicar`: se o topo é "Tocar X", clica nele. "Pausar X" (já tocando) nunca é clicado (pausaria)."""
    try:
        import uiautomation as auto
        with auto.UIAutomationInitializerInThread():
            auto, janela = self._janela()
            if janela is None:
                return None
            ui = auto.uiautomation._AutomationClient.instance().IUIAutomation
            grupos = janela.Element.FindAll(_TREE_SCOPE_DESCENDENTES, ui.CreatePropertyCondition(
                auto.PropertyId.ControlTypeProperty, auto.ControlType.GroupControl))
            area = None
            for i in range(grupos.Length if grupos else 0):
                g = grupos.GetElement(i)
                nome = str(g.CurrentName or "") if g else ""
                if (texto_da_area(nome) is not None) if busca is None else e_area_da_busca(nome, busca):
                    area = g
                    break
            if area is None:
                return None
            botoes = area.FindAll(_TREE_SCOPE_DESCENDENTES, ui.CreatePropertyCondition(
                auto.PropertyId.ControlTypeProperty, auto.ControlType.ButtonControl))
            for i in range(botoes.Length if botoes else 0):
                el = botoes.GetElement(i)
                nome = str(el.CurrentName or "") if el else ""
                if not nome.startswith((PREFIXO_TOCAR, PREFIXO_PAUSAR)):
                    continue
                if diferente_de is not None and nome[nome.index(" ") + 1:] == diferente_de[diferente_de.index(" ") + 1:]:
                    return None  # ainda é o conteúdo da busca anterior
                if clicar and nome.startswith(PREFIXO_TOCAR):
                    controle = auto.Control.CreateControlFromElement(el)
                    invocar = controle.GetInvokePattern() if controle is not None else None
                    if invocar is None:
                        return None
                    invocar.Invoke()
                return nome
            return None
    except Exception as e:  # noqa: BLE001 - a tela mudando no meio da leitura: quem chama tenta de novo
        log.warning("spotify: leitura da busca falhou: %s", type(e).__name__)
        return None


def _topo_antes(self) -> Optional[str]:
    return self._topo_da_area()


def _tocar_primeiro_da_busca(self, busca: str, diferente_de: Optional[str] = None) -> Optional[str]:
    """Clica no 1º "Tocar" da área da busca `busca` (devolve "Tocar X"); "Pausar X" = já tocando, sem clicar."""
    return self._topo_da_area(busca, clicar=True, diferente_de=diferente_de)


TelaSpotify._topo_da_area = _topo_da_area  # type: ignore[attr-defined]
TelaSpotify.topo_da_busca = _topo_antes  # type: ignore[attr-defined]
TelaSpotify.tocar_primeiro_da_busca = _tocar_primeiro_da_busca  # type: ignore[attr-defined]


__all__ = ["TelaSpotify", "e_area_da_busca", "texto_da_area", "primeiro_tocar", "Biblioteca", "ler_biblioteca", "janelas_do_spotify", "PREFIXO_TOCAR"]
