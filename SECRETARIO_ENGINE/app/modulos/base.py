"""A ficha que todo módulo preenche. É o começo da "tomada" da PLANTA (seção 9): cobre nome, ações, nível (fora,
em permissions.py) e prova. Ainda faltam desfazer, onde fica o segredo e a saúde no painel (PENDENCIAS, P-45).

Regra: nada em `app/telegram/` é importado na carga deste pacote; quem precisa do Telegram recebe pelo `ligar`.

O que fica FORA do módulo, de propósito (é a lista fechada de segurança, num lugar só para conferir):
- o tipo do pedido, em `app/core/contracts.py` (`TaskType`);
- o nível P0/P1/P2 do tipo, em `app/core/permissions.py` (`REGRAS`). Um teste recusa tipo sem nível.

O que fica DENTRO do módulo (um arquivo em `app/modulos/`):
- `tipos`: os tipos que ele atende, com o nome que você lê e se a resposta é curta (sem número de pedido);
- `comandos`: o comando com barra, a linha do /ajuda e as palavras soltas que levam a ele;
- `montar(servicos)`: cria as tarefas com o que o motor já tem (configuração, Claude, integrações, apagador);
- `tarefas()`: tipo -> tarefa (cada tarefa tem `executar` e `verificar`, que devolve a prova);
- `horarios()`: opcional; quando o Agendador cria sozinho um pedido de um tipo do módulo (todo dia ou 1 vez por
  semana). O horário costuma vir da configuração, por isso é lido depois do `montar`;
- `ligar(ligacoes)`: opcional; recebe o aviso no Telegram e a parada do motor, quando o Telegram liga;
- `rodada()`: opcional; chamada a cada volta do laço do motor (ex.: o vigia olha o e-mail). Erro nela vai para o
  log e não derruba o motor. Ela só LÊ e avisa: agir é sempre por pedido, com o nível do tipo;
- `frases`: opcional; texto livre que o módulo entende sem IA ("fiz o pix"). Cada `Frase` tem uma ordem fixa, que
  não depende da ordem do CATALOGO: 10 = repetição ("todo dia às 20h"), 20 = pesquisa e memória, 30 = lista;
- `ajustar(decisao)`: opcional; vale para toda decisão, de qualquer origem (comando, frase, Haiku). Ex.: a lista
  transforma lembrete sem hora em item da lista e responde "ver a lista" na hora.
`comandos` e `frases` podem ser montados no `__init__` quando dependem do que o módulo recebeu (ex.: a data de hoje).

Com o CATALOGO vazio, o motor sobe só com o núcleo (status, pedidos, ajuda, teste, autonomia, conversa) e o
texto livre vai para a conversa: a IA só conversa, porque não há comando para ela sugerir. O roteador recusa
pedido de tipo sem tarefa ligada (ex.: o tradutor Haiku sugerindo uma função que foi tirada).

`tipos` e `comandos` são dados fixos da classe: os textos do Telegram e o /ajuda os leem sem montar o motor.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable, ClassVar, Optional

from app.core.contracts import TaskType
from app.core.router import Decisao


@dataclass(frozen=True)
class Tipo:
    tipo: TaskType
    nome: str              # como aparece para você ("abrir jogo")
    simples: bool = False  # resposta curta: "✅ <mensagem>", sem número de pedido nem "Conferido por"


@dataclass(frozen=True)
class Comando:
    nome: str                                # sem a barra: "jogo" atende "/jogo ..."
    fazer: Callable[[str], Decisao]          # recebe o resto da mensagem; devolve a decisão (lista fechada)
    ajuda: str = ""                          # linha do /ajuda (vazio = não aparece)
    atalhos: tuple[str, ...] = ()            # palavras soltas que viram este comando ("limpa o cache")


@dataclass(frozen=True)
class Horario:
    """O Agendador cria o pedido `tipo` sozinho neste horário. Um por dia (ou por semana), nunca repetido.
    - todo dia (`dia_semana` None): PC desligado na hora = cria ao ligar, se for até 6 h depois; senão pula o dia;
    - 1 vez por semana (`dia_semana` 0 = segunda ... 6 = domingo): PC desligado = cria ao ligar, na mesma semana."""
    chave: str                       # nome curto e único; vira a chave anti-repetição ("cache:2026-S48")
    tipo: TaskType
    hora: str                        # "HH:MM"
    dia_semana: Optional[int] = None
    payload: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Frase:
    """Texto livre entendido por regra fixa, sem IA. Devolve um comando com barra (decidido de novo), uma decisão
    pronta ou None (não é comigo). Menor `ordem` roda antes; empate: ordem do CATALOGO."""
    ordem: int
    entender: Callable[[str], Any]


@dataclass
class Servicos:
    """O que o motor já montou e entrega a cada módulo. Nos testes, tudo pode ser falso.
    Módulo não importa outro módulo nem pega tarefa de outro: o que é de todos vem por aqui."""
    cfg: Any
    relogio: Callable[[], Any]
    cli: Any = None                                    # Claude CLI
    integracoes: dict = field(default_factory=dict)    # agenda, gmail...
    apagador: Any = None                               # apaga pela Lixeira, com janela na tela
    lista: Any = None                                  # ListaDia: uma só no motor (tem trava)
    estado: Any = None                                 # Estado (pedidos em 07_SISTEMA_DADOS)
    orquestrador: Any = None                           # para o Maestro rodar as tarefas filhas do plano
    executar_rotina: Any = None                        # rotinas: nos testes, falso
    andamento: Any = None                              # Andamento (etapa 4): passos do trabalho longo, para o painel
    armazem: Any = None                                # F1: Armazem (estado, aprovações, registros, cliente da nuvem)
    gateway: Any = None                                # F2: Gateway de IA (o Secretário da nuvem usa no Nível 2)
    memoria: Any = None                                # F8: MemoriaNuvem (contexto do Maestro); só na nuvem


@dataclass
class Ligacoes:
    """Entregues quando o Telegram liga (sem Telegram, `ligar` não é chamado)."""
    avisar_dono: Callable[[str], None]                 # manda uma mensagem para você
    anotar_resultado: Callable[[str, str], None]       # a conversa fica sabendo (pedido, texto)
    parar: threading.Event                             # o motor está desligando


class Modulo:
    nome: ClassVar[str] = ""
    # Mexe no PC (arquivos, programas, Bash, código do motor)? Padrão True, de propósito: módulo novo só fica de
    # fora do "acesso_ao_pc = false" se disser, com todas as letras, que não mexe (PLANTA, seção 14).
    mexe_no_pc: ClassVar[bool] = True
    tipos: ClassVar[tuple[Tipo, ...]] = ()
    comandos: ClassVar[tuple[Comando, ...]] = ()
    frases: ClassVar[tuple[Frase, ...]] = ()

    @classmethod
    def montar(cls, servicos: Servicos) -> "Modulo":
        return cls()

    def tarefas(self) -> dict[TaskType, Any]:
        raise NotImplementedError

    def horarios(self) -> tuple[Horario, ...]:
        """Padrão: nada automático."""
        return ()

    def ligar(self, ligacoes: Ligacoes) -> None:
        """Padrão: não precisa de nada do Telegram."""

    def rodada(self) -> None:
        """Padrão: nada a cada volta do motor."""

    def ajustar(self, decisao: Decisao) -> Decisao:
        """Padrão: não mexe na decisão."""
        return decisao


__all__ = ["Tipo", "Comando", "Horario", "Frase", "Servicos", "Ligacoes", "Modulo"]
