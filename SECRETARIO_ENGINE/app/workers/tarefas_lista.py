"""Tarefas da lista do dia. Todas mexem só em `07_SISTEMA_DADOS/lista_dia.json`.

| Tipo | Nível | Prova |
|---|---|---|
| lista_ver | P0 | leitura do arquivo |
| lista_adicionar | P1 | os itens deste pedido estão no arquivo |
| lista_concluir / lista_reabrir / lista_adiar | P1 | o item está no estado novo, marcado por este pedido |
| lista_apagar | P1 | o item está 'cancelada' (fora da lista, ainda no arquivo), marcado por este pedido |

Item não achado ou ambíguo: o pedido falha SEM mexer em nada e a mensagem diz quais itens existem.
Queda no meio: refazer é seguro (cada mudança é marcada com o request_id e não se repete).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.contracts import Evidence, TaskRequest
from app.lista.etiquetas import extrair as extrair_etiquetas
from app.lista.etiquetas import limpar_nome as limpar_etiqueta
from app.lista.etiquetas import mostrar as mostrar_etiquetas
from app.lista.hoje import barra
from app.lista.lista_dia import ABERTA, CANCELADA, FEITA, ListaDia, ListaErro, texto_lista
from app.lista.prioridade import EMOJI, NOME
from app.lista.prioridade import extrair as extrair_prioridade
from app.workers.executor import Contexto


def _dia(texto: str, padrao: date) -> date:
    return date.fromisoformat(texto) if texto else padrao


def _iso_ou_vazio(v: str) -> str:
    if v:
        date.fromisoformat(v)
    return v


class PayloadVer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pergunta_quais: bool = False


class PayloadAdicionar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    itens: list[str] = Field(min_length=1, max_length=20)
    dia: str = ""  # AAAA-MM-DD; vazio = hoje
    projeto: str = Field(default="", max_length=80)  # subtarefas de um projeto (P-55 etapa 4)

    @field_validator("itens")
    @classmethod
    def _textos(cls, v: list[str]) -> list[str]:
        limpos = [t.strip() for t in v if t and t.strip()]
        if not limpos:
            raise ValueError("nenhum item com texto")
        return limpos

    @field_validator("dia")
    @classmethod
    def _d(cls, v: str) -> str:
        return _iso_ou_vazio(v)


class PayloadConcluir(BaseModel):
    model_config = ConfigDict(extra="forbid")
    buscas: list[str] = Field(default_factory=list, max_length=20)
    ids: list[int] = Field(default_factory=list, max_length=20)  # botão ☑️ do Telegram (P-55 etapa 5)

    @model_validator(mode="after")
    def _algum(self):
        if not self.ids and not [b for b in self.buscas if b.strip()]:
            raise ValueError("diga qual item")
        return self


def _por_ids(lista: ListaDia, ids: list[int]) -> dict:
    """Itens abertos pelo número (botão). Já feito ou apagado: explica e não mexe em nada."""
    alvos = {}
    for n in ids:
        item = lista.item(n)
        if item is None or item.status != ABERTA:
            nome = f"\"{item.texto}\"" if item is not None else "Esse item"
            raise ListaErro(f"{nome} já não está aberto (já foi feito ou saiu da lista).")
        alvos[item.id] = item
    return alvos


def _progresso(lista: ListaDia, mexidos: list) -> str:
    """Linha '📁 Festa ▰▰▱ 2/3' de cada projeto tocado; 🎉 quando termina."""
    partes = []
    for nome in dict.fromkeys(i.projeto for i in mexidos if i.projeto):
        itens = lista.projetos().get(nome, [])
        k = sum(1 for i in itens if i.status == FEITA)
        fim = " 🎉 projeto concluído!" if itens and k == len(itens) else ""
        partes.append(f"📁 {nome} {barra(k, len(itens))} {k}/{len(itens)}{fim}")
    return ("\n" + "\n".join(partes)) if partes else ""


def _uma_forma(busca: str, id_: int) -> None:
    if not busca.strip() and not id_:
        raise ValueError("diga qual item")
    if busca.strip() and id_:
        raise ValueError("use a busca OU o número do item, não os dois")


class PayloadBusca(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busca: str = Field(default="", max_length=200)
    id: int = Field(default=0, ge=0)  # número do cartão (app, P-56 Fase 1): sem busca por palavras

    @model_validator(mode="after")
    def _algum(self):
        _uma_forma(self.busca, self.id)
        return self


class PayloadAdiar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busca: str = Field(min_length=1, max_length=200)
    para: str = ""  # AAAA-MM-DD; vazio = amanhã

    @field_validator("para")
    @classmethod
    def _d(cls, v: str) -> str:
        return _iso_ou_vazio(v)


class _Base:
    def __init__(self, lista: ListaDia, hoje: Callable[[], date]):
        self.lista, self.hoje = lista, hoje


class TarefaListaVer(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadVer.model_validate(req.payload)
        corpo = texto_lista(self.lista, self.hoje())
        if p.pergunta_quais:
            corpo = "Tudo o quê? Me diga o que você fez (ex.: \"fiz o pix e o boleto\"). Nada foi fechado.\n\n" + corpo
        return {"message": corpo, "abertos": len(self.lista.abertos())}

    def verificar(self, req, resultado, ctx) -> Evidence:
        return Evidence(verified=isinstance(resultado.get("abertos"), int), verification_method="leitura_lista_dia")


class TarefaListaAdicionar(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadAdicionar.model_validate(req.payload)
        dia = _dia(p.dia, self.hoje())
        textos, prios, tags = [], [], []
        for bruto in p.itens:
            sem_tag, etq = extrair_etiquetas(bruto)  # "lavar o quintal #casa" -> ("lavar o quintal", ["casa"])
            texto, prio = extrair_prioridade(sem_tag)  # "urgente pagar boleto" -> ("pagar boleto", "alta")
            textos.append(texto)
            prios.append(prio)
            tags.append(etq)
        projeto = ""
        if p.projeto.strip():  # mesmo projeto escrito de outro jeito ("festa" / "Festa") cai no que já existe
            projeto = self.lista.achar_projeto(p.projeto) or " ".join(p.projeto.split())
        itens = self.lista.do_pedido(req.request_id) or self.lista.adicionar(
            textos, dia, req.request_id, ctx.relogio(), prioridades=prios, etiquetas=tags, projeto=projeto)
        quando = "hoje" if dia == self.hoje() else f"{dia:%d/%m}"
        lista_txt = "; ".join((EMOJI[i.prioridade] + " " if i.prioridade else "") + i.texto
                              + mostrar_etiquetas(i.etiquetas) for i in itens)
        if projeto:
            todos = self.lista.projetos().get(projeto, [])
            k = sum(1 for i in todos if i.status == FEITA)
            msg = (f"📁 {projeto}: {lista_txt}\n{barra(k, len(todos))} {k}/{len(todos)}"
                   f" · \"projeto {projeto}\" mostra tudo")
        else:
            msg = f"Anotei na lista ({quando}): {lista_txt}"
        return {"message": msg, "ids": [i.id for i in itens]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        p = PayloadAdicionar.model_validate(req.payload)
        achados = self.lista.do_pedido(req.request_id)
        ok = len(achados) == len(p.itens) and all(i.status == ABERTA for i in achados)
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": [i.id for i in achados]})


def _ja_feito_por(lista: ListaDia, request_id: str, status: str) -> list:
    return [i for i in lista.itens() if i.ultimo_req == request_id and i.status == status]


class TarefaListaConcluir(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadConcluir.model_validate(req.payload)
        feitos = _ja_feito_por(self.lista, req.request_id, FEITA)
        if not feitos:  # resolve TODAS as buscas antes de mexer: uma ambígua = nada muda
            alvos = _por_ids(self.lista, p.ids)
            for b in p.buscas:
                item = self.lista.achar_um(b)
                alvos[item.id] = item
            feitos = [self.lista.concluir(i, req.request_id, ctx.relogio()) for i in alvos]
        restam = len(self.lista.abertos())
        return {"message": "Feito: " + "; ".join(i.texto for i in feitos) + f". Faltam {restam} na lista"
                           + _progresso(self.lista, feitos), "ids": [i.id for i in feitos]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        itens = [self.lista.item(i) for i in resultado["ids"]]
        ok = bool(itens) and all(i is not None and i.status == FEITA and i.ultimo_req == req.request_id for i in itens)
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": resultado["ids"]})


class TarefaListaApagar(_Base):
    """'/apagar pão': tira da lista sem marcar feito (pedido da Renata, 29/11/2026). Procura nos abertos;
    se não achar, nos feitos. Resolve TODAS as buscas antes de mexer: uma ambígua = nada muda."""

    def _achar(self, busca: str):
        achados = self.lista.buscar(busca, ABERTA) or self.lista.buscar(busca, FEITA)
        return achados[0] if len(achados) == 1 else self.lista.achar_um(busca)  # 0 ou 2+: explica e para

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadConcluir.model_validate(req.payload)
        feitos = _ja_feito_por(self.lista, req.request_id, CANCELADA)
        if not feitos:
            alvos = _por_ids(self.lista, p.ids)
            for b in p.buscas:
                item = self._achar(b)
                alvos[item.id] = item
            feitos = [self.lista.apagar(i, req.request_id) for i in alvos]
        restam = len(self.lista.abertos())
        return {"message": "Apaguei da lista: " + "; ".join(i.texto for i in feitos) + f". Faltam {restam} na lista",
                "ids": [i.id for i in feitos]}

    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx: Contexto) -> Evidence:
        itens = [self.lista.item(i) for i in resultado["ids"]]
        ok = bool(itens) and all(i is not None and i.status == CANCELADA and i.ultimo_req == req.request_id
                                 for i in itens)
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": resultado["ids"]})


class TarefaListaReabrir(_Base):
    """'não fiz o X'. Pelo número (cartão arrastado de 'Feito' para 'A fazer' no app) também tira a espera,
    para o cartão cair em 'A fazer' e não voltar para 'Em espera'."""

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadBusca.model_validate(req.payload)
        feitos = _ja_feito_por(self.lista, req.request_id, ABERTA)
        if feitos:
            item = feitos[0]
        elif p.id:
            alvo = self.lista.item(p.id)
            if alvo is None or alvo.status != FEITA:
                nome = f"\"{alvo.texto}\"" if alvo is not None else "Esse item"
                raise ListaErro(f"{nome} não está feito: não há o que reabrir.")
            item = self.lista.reabrir(alvo.id, req.request_id, tirar_espera=True)
        else:
            item = self.lista.reabrir(self.lista.achar_um(p.busca, FEITA).id, req.request_id)
        return {"message": f"Reabri: {item.texto}", "ids": [item.id]}

    def verificar(self, req, resultado, ctx) -> Evidence:
        item = self.lista.item(resultado["ids"][0])
        ok = item is not None and item.status == ABERTA and item.ultimo_req == req.request_id
        if ok and req.payload.get("id"):
            ok = not item.espera
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": resultado["ids"]})


class TarefaListaAdiar(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadAdiar.model_validate(req.payload)
        novo = _dia(p.para, self.hoje() + timedelta(days=1))
        if novo < self.hoje():
            raise ListaErro("Não dá para adiar para uma data que já passou.")
        feitos = [i for i in self.lista.itens() if i.ultimo_req == req.request_id]
        item = feitos[0] if feitos else self.lista.adiar(self.lista.achar_um(p.busca).id, novo, req.request_id)
        return {"message": f"Adiei para {date.fromisoformat(item.dia):%d/%m}: {item.texto}", "ids": [item.id],
                "dia": item.dia}

    def verificar(self, req, resultado, ctx) -> Evidence:
        item = self.lista.item(resultado["ids"][0])
        ok = item is not None and item.dia == resultado["dia"] and item.ultimo_req == req.request_id
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": resultado["ids"]})


class PayloadEspera(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busca: str = Field(default="", max_length=200)
    id: int = Field(default=0, ge=0)  # número do cartão (app, P-56 Fase 1)
    motivo: str = Field(default="", max_length=200)
    retomar: bool = False

    @model_validator(mode="after")
    def _algum(self):
        _uma_forma(self.busca, self.id)
        return self


class TarefaListaEspera(_Base):
    """⏸️ Em espera (P-55 etapa 2): o item continua aberto, sai de 'pendentes' e não toca aviso de hora."""

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadEspera.model_validate(req.payload)
        feitos = [i for i in self.lista.itens() if i.ultimo_req == req.request_id]
        if feitos:
            item = feitos[0]
        elif p.id:
            alvo = self.lista.item(p.id)
            if alvo is None or alvo.status != ABERTA:
                nome = f"\"{alvo.texto}\"" if alvo is not None else "Esse item"
                raise ListaErro(f"{nome} já não está aberto (já foi feito ou saiu da lista).")
            if p.retomar and not alvo.espera:
                raise ListaErro(f"\"{alvo.texto}\" não estava em espera.")
            item = (self.lista.retomar(alvo.id, req.request_id) if p.retomar
                    else self.lista.por_em_espera(alvo.id, p.motivo, req.request_id))
        elif p.retomar:
            em_espera = [i for i in self.lista.buscar(p.busca) if i.espera]
            alvo = em_espera[0] if len(em_espera) == 1 else self.lista.achar_um(p.busca)
            if not alvo.espera:
                raise ListaErro(f"\"{alvo.texto}\" não estava em espera.")
            item = self.lista.retomar(alvo.id, req.request_id)
        else:
            item = self.lista.por_em_espera(self.lista.achar_um(p.busca).id, p.motivo, req.request_id)
        if p.retomar:
            return {"message": f"▶️ Voltou para as pendentes: {item.texto}", "ids": [item.id], "espera": ""}
        return {"message": f"⏸️ Em espera: {item.texto} ‹{item.espera}›. Quando puder seguir, me diga "
                           f"\"retoma {item.texto}\"", "ids": [item.id], "espera": item.espera}

    def verificar(self, req, resultado, ctx) -> Evidence:
        item = self.lista.item(resultado["ids"][0])
        ok = item is not None and item.ultimo_req == req.request_id and item.espera == resultado["espera"]
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": resultado["ids"]})


class PayloadPrioridade(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busca: str = Field(min_length=1, max_length=200)
    prioridade: str = Field(pattern="^(alta|media|baixa|)$")


class TarefaListaPrioridade(_Base):
    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadPrioridade.model_validate(req.payload)
        feitos = [i for i in self.lista.itens() if i.ultimo_req == req.request_id]
        item = feitos[0] if feitos else self.lista.definir_prioridade(self.lista.achar_um(p.busca).id, p.prioridade,
                                                                     req.request_id)
        if not item.prioridade:
            return {"message": f"Tirei a prioridade: {item.texto}", "ids": [item.id], "prioridade": ""}
        return {"message": f"{EMOJI[item.prioridade]} Prioridade {NOME[item.prioridade]}: {item.texto}",
                "ids": [item.id], "prioridade": item.prioridade}

    def verificar(self, req, resultado, ctx) -> Evidence:
        item = self.lista.item(resultado["ids"][0])
        ok = item is not None and item.ultimo_req == req.request_id and item.prioridade == resultado["prioridade"]
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": resultado["ids"]})


class PayloadEtiqueta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    busca: str = Field(min_length=1, max_length=200)
    etiquetas: list[str] = Field(min_length=1, max_length=10)
    tirar: bool = False


class TarefaListaEtiqueta(_Base):
    """#etiqueta numa tarefa que já existe (P-55 etapa 3): '/etiqueta pagar boleto | brisa'.
    Só põe a etiqueta que ela escreveu; nenhuma é criada sozinha."""

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadEtiqueta.model_validate(req.payload)
        nomes = [n for n in dict.fromkeys(limpar_etiqueta(e) for e in p.etiquetas) if n]
        if not nomes:
            raise ListaErro("Qual etiqueta? Exemplo: /etiqueta pagar boleto | casa")
        feitos = [i for i in self.lista.itens() if i.ultimo_req == req.request_id]
        if feitos:
            item = feitos[0]
        else:
            alvo = self.lista.achar_um(p.busca)
            item = self.lista.etiquetar(alvo.id, [] if p.tirar else nomes, nomes if p.tirar else [],
                                        req.request_id)
        acao = "Tirei" if p.tirar else "🏷️ Etiqueta"
        agora = f"\nAgora: {' '.join('#' + e for e in item.etiquetas)}" if item.etiquetas else ""
        return {"message": f"{acao} {' '.join('#' + n for n in nomes)}: {item.texto}{agora}",
                "ids": [item.id], "etiquetas": list(item.etiquetas)}

    def verificar(self, req, resultado, ctx) -> Evidence:
        item = self.lista.item(resultado["ids"][0])
        ok = (item is not None and item.ultimo_req == req.request_id
              and list(item.etiquetas) == resultado["etiquetas"])
        return Evidence(verified=ok, verification_method="leitura_lista_dia", details={"ids": resultado["ids"]})


def tarefas_lista(lista: ListaDia, hoje: Callable[[], date]) -> dict:
    from app.core.contracts import TaskType as T
    return {T.LISTA_VER: TarefaListaVer(lista, hoje), T.LISTA_ADICIONAR: TarefaListaAdicionar(lista, hoje),
            T.LISTA_CONCLUIR: TarefaListaConcluir(lista, hoje), T.LISTA_REABRIR: TarefaListaReabrir(lista, hoje),
            T.LISTA_ADIAR: TarefaListaAdiar(lista, hoje), T.LISTA_APAGAR: TarefaListaApagar(lista, hoje),
            T.LISTA_ESPERA: TarefaListaEspera(lista, hoje), T.LISTA_PRIORIDADE: TarefaListaPrioridade(lista, hoje),
            T.LISTA_ETIQUETA: TarefaListaEtiqueta(lista, hoje)}


__all__ = ["tarefas_lista", "ListaErro"]
