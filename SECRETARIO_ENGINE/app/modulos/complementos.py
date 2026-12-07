"""Módulo: complementos isolados (Fase 6 do ROTEIRO_APP, 02/12/2026; ideia inspirada no Hermes Agent).

- `/complemento ver <pasta>`: mostra a ficha (de onde veio, resumo sha256, o que pede, alertas). Só lê.
- `/complemento instalar <pasta>`: cria o pedido de instalação, que SEMPRE pede o seu ✅ com a ficha completa.
- `/complemento rodar <nome> <texto>`: roda na caixa (processo separado, Job Object do Windows, sem rede, sem
  senha, sem .env, só a pasta dele) e mostra o que voltou como dado.
- `/complementos`: lista os instalados.
Caixa e porta estreita: `app/complementos/caixa.py` e `guarda.py`; ficha e registro: `app/complementos/registro.py`.
"""
from __future__ import annotations

from app.complementos.registro import ComplementoRecusado, RegistroComplementos, ler_ficha
from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_complementos import MAX_TEXTO, TarefaComplementoInstalar, TarefaComplementoRodar

AJUDA = ("/complemento ver|instalar <pasta> · /complemento rodar <nome> <texto> — complemento de fora, numa caixa "
         "isolada (instalar sempre pede o seu ✅); /complementos lista")
USO = ("Use assim:\n/complemento ver <pasta> — mostra a ficha\n/complemento instalar <pasta> — pede o seu ✅\n"
       "/complemento rodar <nome> <texto> — roda na caixa isolada\n/complementos — lista os instalados")


def nomes_do_sistema() -> set[str]:
    """Nomes de módulos e comandos do próprio sistema: complemento com nome parecido gera alerta."""
    from app.modulos import CATALOGO  # aqui dentro: este arquivo é carregado pelo próprio CATALOGO
    nomes = set()
    for m in CATALOGO:
        nomes.add(m.nome)
        nomes |= {c.nome for c in m.comandos}
    return {n for n in nomes if n}


class ModuloComplementos(Modulo):
    nome = "complementos"
    mexe_no_pc = True  # abre um processo no PC (mesmo preso na caixa): fica de fora com acesso_ao_pc = false
    tipos = (Tipo(TaskType.COMPLEMENTO_INSTALAR, "instalar complemento"),
             Tipo(TaskType.COMPLEMENTO_RODAR, "rodar complemento"))

    def __init__(self, registro: RegistroComplementos):
        self.registro = registro
        self.instalar = TarefaComplementoInstalar(registro, nomes_do_sistema)
        self.rodar = TarefaComplementoRodar(registro)
        self.comandos = (Comando("complemento", self._comando, ajuda=AJUDA),
                         Comando("complementos", lambda _resto: Responder(self.lista())))

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloComplementos":
        cfg = servicos.cfg
        return cls(RegistroComplementos(cfg.pasta_estado, cfg.pasta_privada / "complementos"))

    def tarefas(self):
        return {TaskType.COMPLEMENTO_INSTALAR: self.instalar, TaskType.COMPLEMENTO_RODAR: self.rodar}

    def _ficha(self, pasta: str):
        return ler_ficha(pasta.strip().strip('"'), self.registro.hashes(), nomes_do_sistema())

    def _comando(self, resto: str) -> Decisao:
        partes = resto.strip().split(maxsplit=1)
        if not partes:
            return Responder(USO)
        acao, arg = partes[0].lower(), (partes[1] if len(partes) > 1 else "").strip()
        if acao in {"ver", "instalar"}:
            if not arg:
                return Responder(f"Faltou a pasta. Exemplo: /complemento {acao} C:/Downloads/conta_palavras")
            try:
                f = self._ficha(arg)
            except ComplementoRecusado as e:
                return Responder(f"🚫 Complemento recusado: {e}. Nada foi instalado.")
            if acao == "ver":
                return Responder(f"{f.texto()}\n\nPara instalar: /complemento instalar {arg}")
            return NovoPedido(TaskType.COMPLEMENTO_INSTALAR, {"origem": f.origem, "nome": f.nome, "hash": f.hash,
                                                              "pede": list(f.pede), "texto": f.texto()})
        if acao == "rodar":
            nome, _, texto = arg.partition(" ")
            if not nome:
                return Responder("Faltou o nome. Exemplo: /complemento rodar conta_palavras um texto qualquer")
            if nome not in self.registro.instalados():
                return Responder(f"O complemento '{nome}' não está instalado. Mande /complementos para ver a lista.")
            return NovoPedido(TaskType.COMPLEMENTO_RODAR, {"nome": nome, "texto": texto.strip()[:MAX_TEXTO]})
        return Responder(USO)

    def lista(self) -> str:
        inst = self.registro.instalados()
        if not inst:
            return "Nenhum complemento instalado. Para ver a ficha de um: /complemento ver <pasta>"
        linhas = ["Complementos instalados (cada um roda numa caixa isolada):"]
        for i in inst.values():
            pede = ", ".join(i.pede) or "nada"
            linhas.append(f"• {i.nome} {i.versao} — {i.descricao[:80]} (pede: {pede}; resumo {i.hash[:12]}…)")
        return "\n".join(linhas)


__all__ = ["ModuloComplementos", "nomes_do_sistema"]
