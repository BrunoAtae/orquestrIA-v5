"""Módulo: aprendizado da noite no PC (05/12/2026). O Telegram também ensina o Secretário.

- O caderno do dia (`app/aprendizado/pc.py`, na pasta privada) é ligado à conversa pelo motor (`espelho_de`).
- No horário `aprendizado_hora` (padrão 23:30; "" desliga) o Sonnet lê o caderno e o Python grava o perfil
  (`01_MEMORIA/PERFIL_APRENDIDO.md`) e os fatos (`01_MEMORIA/APRENDIDO.md`). As ideias vão na mensagem da noite.
- `/aprendi` mostra o que entendi de você; `/aprendi esquecer` limpa o perfil (os fatos ficam: `/memoria`).
"""
from __future__ import annotations

from typing import Optional

from app.aprendizado.pc import Caderno, PerfilPC, TarefaAprendizadoPC
from app.core.contracts import TaskType
from app.core.router import Decisao, Responder
from app.memory.aprendido import Aprendido
from app.modulos.base import Comando, Horario, Modulo, Servicos, Tipo


class ModuloAprendizado(Modulo):
    nome = "aprendizado"
    mexe_no_pc = False   # só lê o caderno e escreve no Vault
    tipos = (Tipo(TaskType.APRENDIZADO_PC, "aprendizado da noite", simples=True),)

    def __init__(self, tarefa: TarefaAprendizadoPC, caderno: Caderno, perfil: PerfilPC, hora: str = ""):
        self.tarefa, self.caderno, self.perfil, self.hora = tarefa, caderno, perfil, hora
        self.comandos = (Comando("aprendi", self.comando_aprendi, ajuda="/aprendi — o que eu entendi do seu jeito "
                                 "(aprendo toda noite com as nossas conversas); /aprendi esquecer — limpa",
                                 atalhos=("o que voce aprendeu", "o que aprendeu de mim")),)

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloAprendizado":
        cfg = servicos.cfg
        perfil = PerfilPC(cfg.vault)
        caderno = Caderno(cfg.pasta_privada / "aprendizado", servicos.relogio)
        tarefa = TarefaAprendizadoPC(servicos.cli, caderno, perfil, Aprendido(cfg.vault), cfg.pasta_trabalho,
                                     cfg.fuso, modelo=cfg.aprendizado_modelo)
        return cls(tarefa, caderno, perfil, cfg.aprendizado_hora)

    def comando_aprendi(self, resto: str) -> Decisao:
        if resto.strip().lower() in ("esquecer", "esquece", "limpar", "apagar"):
            if not self.perfil.texto():
                return Responder("Não tenho nada sobre o seu jeito para esquecer.")
            self.perfil.gravar("", self.caderno.agora())
            return Responder("Pronto: esqueci o seu jeito. Recomeço a aprender a partir de hoje. "
                             "Os fatos que você mandou guardar continuam (/memoria).")
        texto = self.perfil.texto()
        if not texto:
            return Responder("Ainda não aprendi nada sobre o seu jeito. Toda noite eu leio as nossas conversas."
                             if self.hora else "O aprendizado da noite está desligado (aprendizado_hora no config).")
        return Responder(f"🧠 O que entendi de você:\n\n{texto}\n\n/aprendi esquecer limpa isso.")

    def tarefas(self):
        return {TaskType.APRENDIZADO_PC: self.tarefa}

    def horarios(self):
        return (Horario("aprendizado", TaskType.APRENDIZADO_PC, self.hora),) if self.hora else ()


def espelho_de(modulos) -> Optional[Caderno]:
    """O caderno para ligar na conversa (None = aprendizado desligado)."""
    for m in modulos:
        if isinstance(m, ModuloAprendizado) and m.hora:
            return m.caderno
    return None


__all__ = ["ModuloAprendizado", "espelho_de"]
