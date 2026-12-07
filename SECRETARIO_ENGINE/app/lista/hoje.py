"""As telas das tarefas no Telegram (pedido da Renata, 30/11/2026). Só leem; não mudam nada.

- `tela_hoje`: o botão 📋 HOJE. Tarefas E compras numa mensagem, por estado, com projetos e botões.
- `tela_hoje(..., filtro=...)`: o mesmo, só com uma etiqueta (#casa), as urgentes ou as em espera (etapa 3).
- `tela_projeto` / `tela_projetos`: subtarefas e progresso ▰▰▱ (etapa 4).
Toda tela devolve (texto, botões). O botão é (rótulo, callback): "l:f:<id>" marca feito, "l:v:h|t|c|p" mostra de novo
o HOJE (menu), as tarefas, as compras ou os projetos, "l:p:<id>" abre o projeto da subtarefa <id> (etapa 5).

Símbolos fixos por estado (ela pediu "identificações visuais consistentes"):
  ⚠️ atrasada · ☐ pendente de hoje · ◷ agendada (com hora, ou de outro dia) · ⏸️ em espera (com o motivo) ·
  ☑️ concluída · 📁 projeto · 🛒 compras. Prioridade: 🔴 alta, 🟡 média, 🟢 baixa; as 🔴 vêm primeiro.
Subtarefa de projeto não entra em "pendentes" nem "atrasadas" (fica no projeto); entra em "agendadas" se tiver
hora ou data futura.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Callable, Optional

from app.lista.compras import SECOES, secao
from app.lista.etiquetas import mostrar as mostrar_etiquetas
from app.lista.lista_dia import FEITA, Item, ListaDia, normalizar
from app.lista.prioridade import EMOJI, ORDEM

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
LINHA = "━━━━━━━━━━━━━━━"
_SUFIXO_HORA = re.compile(r"\s*\(às \d{1,2}:\d{2}\)\s*$")
MAX_FEITAS = 5
MAX_AGENDADAS = 10
MAX_BOTOES = 8
MAX_BOTOES_COMPRAS = 8  # teto próprio: as compras não tiram lugar dos botões das tarefas
Botoes = list[tuple[str, str]]


def _sem_hora(texto: str) -> str:
    return _SUFIXO_HORA.sub("", texto)


def _curto(texto: str, n: int = 26) -> str:
    t = _sem_hora(texto)
    return t if len(t) <= n else t[:n - 1] + "…"


def _bloco(titulo: str, linhas: list[str]) -> list[str]:
    return [f"{titulo} · {len(linhas)}"] + [f"   {x}" for x in linhas] if linhas else []


def _p(i: Item) -> str:
    """A bolinha da prioridade antes do texto (🔴 🟡 🟢), ou nada."""
    return EMOJI[i.prioridade] + " " if i.prioridade in EMOJI else ""


def barra(feitas: int, total: int) -> str:
    """▰▰▱▱▱: um quadrinho por subtarefa (até 10; mais que isso, proporcional)."""
    if total <= 0:
        return ""
    largura = min(total, 10)
    cheios = round(feitas * largura / total)
    return "▰" * cheios + "▱" * (largura - cheios)


def _juntar(blocos: list[list[str]]) -> list[str]:
    corpo: list[str] = []
    for b in blocos:
        if corpo:
            corpo.append("")
        corpo.extend(b)
    return corpo


def _compras_ordenadas(compras: Optional[ListaDia]) -> list[Item]:
    """Os itens abertos na ordem do mercado (seção) e, dentro da seção, por nome."""
    if compras is None:
        return []
    ordem = {nome: k for k, (_e, nome, _p) in enumerate(SECOES)}
    return sorted(compras.abertos(), key=lambda i: (ordem.get(secao(i.texto)[1], 99), normalizar(i.texto)))


def _compras_resumo(itens: list[Item]) -> list[str]:
    """Um item por linha, com o quadradinho e o emoji da seção (30/11/2026: com vírgula, a Renata leu
    "frios, proteína" como um item só)."""
    if not itens:
        return []
    n = len(itens)
    return [f"🛒 COMPRAS · {n} {'item' if n == 1 else 'itens'}"] + [
        f"   ☐ {secao(i.texto)[0]} {i.texto}" for i in itens]


def _projetos_resumo(lista: ListaDia) -> list[str]:
    linhas = []
    for nome, itens in lista.projetos().items():
        abertas = [i for i in itens if i.status != FEITA]
        if not abertas:
            continue  # projeto terminado sai do HOJE (continua em "projetos")
        feitas = len(itens) - len(abertas)
        prox = sorted(abertas, key=lambda i: (bool(i.espera), ORDEM.get(i.prioridade, 2), i.id))[0]
        linhas.append(f"📁 {nome}  {barra(feitas, len(itens))} {feitas}/{len(itens)}")
        linhas.append(f"      ↳ próxima: {_p(prox)}{_sem_hora(prox.texto)}")
    return [f"📁 PROJETOS · {len(linhas) // 2}"] + [f"   {x}" for x in linhas] if linhas else []


FILTROS_ESPECIAIS = {"urgentes": "🔴 Urgentes", "urgente": "🔴 Urgentes", "espera": "⏸️ Em espera",
                     "em espera": "⏸️ Em espera"}


def _filtro(filtro: str) -> tuple[str, Callable[[Item], bool]]:
    f = normalizar(filtro).lstrip("#")
    if f in ("urgentes", "urgente"):
        return FILTROS_ESPECIAIS[f], lambda i: i.prioridade == "alta"
    if f in ("espera", "em espera"):
        return FILTROS_ESPECIAIS[f], lambda i: bool(i.espera)
    return f"#{f}", lambda i: f in i.etiquetas


def tela_hoje(lista: ListaDia, agora: datetime, compras: Optional[ListaDia] = None,
              filtro: str = "", so_tarefas: bool = False) -> tuple[str, Botoes]:
    """Sem filtro, o 📋 HOJE é um MENU (01/12/2026, pedido da Renata: "os itens estão soltos"): o texto mostra
    tudo, mas os botões são só as categorias (☐ Tarefas, 🛒 Compras, 📁 Projetos); cada uma abre o seu submenu
    com os botões de marcar. `so_tarefas=True` é o submenu ☐ Tarefas (sem compras nem projetos, com ⬅️ Voltar).
    Tocar num botão não gasta IA: o Python troca a tela."""
    if so_tarefas:
        compras, filtro = None, ""
    hoje = agora.date()
    h = hoje.isoformat()
    agora_hm = f"{agora:%H:%M}"
    titulo, passa = _filtro(filtro) if filtro else ("", lambda i: True)
    todos = sorted((i for i in lista.abertos() if passa(i)),
                   key=lambda i: (ORDEM.get(i.prioridade, 2), i.dia, i.id))  # 🔴 primeiro
    em_espera = [i for i in todos if i.espera]
    abertos = [i for i in todos if not i.espera]  # em espera sai das outras caixas
    # subtarefa de projeto nunca é "atrasada" nem "de hoje": fica no bloco do projeto (no filtro, num bloco próprio)
    soltas = [i for i in abertos if not i.projeto]

    def extra(i: Item) -> str:
        return mostrar_etiquetas(i.etiquetas) + (f"  📁 {i.projeto}" if filtro and i.projeto else "")

    botoes_itens: list[Item] = []
    at_itens = [i for i in soltas if i.dia < h]
    atrasadas = [f"☐ {_p(i)}{_sem_hora(i.texto)}  ‹desde {date.fromisoformat(i.dia):%d/%m}›{extra(i)}"
                 for i in at_itens]
    pe_itens = [i for i in soltas if i.dia == h and not i.hora]
    pendentes = [f"☐ {_p(i)}{i.texto}" + (" 🔁" if i.req.startswith("rec:") else "") + extra(i) for i in pe_itens]
    espera = [f"⏸️ {_p(i)}{_sem_hora(i.texto)}  ‹{i.espera}›{extra(i)}" for i in em_espera]

    agendadas_itens = [i for i in abertos if (i.dia == h and i.hora) or i.dia > h]
    agendadas_itens.sort(key=lambda i: (i.dia, i.hora or "99:99", i.id))
    agendadas = []
    for i in agendadas_itens[:MAX_AGENDADAS]:
        quando = i.hora if i.dia == h else f"{date.fromisoformat(i.dia):%d/%m}" + (f" {i.hora}" if i.hora else "")
        mais = " 🔁" if i.req.startswith("rec:") else ""
        if i.dia == h and i.hora and i.hora < agora_hm:
            mais += "  ⏰ passou"
        agendadas.append(f"◷ {quando}  {_p(i)}{_sem_hora(i.texto)}{mais}{extra(i)}")
    if len(agendadas_itens) > MAX_AGENDADAS:
        agendadas.append(f"… e mais {len(agendadas_itens) - MAX_AGENDADAS}")
    botoes_itens = at_itens + pe_itens + [i for i in agendadas_itens if i.dia == h]

    feitas_itens = [i for i in lista.feitos_no_dia(hoje) if passa(i)]
    feitas = [f"☑️ {_sem_hora(i.texto)}" for i in feitas_itens[-MAX_FEITAS:]]
    if len(feitas_itens) > MAX_FEITAS:
        feitas.insert(0, f"… e mais {len(feitas_itens) - MAX_FEITAS} antes")

    if filtro:
        topo = [f"📋 {titulo} · {len(todos)} {'tarefa' if len(todos) == 1 else 'tarefas'}", LINHA]
    elif so_tarefas:
        topo = [f"☐ Suas tarefas · {DIAS[hoje.weekday()]}, {hoje:%d/%m}", LINHA]
    else:
        topo = [f"📋 Seu dia · {DIAS[hoje.weekday()]}, {hoje:%d/%m}", LINHA]
    blocos = [b for b in (_bloco("⚠️ ATRASADAS", atrasadas), _bloco("☐ PENDENTES DE HOJE", pendentes),
                          _bloco("◷ AGENDADAS", agendadas), _bloco("⏸️ EM ESPERA", espera)) if b]
    if filtro:  # no filtro, a subtarefa de projeto sem data aparece num bloco próprio
        de_projeto = [i for i in abertos if i.projeto and i not in agendadas_itens]
        if de_projeto:
            blocos.append(_bloco("📁 DE PROJETOS", [f"☐ {_p(i)}{_sem_hora(i.texto)}{extra(i)}" for i in de_projeto]))
    projetos = [] if (filtro or so_tarefas) else _projetos_resumo(lista)
    if projetos:
        blocos.append(projetos)
    if feitas:
        blocos.append([f"☑️ CONCLUÍDAS HOJE · {len(feitas_itens)}"] + [f"   {x}" for x in feitas])
    if not blocos:
        blocos.append(["✨ Nada aqui por enquanto." if filtro else "✨ Nenhuma tarefa por enquanto."])

    corpo = _juntar(blocos)
    compras_itens = [] if filtro else _compras_ordenadas(compras)
    compras_linhas = _compras_resumo(compras_itens)
    if compras_linhas:
        corpo += ["", LINHA] + compras_linhas
    if filtro or so_tarefas:  # submenu: os botões de marcar ☑️ feito
        rodape = ["", "Toque para marcar ☑️ feito."] if botoes_itens else []
        botoes: Botoes = [(f"☑️ {_curto(i.texto)}", f"l:f:{i.id}") for i in botoes_itens[:MAX_BOTOES]]
        if so_tarefas:
            botoes.append(("⬅️ Voltar", "l:v:h"))
        return "\n".join(topo + corpo + rodape), botoes

    # menu: só as categorias; cada uma abre o seu submenu
    botoes = []
    if botoes_itens:
        botoes.append((f"☐ Tarefas · {len(botoes_itens)}", "l:v:t"))
    if compras_itens:
        botoes.append((f"🛒 Compras · {len(compras_itens)}", "l:v:c"))
    if projetos:
        botoes.append((f"📁 Projetos · {len(projetos[1:]) // 2}", "l:v:p"))
    botoes.append(("🔄 Atualizar", "l:v:h"))
    rodape = ["", "Toque numa categoria para marcar o que já fez."] if len(botoes) > 1 else []
    return "\n".join(topo + corpo + rodape), botoes


def texto_hoje(lista: ListaDia, agora: datetime, compras: Optional[ListaDia] = None, filtro: str = "") -> str:
    return tela_hoje(lista, agora, compras, filtro)[0]


def tela_projeto(lista: ListaDia, nome: str) -> tuple[str, Botoes]:
    itens = lista.projetos().get(nome, [])
    feitas = [i for i in itens if i.status == FEITA]
    abertas = sorted((i for i in itens if i.status != FEITA),
                     key=lambda i: (bool(i.espera), ORDEM.get(i.prioridade, 2), i.id))
    total = len(itens)
    pct = round(100 * len(feitas) / total) if total else 0
    linhas = [f"📁 {nome}", f"{barra(len(feitas), total)}  {len(feitas)} de {total} · {pct}%", LINHA]
    for i in abertas:
        quando = ""
        if i.hora or i.dia > i.criada[:10]:
            quando = f"  ◷ {date.fromisoformat(i.dia):%d/%m}" + (f" {i.hora}" if i.hora else "")
        if i.espera:
            linhas.append(f"⏸️ {_p(i)}{_sem_hora(i.texto)}  ‹{i.espera}›{mostrar_etiquetas(i.etiquetas)}")
        else:
            linhas.append(f"☐ {_p(i)}{_sem_hora(i.texto)}{quando}{mostrar_etiquetas(i.etiquetas)}")
    for i in feitas:
        linhas.append(f"☑️ {_sem_hora(i.texto)}")
    if total and not abertas:
        linhas += ["", "🎉 Projeto concluído!"]
    elif abertas:
        linhas += ["", f"Mais uma etapa? \"/projeto {nome}: etapa nova\""]
    botoes: Botoes = [(f"☑️ {_curto(i.texto)}", f"l:f:{i.id}") for i in abertas if not i.espera][:MAX_BOTOES]
    botoes.append(("📁 Projetos", "l:v:p"))
    return "\n".join(linhas), botoes


def tela_projetos(lista: ListaDia) -> tuple[str, Botoes]:
    projetos = lista.projetos()
    if not projetos:
        return ("📁 Nenhum projeto ainda.\nPara criar: \"projeto Festa da Sofia: convites; bolo; decoração\"", [])
    andamento, prontos, botoes = [], [], []
    for nome, itens in projetos.items():
        feitas = sum(1 for i in itens if i.status == FEITA)
        linha = f"📁 {nome}  {barra(feitas, len(itens))} {feitas}/{len(itens)}"
        if feitas == len(itens):
            prontos.append(f"✅ {nome}  {len(itens)}/{len(itens)}")
        else:
            andamento.append(linha)
            botoes.append((f"📁 {_curto(nome)}", f"l:p:{itens[0].id}"))
    blocos = [b for b in (_bloco("EM ANDAMENTO", andamento), _bloco("CONCLUÍDOS", prontos)) if b]
    return "\n".join(["📁 Seus projetos", LINHA] + _juntar(blocos)), botoes[:MAX_BOTOES] + [("⬅️ Voltar", "l:v:h")]


__all__ = ["tela_hoje", "texto_hoje", "tela_projeto", "tela_projetos", "barra"]
