"""Módulos do Secretário: cada função nova entra aqui, num arquivo só (receita no LEIA-ME do motor).

Para ligar um módulo novo:
1. o tipo em `app/core/contracts.py` e o nível em `app/core/permissions.py` (lista fechada, de propósito);
2. um arquivo em `app/modulos/` com a classe (ficha em `base.py`);
3. a classe no CATALOGO abaixo.
O motor encaixa tudo sozinho. O `tests/test_modulos.py` confere que nada ficou faltando.

A lista é escrita à mão (nada é descoberto sozinho): só roda o que está aqui.
"""
from __future__ import annotations

import logging
import re

from app.modulos.base import Comando, Frase, Horario, Ligacoes, Modulo, Servicos, Tipo
from app.modulos.agenda import ModuloAgenda
from app.modulos.aprendizado import ModuloAprendizado
from app.modulos.anexos import ModuloAnexos
from app.modulos.aplicativos import ModuloAplicativos
from app.modulos.claude_local import ModuloClaudeLocal
from app.modulos.complementos import ModuloComplementos
from app.modulos.compras import ModuloCompras
from app.modulos.email import ModuloEmail
from app.modulos.financas import ModuloFinancas
from app.modulos.humor import ModuloHumor
from app.modulos.metas import ModuloMetas
from app.modulos.jogos import ModuloJogos
from app.modulos.leitor import ModuloLeitor
from app.modulos.limpeza import ModuloLimpeza
from app.modulos.lista import ModuloLista
from app.modulos.maestro import ModuloMaestro
from app.modulos.memoria import ModuloMemoria
from app.modulos.notas import ModuloNotas
from app.modulos.nuvem import ModuloNuvem
from app.modulos.pc import ModuloPC
from app.modulos.pesquisa import ModuloPesquisa
from app.modulos.playlists import ModuloPlaylists
from app.modulos.programar import ModuloProgramar
from app.modulos.receitas import ModuloReceitas
from app.modulos.resumo import ModuloResumo
from app.modulos.rotinas import ModuloRotinas
from app.modulos.secretario_nuvem import ModuloSecretarioNuvem
from app.modulos.integracoes_nuvem import ModuloIntegracoesNuvem
from app.modulos.vigia import ModuloVigia

log = logging.getLogger("secretario.modulos")

CATALOGO: tuple[type[Modulo], ...] = (  # a ordem é a das linhas no /ajuda
    ModuloClaudeLocal,
    ModuloMaestro,
    ModuloAgenda,
    ModuloLista,
    ModuloCompras,
    ModuloEmail,
    ModuloRotinas,
    ModuloResumo,
    ModuloPesquisa,
    ModuloMemoria,
    ModuloAprendizado,
    ModuloNotas,
    ModuloHumor,
    ModuloMetas,
    ModuloFinancas,
    ModuloPC,
    ModuloLeitor,
    ModuloAnexos,
    ModuloProgramar,
    ModuloReceitas,
    ModuloComplementos,
    ModuloJogos,
    ModuloAplicativos,
    ModuloPlaylists,
    ModuloLimpeza,
    ModuloVigia,
    ModuloNuvem,
    ModuloSecretarioNuvem,
    ModuloIntegracoesNuvem,
)


def instalar(modulos, tarefas: dict, roteador) -> None:
    """Põe as tarefas no executor e os comandos no roteador. Repetido ou fora da ficha = erro na montagem."""
    for mod in modulos:
        declarados = {t.tipo for t in mod.tipos}
        for tipo, tarefa in mod.tarefas().items():
            if tipo not in declarados:
                raise ValueError(f"módulo {mod.nome}: a tarefa {tipo.value} não está em `tipos`")
            if tipo in tarefas:
                raise ValueError(f"módulo {mod.nome}: o tipo {tipo.value} já tem tarefa")
            tarefas[tipo] = tarefa
        faltam = declarados - set(mod.tarefas())
        if faltam:
            raise ValueError(f"módulo {mod.nome}: sem tarefa para {sorted(t.value for t in faltam)}")
        for c in mod.comandos:
            if c.nome.lower() in roteador.comandos:
                raise ValueError(f"módulo {mod.nome}: o comando /{c.nome} já existe")
            roteador.registrar(c.nome, c.fazer, ajuda=c.ajuda, atalhos=c.atalhos)
        for f in mod.frases:
            roteador.registrar_frase(f.ordem, f.entender)
        if type(mod).ajustar is not Modulo.ajustar:
            roteador.registrar_ajuste(mod.ajustar)


def horarios(modulos, extras=()) -> list[Horario]:
    """Os horários de todos os módulos (mais os do jeito antigo, em `extras`), para o Agendador. Erro na montagem:
    horário de tipo que não é do módulo, hora ou dia torto, ou duas chaves iguais (uma apagaria a marca da outra)."""
    todos = list(extras)
    for mod in modulos:
        declarados = {t.tipo for t in mod.tipos}
        for h in mod.horarios():
            if h.tipo not in declarados:
                raise ValueError(f"módulo {mod.nome}: o horário {h.chave} é de {h.tipo.value}, que não está em `tipos`")
            todos.append(h)
    for h in todos:  # erro aqui, na montagem, e não a cada volta do relógio (travaria todos os horários)
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h.hora):
            raise ValueError(f"horário {h.chave}: a hora deve ser HH:MM; veio {h.hora!r}")
        if h.dia_semana is not None and h.dia_semana not in range(7):
            raise ValueError(f"horário {h.chave}: o dia da semana vai de 0 (segunda) a 6 (domingo)")
    chaves = [h.chave for h in todos]
    repetidas = sorted({c for c in chaves if chaves.count(c) > 1})
    if repetidas:
        raise ValueError(f"horário com chave repetida: {repetidas}")
    return todos


def ligar(modulos, ligacoes: Ligacoes) -> None:
    for mod in modulos:
        mod.ligar(ligacoes)


def rodadas(modulos) -> None:
    """Uma volta do laço do motor. Um módulo com erro não para os outros nem o motor."""
    for mod in modulos:
        try:
            mod.rodada()
        except Exception:  # noqa: BLE001 - módulo nunca derruba o motor
            log.exception("erro na rodada do módulo %s", mod.nome)


__all__ = ["CATALOGO", "instalar", "horarios", "ligar", "rodadas", "Comando", "Frase", "Horario", "Ligacoes", "Modulo",
           "Servicos", "Tipo"]
