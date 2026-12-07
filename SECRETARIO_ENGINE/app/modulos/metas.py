"""Módulo: metas (P-56, Fase 2, 02/12/2026). Só por comando de barra (a palavra "meta" é comum demais para frase solta).

- `/metas` (ou `/meta` sozinho): as metas ativas, com progresso e prazo (só lê, na hora).
- `/meta nova Ler livros | 12 livros | até 31/12/2026`: cria. Depois do nome, separados por "|", em qualquer ordem e
  ambos opcionais: o alvo (número e unidade) e o prazo. Sem alvo = meta de "feita ou não".
- `/meta 2 +3 terminei o capítulo`: soma no progresso (valor negativo corrige um engano).
- `/meta 2 feita`, `/meta 2 arquivar`, `/meta 2 reabrir`: muda a situação (nada é apagado).
- `/meta 2`: a meta e os últimos avanços.
O app de PC faz o mesmo pela porta do motor (`/metas`). O trabalho fica em `app/metas/caderno.py` e
`app/workers/tarefas_metas.py`. Números e porcentagens saem do script.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Optional

from app.core.contracts import TaskType
from app.core.router import Decisao, NovoPedido, Responder
from app.metas.caderno import (ARQUIVADA, ATIVA, CONCLUIDA, MAX_NOTA, MAX_TITULO, MAX_UNIDADE, CadernoMetas,
                               MetaErro, ler_numero, ler_prazo, linha_meta, num_txt, parece_prazo)
from app.modulos.base import Comando, Modulo, Servicos, Tipo
from app.workers.tarefas_metas import TarefaMetaAvancar, TarefaMetaCriar, TarefaMetaMudar

AJUDA_METAS = "/metas — suas metas, com progresso e prazo"
AJUDA_META = ("/meta nova Nome | 12 livros | até 31/12 — cria uma meta (alvo e prazo opcionais); /meta 2 +3 soma; "
              "/meta 2 feita conclui")
EXEMPLOS = ("Exemplos:\n/meta nova Ler livros | 12 livros | até 31/12/2026\n/meta nova Juntar reserva | R$ 5.000\n"
            "/meta nova Migrar para Ciência de Dados | até 2027\n/meta 2 +3 terminei o capítulo\n/meta 2 feita")
_PALAVRAS = {"feita": CONCLUIDA, "feito": CONCLUIDA, "concluir": CONCLUIDA, "concluida": CONCLUIDA,
             "concluída": CONCLUIDA, "pronta": CONCLUIDA, "arquivar": ARQUIVADA, "arquiva": ARQUIVADA,
             "reabrir": ATIVA, "reabre": ATIVA, "reativar": ATIVA}
_RE_ID = re.compile(r"^\s*(?:n[ºo°]?\s*)?(\d{1,6})\b\s*(.*)$", re.I | re.S)


def _numero_e_resto(texto: str, max_tokens: int = 4) -> Optional[tuple[Decimal, str, bool]]:
    """Começo do texto que é número (o maior possível) e o resto. ('R$ 2 mil reserva') -> (2000, 'reserva', True).
    O último item diz se o número veio com 'R$'. None = não começa com número."""
    tokens = texto.split()
    for k in range(min(max_tokens, len(tokens)), 0, -1):
        parte = " ".join(tokens[:k])
        try:
            v = ler_numero(parte)
        except MetaErro:
            continue
        return v, " ".join(tokens[k:]), "r$" in parte.lower()
    return None


def entender_nova(resto: str, hoje) -> dict:
    """'Ler livros | 12 livros | até 31/12' -> payload de meta_criar. Erro = MetaErro com a frase."""
    partes = [p.strip() for p in resto.split("|")]
    titulo = " ".join(partes[0].split())
    if not titulo:
        raise MetaErro("Faltou o nome da meta. " + EXEMPLOS)
    if len(titulo) > MAX_TITULO:
        raise MetaErro(f"O nome da meta pode ter até {MAX_TITULO} letras.")
    alvo, unidade, prazo = None, "", ""
    for p in partes[1:]:
        if not p:
            continue
        if parece_prazo(p):
            if prazo:
                raise MetaErro("Mandou dois prazos. Fica um só.")
            prazo = ler_prazo(p, hoje)
            continue
        achado = _numero_e_resto(p)
        if achado is None:
            raise MetaErro(f"Não entendi \"{p}\": depois do nome vem o alvo (ex.: 12 livros) e/ou o prazo "
                           "(ex.: até 31/12).")
        if alvo is not None:
            raise MetaErro("Mandou dois alvos. Fica um só.")
        alvo, unidade, com_real = achado
        if alvo <= 0:
            raise MetaErro("O alvo tem de ser maior que zero.")
        if com_real and not unidade:
            unidade = "R$"
        if len(unidade) > MAX_UNIDADE:
            raise MetaErro(f"A unidade pode ter até {MAX_UNIDADE} letras (ex.: livros, km, R$).")
    if prazo and prazo < hoje.isoformat():
        raise MetaErro("O prazo já passou. Escolha uma data de hoje em diante.")
    return {"titulo": titulo, "alvo": None if alvo is None else float(alvo), "unidade": unidade, "prazo": prazo}


class ModuloMetas(Modulo):
    nome = "metas"
    mexe_no_pc = False
    tipos = (Tipo(TaskType.META_CRIAR, "criar uma meta", simples=True),
             Tipo(TaskType.META_AVANCAR, "avançar uma meta", simples=True),
             Tipo(TaskType.META_MUDAR, "concluir, arquivar ou reabrir uma meta", simples=True))

    def __init__(self, caderno: CadernoMetas, servicos: Servicos):
        self.caderno = caderno
        self.hoje = lambda: servicos.relogio().date()
        self.criar = TarefaMetaCriar(caderno, self.hoje)
        self.avancar = TarefaMetaAvancar(caderno, self.hoje)
        self.mudar = TarefaMetaMudar(caderno, self.hoje)
        self.comandos = (Comando("metas", lambda resto: Responder(self.resumo()), ajuda=AJUDA_METAS),
                         Comando("meta", self._comando, ajuda=AJUDA_META))

    @classmethod
    def montar(cls, servicos: Servicos) -> "ModuloMetas":
        return cls(CadernoMetas(servicos.cfg.pasta_estado), servicos)

    def tarefas(self):
        return {TaskType.META_CRIAR: self.criar, TaskType.META_AVANCAR: self.avancar,
                TaskType.META_MUDAR: self.mudar}

    # ------------------------------------------------------------ comando
    def _comando(self, resto: str) -> Decisao:
        resto = resto.strip()
        if not resto:
            return Responder(self.resumo())
        try:
            return self._decidir(resto)
        except MetaErro as e:
            return Responder(str(e))

    def _decidir(self, resto: str) -> Decisao:
        primeira, _, depois = resto.partition(" ")
        if primeira.lower() in ("nova", "novo", "criar", "cria"):
            return NovoPedido(TaskType.META_CRIAR, entender_nova(depois, self.hoje()))
        m = _RE_ID.match(resto)
        if not m:
            return Responder("Não entendi. " + EXEMPLOS)
        id_, acao = int(m.group(1)), " ".join(m.group(2).split())
        meta = self.caderno.meta(id_)
        if meta is None:
            return Responder(f"Não achei a meta nº {id_}. Para ver as metas: /metas")
        if not acao:
            return Responder(self.detalhe(id_))
        situacao = _PALAVRAS.get(acao.lower())
        if situacao:
            return NovoPedido(TaskType.META_MUDAR, {"id": id_, "situacao": situacao})
        achado = _numero_e_resto(acao)
        if achado is None:
            return Responder(f"Não entendi \"{acao}\". Para somar: /meta {id_} +1 · para concluir: /meta {id_} feita")
        valor, nota, _ = achado
        return NovoPedido(TaskType.META_AVANCAR, {"id": id_, "valor": float(valor), "nota": nota[:MAX_NOTA]})

    # ------------------------------------------------------------ leitura
    def resumo(self) -> str:
        hoje = self.hoje()
        ativas = self.caderno.ativas()
        concluidas = sum(1 for m in self.caderno.metas() if m.situacao == CONCLUIDA)
        if not ativas:
            fim = f" ({concluidas} concluída{'s' if concluidas != 1 else ''})" if concluidas else ""
            return f"Nenhuma meta ativa{fim}. Para criar: /meta nova Nome | alvo | até data\n\n{EXEMPLOS}"
        linhas = [f"🎯 Metas ativas ({len(ativas)})", ""] + [linha_meta(m, hoje) for m in ativas]
        if concluidas:
            linhas += ["", f"Já concluídas: {concluidas}"]
        return "\n".join(linhas)

    def detalhe(self, id_: int) -> str:
        m = self.caderno.meta(id_)
        linhas = [linha_meta(m, self.hoje())]
        for a in list(m.avancos)[-5:][::-1]:
            v = Decimal(str(a.valor))
            nota = f" {a.nota}" if a.nota else ""
            linhas.append(f"  {a.quando[8:10]}/{a.quando[5:7]} {'+' if v > 0 else '−'}{num_txt(abs(v))}{nota}")
        if m.situacao == ATIVA:
            linhas.append(f"Somar: /meta {id_} +1 · concluir: /meta {id_} feita · arquivar: /meta {id_} arquivar"
                          if m.tem_alvo else f"Concluir: /meta {id_} feita · arquivar: /meta {id_} arquivar")
        else:
            linhas.append(f"Reabrir: /meta {id_} reabrir")
        return "\n".join(linhas)


__all__ = ["ModuloMetas", "entender_nova"]
