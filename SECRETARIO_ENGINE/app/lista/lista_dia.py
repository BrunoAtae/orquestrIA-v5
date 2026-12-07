"""Lista do dia: os "preciso fazer X, Y e Z" do usuário.

Arquivo único: `07_SISTEMA_DADOS/lista_dia.json` (estado é do Python; o usuário lê pelo Telegram).
Regras que vieram da v2:
- item aberto NUNCA some na virada do dia: só passa a ser "atrasado" (dia < hoje) ao mostrar;
- concluir, reabrir e adiar acham o item por PALAVRAS (sem acento, sem maiúscula); nunca por id inventado;
- achou mais de um, ou nenhum: não mexe em nada e diz quais existem (quem escolhe é o usuário);
- "fiz tudo" sem dizer o quê nunca fecha item (isso é decidido no roteador/tradutor).
Idempotência: cada mudança guarda o request_id que a fez; repetir o mesmo pedido não duplica.
Só o executor (laço principal) escreve; a leitura pode vir de qualquer linha de execução.
"""
from __future__ import annotations

import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from app.utils.arquivos import gravar_atomico, ler_json, para_json

ABERTA, FEITA, CANCELADA = "aberta", "feita", "cancelada"
_VAZIAS = {"o", "a", "os", "as", "um", "uma", "de", "da", "do", "das", "dos", "e", "no", "na", "nos", "nas",
           "pro", "pra", "para", "pelo", "pela", "com", "em", "ao", "meu", "minha", "aquele", "aquela", "esse", "essa"}


class ListaErro(Exception):
    """Item não achado ou ambíguo (mensagem em português, para o usuário)."""
    codigo = "lista_item"


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    return " ".join(sem_acento.lower().split())


@dataclass(frozen=True)
class Item:
    id: int
    texto: str
    dia: str
    status: str
    criada: str
    feita_em: Optional[str] = None
    req: str = ""
    ultimo_req: str = ""
    hora: str = ""      # "HH:MM" do lembrete com hora (P-53, 30/11/2026); vazio = sem hora
    avisado: str = ""   # quando o aviso da hora saiu no Telegram (vazio = ainda não)
    espera: str = ""    # ⏸️ em espera: o motivo (P-55 etapa 2); vazio = não está em espera. Continua 'aberta'
    prioridade: str = ""  # "alta" 🔴, "media" 🟡, "baixa" 🟢; vazio = sem prioridade marcada
    etiquetas: list = field(default_factory=list)  # ["casa", "brisa"] sem # e sem acento (P-55 etapa 3)
    projeto: str = ""   # nome do projeto de que é subtarefa (P-55 etapa 4); vazio = tarefa solta

    def como_dict(self) -> dict:
        d = dict(self.__dict__)
        d["etiquetas"] = list(self.etiquetas)
        return d


class ListaDia:
    def __init__(self, pasta_estado: Path | str, nome: str = "lista_dia.json"):
        # `nome`: a lista de compras usa a mesma peça num arquivo separado (compras.json, 30/11/2026)
        self.arquivo = Path(pasta_estado) / nome
        self._trava = threading.Lock()

    # ------------------------------------------------------------ leitura
    def _ler(self) -> dict:
        if not self.arquivo.exists():
            return {"proximo_id": 1, "itens": []}
        dados = ler_json(self.arquivo)
        dados.setdefault("proximo_id", 1)
        dados.setdefault("itens", [])
        return dados

    def itens(self) -> list[Item]:
        return [Item(**i) for i in self._ler()["itens"]]

    def item(self, id_: int) -> Optional[Item]:
        return next((i for i in self.itens() if i.id == id_), None)

    def abertos(self) -> list[Item]:
        return sorted((i for i in self.itens() if i.status == ABERTA), key=lambda i: (i.dia, i.id))

    def feitos_no_dia(self, dia: date) -> list[Item]:
        return [i for i in self.itens() if i.status == FEITA and (i.feita_em or "")[:10] == dia.isoformat()]

    def do_pedido(self, request_id: str) -> list[Item]:
        return [i for i in self.itens() if i.req == request_id]

    def buscar(self, busca: str, status: str = ABERTA) -> list[Item]:
        """Itens no `status` cujo texto contém TODAS as palavras da busca."""
        todas = normalizar(busca).split()
        palavras = [p for p in todas if p not in _VAZIAS] or todas  # "boleto da luz" acha "pagar boleto luz"
        if not palavras:
            return []
        return [i for i in self.itens() if i.status == status and all(p in normalizar(i.texto) for p in palavras)]

    def achar_um(self, busca: str, status: str = ABERTA) -> Item:
        achados = self.buscar(busca, status)
        if len(achados) == 1:
            return achados[0]
        nome = "aberto" if status == ABERTA else "feito"
        if not achados:
            existentes = [i.texto for i in self.itens() if i.status == status][:10]
            dica = ("\nNa lista: " + "; ".join(existentes)) if existentes else " A lista está vazia."
            raise ListaErro(f"Não achei item {nome} com \"{busca}\".{dica}")
        opcoes = "; ".join(i.texto for i in achados[:10])
        raise ListaErro(f"Achei {len(achados)} itens {nome}s com \"{busca}\": {opcoes}. Diga qual, com mais palavras.")

    # ------------------------------------------------------------ escrita
    def _mudar(self, fazer) -> object:
        with self._trava:
            dados = self._ler()
            saida = fazer(dados)
            gravar_atomico(self.arquivo, para_json(dados))
            return saida

    def adicionar(self, textos: list[str], dia: date, request_id: str, quando: datetime,
                  hora: str = "", prioridades: Optional[list[str]] = None,
                  etiquetas: Optional[list[list[str]]] = None, projeto: str = "") -> list[Item]:
        """Cria um item por texto. O mesmo pedido de novo devolve os itens já criados (não duplica)."""
        ja = self.do_pedido(request_id)
        if ja:
            return ja
        prioridades, etiquetas = prioridades or [], etiquetas or []
        trios = [(" ".join(t.split())[:300], prioridades[k] if k < len(prioridades) else "",
                  list(etiquetas[k]) if k < len(etiquetas) else [])
                 for k, t in enumerate(textos) if t and t.strip()]

        def fazer(dados: dict) -> list[Item]:
            novos = []
            for t, prio, tags in trios:
                item = Item(id=int(dados["proximo_id"]), texto=t, dia=dia.isoformat(), status=ABERTA,
                            criada=quando.isoformat(timespec="seconds"), req=request_id, ultimo_req=request_id,
                            hora=hora, prioridade=prio, etiquetas=tags, projeto=projeto)
                dados["proximo_id"] = item.id + 1
                dados["itens"].append(item.como_dict())
                novos.append(item)
            return novos
        return self._mudar(fazer)  # type: ignore[return-value]

    def _atualizar(self, id_: int, request_id: str, **campos) -> Item:
        def fazer(dados: dict) -> Item:
            for d in dados["itens"]:
                if d["id"] == id_:
                    d.update(campos)
                    d["ultimo_req"] = request_id
                    return Item(**d)
            raise ListaErro(f"O item {id_} não existe mais.")
        return self._mudar(fazer)  # type: ignore[return-value]

    # ------------------------------------------------------------ recorrentes ("todo dia às 20h")
    def recorrentes(self, so_ativas: bool = True) -> list[dict]:
        rs = self._ler().get("recorrentes", [])
        return [r for r in rs if r.get("ativa")] if so_ativas else rs

    def recorrente_do_pedido(self, request_id: str) -> Optional[dict]:
        return next((r for r in self.recorrentes(False) if r.get("req") == request_id), None)

    def adicionar_recorrente(self, texto: str, hora: str, dias: list[int], inicio: date, request_id: str,
                             quando: datetime) -> dict:
        ja = self.recorrente_do_pedido(request_id)
        if ja:
            return ja

        def fazer(dados: dict) -> dict:
            rs = dados.setdefault("recorrentes", [])
            r = {"id": 1 + max((x["id"] for x in rs), default=0), "texto": " ".join(texto.split())[:300],
                 "hora": hora, "dias": sorted(set(dias)), "inicio": inicio.isoformat(), "ativa": True,
                 "req": request_id, "criada": quando.isoformat(timespec="seconds"), "evento": ""}
            rs.append(r)
            return r
        return self._mudar(fazer)  # type: ignore[return-value]

    def _mudar_recorrente(self, rid: int, **campos) -> dict:
        def fazer(dados: dict) -> dict:
            for r in dados.get("recorrentes", []):
                if r["id"] == rid:
                    r.update(campos)
                    return dict(r)
            raise ListaErro(f"A repetição {rid} não existe mais.")
        return self._mudar(fazer)  # type: ignore[return-value]

    def marcar_evento(self, rid: int, evento: str) -> dict:
        return self._mudar_recorrente(rid, evento=evento)

    def parar_recorrente(self, rid: int, request_id: str, quando: datetime) -> dict:
        r = self._mudar_recorrente(rid, ativa=False, parada_por=request_id,
                                   parada_em=quando.isoformat(timespec="seconds"))
        # o item de hoje que ainda está aberto sai da lista
        hoje = quando.date().isoformat()

        def fazer(dados: dict) -> None:
            for d in dados["itens"]:
                if d["req"].startswith(f"rec:{rid}:") and d["status"] == ABERTA and d["dia"] >= hoje:
                    d["status"], d["ultimo_req"] = CANCELADA, request_id
        self._mudar(fazer)
        return r

    def achar_recorrente(self, busca: str) -> dict:
        todas = normalizar(busca).split()
        palavras = [p for p in todas if p not in _VAZIAS] or todas
        ativas = self.recorrentes()
        achadas = [r for r in ativas if palavras and all(p in normalizar(r["texto"]) for p in palavras)]
        if len(achadas) == 1:
            return achadas[0]
        if not achadas:
            nomes = "; ".join(r["texto"] for r in ativas[:10])
            raise ListaErro(f"Não achei nada que se repete com \"{busca}\"." + (f"\nQue se repetem: {nomes}" if nomes
                                                                             else " Não há nada se repetindo."))
        raise ListaErro(f"Achei {len(achadas)} com \"{busca}\": " + "; ".join(r["texto"] for r in achadas)
                        + ". Diga qual, com mais palavras.")

    def materializar(self, dia: date, quando: datetime) -> list[Item]:
        """Põe na lista do `dia` os itens que se repetem nesse dia. Repetir não duplica."""
        def fazer(dados: dict) -> list[Item]:
            ja = {d["req"] for d in dados["itens"]}
            novos = []
            for r in dados.get("recorrentes", []):
                chave = f"rec:{r['id']}:{dia.isoformat()}"
                if (not r.get("ativa") or dia.weekday() not in r["dias"] or dia.isoformat() < r["inicio"]
                        or chave in ja):
                    continue
                texto = f"{r['texto']} (às {r['hora']})" if r.get("hora") else r["texto"]
                item = Item(id=int(dados["proximo_id"]), texto=texto, dia=dia.isoformat(), status=ABERTA,
                            criada=quando.isoformat(timespec="seconds"), req=chave, ultimo_req=chave,
                            hora=r.get("hora") or "")
                dados["proximo_id"] = item.id + 1
                dados["itens"].append(item.como_dict())
                novos.append(item)
            return novos
        precisa = any(r.get("ativa") and dia.weekday() in r["dias"] for r in self.recorrentes())
        return self._mudar(fazer) if precisa else []  # type: ignore[return-value]

    def concluir(self, id_: int, request_id: str, quando: datetime) -> Item:
        return self._atualizar(id_, request_id, status=FEITA, feita_em=quando.isoformat(timespec="seconds"))

    def reabrir(self, id_: int, request_id: str, tirar_espera: bool = False) -> Item:
        extra = {"espera": ""} if tirar_espera else {}
        return self._atualizar(id_, request_id, status=ABERTA, feita_em=None, **extra)

    def apagar(self, id_: int, request_id: str) -> Item:
        """Tira da lista sem marcar feito. Não some do arquivo: fica 'cancelada' (dá para recuperar)."""
        return self._atualizar(id_, request_id, status=CANCELADA)

    def adiar(self, id_: int, novo_dia: date, request_id: str) -> Item:
        # adiou para outro dia: o aviso da hora vale de novo no dia novo
        return self._atualizar(id_, request_id, dia=novo_dia.isoformat(), avisado="")

    # ------------------------------------------------------------ em espera e prioridade (P-55 etapa 2, 30/11/2026)
    def por_em_espera(self, id_: int, motivo: str, request_id: str) -> Item:
        return self._atualizar(id_, request_id, espera=(" ".join(motivo.split())[:200] or "sem motivo dito"))

    def retomar(self, id_: int, request_id: str) -> Item:
        return self._atualizar(id_, request_id, espera="")

    def definir_prioridade(self, id_: int, prioridade: str, request_id: str) -> Item:
        return self._atualizar(id_, request_id, prioridade=prioridade)

    # ------------------------------------------------------------ etiquetas e projetos (P-55 etapas 3 e 4)
    def etiquetar(self, id_: int, por: list[str], tirar: list[str], request_id: str) -> Item:
        atual = self.item(id_)
        if atual is None:
            raise ListaErro(f"O item {id_} não existe mais.")
        novas = [e for e in atual.etiquetas if e not in tirar]
        novas += [e for e in por if e not in novas]
        return self._atualizar(id_, request_id, etiquetas=novas)

    def etiquetas_em_uso(self) -> dict[str, int]:
        """etiqueta -> quantas tarefas abertas a usam."""
        conta: dict[str, int] = {}
        for i in self.abertos():
            for e in i.etiquetas:
                conta[e] = conta.get(e, 0) + 1
        return dict(sorted(conta.items()))

    def projetos(self) -> dict[str, list[Item]]:
        """nome do projeto -> subtarefas (abertas e feitas; apagadas não contam). Ordem de criação."""
        saida: dict[str, list[Item]] = {}
        for i in sorted(self.itens(), key=lambda x: x.id):
            if i.projeto and i.status != CANCELADA:
                saida.setdefault(i.projeto, []).append(i)
        return saida

    def achar_projeto(self, busca: str) -> Optional[str]:
        """Nome exato do projeto pelas palavras ('festa' acha 'Festa da Sofia'). Nenhum ou vários = None."""
        todas = normalizar(busca).split()
        palavras = [p for p in todas if p not in _VAZIAS] or todas
        nomes = list(self.projetos())
        exato = [n for n in nomes if normalizar(n) == normalizar(busca)]
        if exato:
            return exato[0]
        achados = [n for n in nomes if palavras and all(p in normalizar(n) for p in palavras)]
        return achados[0] if len(achados) == 1 else None

    # ------------------------------------------------------------ aviso na hora (P-53, 30/11/2026)
    def para_avisar(self, agora: datetime) -> list[Item]:
        """Itens abertos de HOJE com hora que já chegou e ainda sem aviso. Atrasado de outro dia não toca:
        ele já aparece como 'atrasado' na lista e no resumo (um alarme de ontem às 3 da manhã só incomodaria).
        Item em espera também não toca: ele depende de outra coisa."""
        hoje, agora_hm = agora.date().isoformat(), f"{agora:%H:%M}"
        return [i for i in self.abertos()
                if i.hora and not i.avisado and not i.espera and i.dia == hoje and i.hora <= agora_hm]

    def marcar_avisado(self, id_: int, quando: datetime) -> None:
        def fazer(dados: dict) -> None:
            for d in dados["itens"]:
                if d["id"] == id_:
                    d["avisado"] = quando.isoformat(timespec="seconds")
        self._mudar(fazer)


def texto_lista(lista: ListaDia, hoje: date) -> str:
    """A lista como o usuário vê no Telegram: atrasados, de hoje, futuros e o que já foi feito hoje."""
    abertos = lista.abertos()
    atrasados = [i for i in abertos if i.dia < hoje.isoformat()]
    de_hoje = [i for i in abertos if i.dia == hoje.isoformat()]
    futuros = [i for i in abertos if i.dia > hoje.isoformat()]
    feitos = lista.feitos_no_dia(hoje)
    blocos = []
    if atrasados:
        blocos.append("Atrasados:\n" + "\n".join(f"• {i.texto} (de {date.fromisoformat(i.dia):%d/%m})" for i in atrasados))
    if de_hoje:
        blocos.append("Hoje:\n" + "\n".join(f"{'🔁' if i.req.startswith('rec:') else '•'} {i.texto}"
                                            for i in de_hoje))
    if futuros:
        blocos.append("Próximos dias:\n" + "\n".join(f"• {i.texto} ({date.fromisoformat(i.dia):%d/%m})" for i in futuros))
    if feitos:
        blocos.append("Feito hoje:\n" + "\n".join(f"✓ {i.texto}" for i in feitos))
    return "\n\n".join(blocos) if blocos else "A lista está vazia."


NOMES_DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def texto_dias(dias: list[int]) -> str:
    dias = sorted(set(dias))
    if dias == list(range(7)):
        return "todo dia"
    if dias == list(range(5)):
        return "dia útil"
    if dias == [5, 6]:
        return "fim de semana"
    return "toda " + ", ".join(NOMES_DIAS[d] for d in dias)


def texto_recorrentes(lista: ListaDia) -> str:
    rs = lista.recorrentes()
    if not rs:
        return "Nada se repetindo. Ex.: \"tomar remédio todo dia às 20h\"."
    linhas = [f"🔁 {r['texto']}: {texto_dias(r['dias'])}" + (f" às {r['hora']}" if r.get("hora") else "")
              for r in rs]
    return "Se repetem:\n" + "\n".join(linhas) + "\n\nPara parar: \"parar de lembrar <nome>\""


__all__ = ["ListaDia", "ListaErro", "Item", "texto_lista", "normalizar", "ABERTA", "FEITA"]
