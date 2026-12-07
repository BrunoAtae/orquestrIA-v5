"""Porta do motor (P-56, Fase 0, 02/12/2026): a API que o app de PC (e depois o de celular) vai usar.

A porta mostra; quem age continua sendo o motor (pedido, permissão, prova).
- `GET /vivo`: o motor está vivo? (sem senha; não mostra nenhum dado pessoal)
- `GET /tarefas`: a lista do dia, já separada nas colunas do kanban (com senha)
- `POST /tarefas/{id}/mover` (Fase 1, 02/12/2026): o cartão arrastado no app. A porta NÃO mexe na lista: ela só
  cria um pedido P1 de origem "app" (concluir, reabrir, pôr em espera ou retomar, pelo número do item), igual ao
  `main.py criar`, e espera o motor terminar (até alguns segundos) para devolver a frase do resultado. Motor
  desligado = recusa (503) e nada fica na fila. Se o motor cair sem avisar (o sinal de vida ainda parece novo),
  o pedido fica na fila, e o próprio motor o descarta se só o pegar depois de 1 minuto (PRAZO_POR_ORIGEM_S, no
  orquestrador): o cartão nunca se mexe sozinho horas depois.
- `GET /humor` e `POST /humor` (Fase 2, 02/12/2026): os últimos 30 dias com as médias (calculadas aqui) e o registro
  novo, que também vira pedido (`humor_registrar`, P1), pelo mesmo caminho do mover.
- `GET /metas`, `POST /metas`, `POST /metas/{id}/avancar` e `POST /metas/{id}/situacao` (Fase 2, 02/12/2026): as
  metas com progresso e prazo (calculados aqui) e criar, somar, concluir, arquivar ou reabrir, sempre por pedido
  (`meta_criar`, `meta_avancar`, `meta_mudar`, P1). Nada é apagado.
- `POST /financas/notificacao` e `GET /financas` (Fase 3, 02/12/2026): o celular manda a notificação do banco; a
  porta lê valor e loja, DESCARTA o texto e cria o pedido (`financas_lancar`, P1). O que não é de banco ou não é
  lançamento é descartado sem gravar nada. O GET dá o mês com os totais (calculados aqui).
- `GET /conversa` e `POST /conversa` (03/12/2026): o chat do app do PC. É a mesma conversa do Telegram e do celular
  (o chat do painel): o POST põe a mensagem na caixa do chat e o motor responde em segundos; o GET dá as últimas 25
  trocas. Por aqui NÃO se aprova (sem botões ✅/❌): aprovar é pelo Telegram ou pelo app do celular (com login).
- `GET /agenda` e `POST /agenda` (06/12/2026): a tela Agenda do app do PC. O GET junta o Google Agenda deste PC
  (lido na hora, P0), as tarefas abertas com hora e os prazos das metas ativas; sem Google, o resto aparece igual. O
  POST marca um compromisso pelo pedido de lembrete (`create_reminder`, P1: evento no Google + item na lista).
- `GET /docs`: a página automática do FastAPI, para testar no navegador (botão "Authorize" = colar a senha)

Roda num processo à parte (`main.py porta`): se a porta cair, o motor nem percebe. O único arquivo que a porta grava
no estado é o pedido novo (e a chave de idempotência dele); a lista, só o motor muda.

Proteções (as mesmas do painel, ver app/painel/servidor.py):
- escuta só em 127.0.0.1;
- Host tem que ser 127.0.0.1:<porta> ou localhost:<porta> (barra DNS rebinding);
- Origin, se vier, tem que ser a própria porta; pedido marcado como de outro site é recusado;
- os dados exigem a senha no cabeçalho Authorization (Bearer). A senha é nova a cada vez que a porta liga e fica
  em <pasta_privada>/api/senha (fora do Drive e do Git);
- GET para ler; os POST (mover, humor, metas) exigem JSON (Content-Type) com campos fechados. O app nunca escolhe
  o tipo do pedido: a porta decide pela rota (e, no mover, pela coluna de origem e de destino). Qualquer outro método recebe 405. Sem CORS.
Limite honesto: um programa ruim rodando na SUA conta do Windows consegue ler a senha.
"""
from __future__ import annotations

import hmac
import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from app.config import Config
from app.core.contracts import TERMINAIS, Status, TaskRequest, TaskType
from app.core.state_manager import EstadoErro, Estado
from app.financas.notificacao import NotificacaoBanco, marca_notificacao, payload_do_lancamento  # noqa: F401
from app.lista.lista_dia import ABERTA, FEITA, Item, ListaDia
from app.painel.servidor import estado_do_motor, nova_senha
from app.utils.time import agora

log = logging.getLogger("secretario.api")

VERSAO_API = "0.2"
DIAS_FEITAS = 7  # a coluna "feito" mostra o que foi concluído nos últimos 7 dias
ORIGEM = "app"  # pedidos criados pelo app. Fora de ORIGENS_DO_DONO: se um dia vier um P2 daqui, pede o seu ✅
ESPERA_PEDIDO_S = 10.0  # quanto o POST espera o motor terminar (o ciclo é de 2 s)
COLUNAS = ("a_fazer", "em_espera", "feito")
CABECALHOS_SEGUROS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}


def arquivo_senha(cfg: Config) -> Path:
    return cfg.pasta_privada / "api" / "senha"


# ---------------------------------------------------------------- dados (só leitura)
def coluna(item: Item) -> str:
    """Em qual coluna do kanban o item fica."""
    if item.status == FEITA:
        return "feito"
    if item.espera:
        return "em_espera"
    return "a_fazer"


def _cartao(item: Item, hoje: date) -> dict[str, Any]:
    return {"id": item.id, "texto": item.texto, "dia": item.dia, "hora": item.hora, "status": item.status,
            "coluna": coluna(item), "atrasada": item.status == ABERTA and item.dia < hoje.isoformat(),
            "prioridade": item.prioridade, "espera": item.espera, "etiquetas": list(item.etiquetas),
            "projeto": item.projeto, "feita_em": item.feita_em or ""}


def tarefas(cfg: Config, hoje: Optional[date] = None) -> dict[str, Any]:
    """Abertas (todas, inclusive atrasadas e em espera) e feitas nos últimos 7 dias. Canceladas não aparecem."""
    hoje = hoje or agora(cfg.fuso).date()
    lista = ListaDia(cfg.pasta_estado)
    corte = (hoje - timedelta(days=DIAS_FEITAS - 1)).isoformat()
    itens = [i for i in lista.itens()
             if i.status == ABERTA or (i.status == FEITA and (i.feita_em or "")[:10] >= corte)]
    itens.sort(key=lambda i: (i.status != ABERTA, i.dia, i.hora or "99:99", i.id))
    cartoes = [_cartao(i, hoje) for i in itens]
    return {"hoje": hoje.isoformat(), "total": len(cartoes),
            "colunas": {c: [x["id"] for x in cartoes if x["coluna"] == c] for c in COLUNAS},
            "tarefas": cartoes}


# ---------------------------------------------------------------- mover o cartão (Fase 1)
class Mover(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coluna: Literal["a_fazer", "em_espera", "feito"]
    # Gerada pelo app a CADA gesto (uuid). Clique repetido/reenvio = o mesmo pedido, nunca dois.
    chave: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")
    motivo: str = Field(default="", max_length=200)  # só para "em espera"; vazio = "sem motivo dito"


class MoverErro(Exception):
    def __init__(self, status: int, mensagem: str):
        super().__init__(mensagem)
        self.status, self.mensagem = status, mensagem


def pedido_de_mover(item: Optional[Item], para: str, motivo: str = "") -> tuple[TaskType, dict[str, Any]]:
    """Qual pedido faz o cartão ir para `para`. Lista fechada; o resto é recusado com a frase para a tela."""
    if item is None or item.status not in (ABERTA, FEITA):
        raise MoverErro(404, "Essa tarefa não está mais na lista. Atualize o quadro.")
    de = coluna(item)
    if de == para:
        raise MoverErro(409, "A tarefa já está nessa coluna.")
    if para == "feito":
        return TaskType.LISTA_CONCLUIR, {"ids": [item.id]}
    if de == "feito":
        if para == "a_fazer":
            return TaskType.LISTA_REABRIR, {"id": item.id}
        raise MoverErro(409, "Para pôr em espera uma tarefa feita, primeiro volte ela para \"A fazer\".")
    if para == "em_espera":
        return TaskType.LISTA_ESPERA, {"id": item.id, "motivo": motivo.strip()}
    return TaskType.LISTA_ESPERA, {"id": item.id, "retomar": True}


def esperar_fim(estado: Estado, request_id: str, ate_s: float) -> Optional[TaskRequest]:
    """Lê o pedido até ele terminar ou o tempo acabar (quem executa é o motor, noutro processo).
    O motor regrava o arquivo enquanto a porta lê (e o estado fica no Drive): leitura que tropeça é só
    "ainda não sei", nunca erro. None = não consegui ler nenhuma vez."""
    limite = time.monotonic() + ate_s
    ultimo: Optional[TaskRequest] = None
    while True:
        try:
            ultimo = estado.carregar(request_id)
        except (OSError, EstadoErro):
            pass
        if (ultimo is not None and ultimo.status in TERMINAIS) or time.monotonic() >= limite:
            return ultimo
        time.sleep(0.2)


def resposta_do_pedido(req: TaskRequest) -> dict[str, Any]:
    fim = req.status in TERMINAIS
    if req.status is Status.COMPLETED:
        msg = str((req.result or {}).get("message") or "Feito.")
    elif fim:
        msg = req.error.message if req.error else "O motor não conseguiu fazer o pedido."
    elif req.status is Status.RECEIVED:
        msg = ("O motor ainda não pegou o pedido (está ocupado?). Se não pegar em 1 minuto, o pedido é descartado "
               "sem mexer em nada.")
    else:
        msg = "O motor ainda está fazendo. O quadro se atualiza sozinho."
    return {"pedido": req.request_id, "status": req.status.value, "terminado": fim,
            "ok": req.status is Status.COMPLETED, "mensagem": msg}


def _motor_ligado(cfg: Config) -> None:
    if not estado_do_motor(cfg)["vivo"]:
        raise MoverErro(503, "O motor está desligado, então nada foi mexido. Ligue o Secretário e tente de novo.")


# Quem cria o pedido: pela porta, `pedir` (origem "app", espera o motor); pela nuvem, a ponte (origem "celular").
Fazer = Callable[[Config, TaskType, dict[str, Any], str], dict[str, Any]]


def pedir(cfg: Config, tipo: TaskType, payload: dict[str, Any], chave: str) -> dict[str, Any]:
    """Cria o pedido (origem "app") e espera o motor. Igual ao `main.py criar`: quem faz é o motor."""
    estado = Estado(cfg.pasta_estado)
    try:
        req = estado.criar(tipo, payload, origem=ORIGEM, quando=agora(cfg.fuso), chave_idempotencia=chave)
    except EstadoErro as e:
        raise MoverErro(409, str(e)) from None
    log.info("porta: pedido %s (%s) criado pelo app", req.request_id, tipo.value)
    return resposta_do_pedido(esperar_fim(estado, req.request_id, ESPERA_PEDIDO_S) or req)


def mover(cfg: Config, id_: int, corpo: Mover, fazer: Optional[Fazer] = None) -> dict[str, Any]:
    if fazer is None:
        _motor_ligado(cfg)
    item = ListaDia(cfg.pasta_estado).item(id_)
    tipo, payload = pedido_de_mover(item, corpo.coluna, corpo.motivo)
    return (fazer or pedir)(cfg, tipo, payload, f"app-mover-{corpo.chave}")


# ---------------------------------------------------------------- humor (Fase 2)
DIAS_HUMOR = 30


class NovoHumor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nota: int = Field(ge=1, le=5)
    texto: str = Field(default="", max_length=300)
    chave: str = Field(pattern=r"^[A-Za-z0-9-]{8,64}$")


def _humor_ligado(cfg: Config) -> None:
    if "humor" in cfg.modulos_desligados:
        raise MoverErro(404, "O registro de humor está desligado neste PC.")


def humor(cfg: Config, hoje: Optional[date] = None) -> dict[str, Any]:
    """Os últimos 30 dias (mais novo primeiro) e as médias de 7 e 30 dias, calculadas aqui."""
    from app.humor.registro import RegistroHumor
    hoje = hoje or agora(cfg.fuso).date()
    reg = RegistroHumor(cfg.pasta_estado)
    return {"hoje": hoje.isoformat(), "media_7": reg.media(hoje, 7), "media_30": reg.media(hoje, DIAS_HUMOR),
            "registros": [{"id": r.id, "quando": r.quando, "dia": r.dia, "nota": r.nota, "texto": r.texto}
                          for r in reg.ultimos_dias(hoje, DIAS_HUMOR)]}


def registrar_humor(cfg: Config, corpo: NovoHumor, fazer: Optional[Fazer] = None) -> dict[str, Any]:
    _humor_ligado(cfg)
    if fazer is None:
        _motor_ligado(cfg)
    return (fazer or pedir)(cfg, TaskType.HUMOR_REGISTRAR, {"nota": corpo.nota, "texto": corpo.texto.strip()},
                 f"app-humor-{corpo.chave}")


# ---------------------------------------------------------------- finanças (Fase 3)
def _financas_ligado(cfg: Config) -> None:
    if "financas" in cfg.modulos_desligados:
        raise MoverErro(404, "As finanças estão desligadas neste PC.")


def notificacao_banco(cfg: Config, corpo: NotificacaoBanco) -> dict[str, Any]:
    _financas_ligado(cfg)
    payload = payload_do_lancamento(corpo, agora(cfg.fuso).tzinfo)
    if payload is None:  # não é de banco ou não é lançamento: descarta sem gravar nada
        return {"ok": False, "terminado": True, "ignorada": True,
                "mensagem": "Notificação descartada: não é um gasto nem uma entrada de banco."}
    _motor_ligado(cfg)
    return pedir(cfg, TaskType.FINANCAS_LANCAR, payload, f"app-fin-{payload['marca']}")


def financas(cfg: Config, mes: Optional[str] = None) -> dict[str, Any]:
    """O mês (AAAA-MM; padrão: o atual): totais e categorias calculados aqui, e os lançamentos."""
    import re
    from app.financas.caderno import CadernoFinancas
    _financas_ligado(cfg)
    mes = mes or agora(cfg.fuso).strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
        raise MoverErro(422, "Mês no formato AAAA-MM (ex.: 2026-12).")
    r = CadernoFinancas(cfg.pasta_estado).resumo(mes)
    return {"mes": mes, "saidas": r.saidas, "entradas": r.entradas, "saldo": r.saldo,
            "por_categoria": [{"categoria": c, "centavos": v, "quantos": n} for c, v, n in r.por_categoria],
            "lancamentos": [{"id": x.id, "quando": x.quando, "sentido": x.sentido, "tipo": x.tipo,
                             "centavos": x.centavos, "loja": x.loja, "banco": x.banco, "categoria": x.categoria,
                             "origem": x.origem} for x in r.lancamentos]}


# ---------------------------------------------------------------- metas (Fase 2)
_CHAVE = r"^[A-Za-z0-9-]{8,64}$"


class NovaMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str = Field(min_length=1, max_length=120)
    alvo: Optional[float] = Field(default=None, gt=0, le=1_000_000_000)
    unidade: str = Field(default="", max_length=20)
    prazo: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    chave: str = Field(pattern=_CHAVE)


class AvancoMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    valor: float = Field(ge=-1_000_000_000, le=1_000_000_000)
    nota: str = Field(default="", max_length=200)
    chave: str = Field(pattern=_CHAVE)


class SituacaoMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    situacao: Literal["ativa", "concluida", "arquivada"]
    chave: str = Field(pattern=_CHAVE)


def _metas_ligado(cfg: Config) -> None:
    if "metas" in cfg.modulos_desligados:
        raise MoverErro(404, "As metas estão desligadas neste PC.")


def _meta_json(m, hoje: date) -> dict[str, Any]:
    return {"id": m.id, "titulo": m.titulo, "alvo": m.alvo, "unidade": m.unidade, "prazo": m.prazo,
            "situacao": m.situacao, "criada_em": m.criada_em, "encerrada_em": m.encerrada_em,
            "progresso": float(m.progresso), "percentual": m.percentual, "atingida": m.atingida,
            "dias_restantes": m.dias_restantes(hoje),
            "avancos": [{"quando": a.quando, "valor": a.valor, "nota": a.nota} for a in list(m.avancos)[-5:][::-1]]}


def metas(cfg: Config, hoje: Optional[date] = None) -> dict[str, Any]:
    """Todas as metas: ativas primeiro (prazo mais perto antes), depois as encerradas (mais recentes antes).
    Progresso, porcentagem e dias que faltam são calculados aqui (script)."""
    from app.metas.caderno import ATIVA, CadernoMetas
    hoje = hoje or agora(cfg.fuso).date()
    caderno = CadernoMetas(cfg.pasta_estado)
    ativas = caderno.ativas()
    encerradas = sorted((m for m in caderno.metas() if m.situacao != ATIVA),
                        key=lambda m: (m.encerrada_em, m.id), reverse=True)
    return {"hoje": hoje.isoformat(), "metas": [_meta_json(m, hoje) for m in ativas + encerradas]}


def _meta_existente(cfg: Config, id_: int):
    from app.metas.caderno import CadernoMetas
    m = CadernoMetas(cfg.pasta_estado).meta(id_)
    if m is None:
        raise MoverErro(404, "Essa meta não existe mais. Atualize a tela.")
    return m


def criar_meta(cfg: Config, corpo: NovaMeta, fazer: Optional[Fazer] = None) -> dict[str, Any]:
    _metas_ligado(cfg)
    if fazer is None:
        _motor_ligado(cfg)
    payload = {"titulo": " ".join(corpo.titulo.split()), "alvo": corpo.alvo,
               "unidade": corpo.unidade.strip() if corpo.alvo is not None else "", "prazo": corpo.prazo}
    return (fazer or pedir)(cfg, TaskType.META_CRIAR, payload, f"app-meta-nova-{corpo.chave}")


def avancar_meta(cfg: Config, id_: int, corpo: AvancoMeta, fazer: Optional[Fazer] = None) -> dict[str, Any]:
    _metas_ligado(cfg)
    if fazer is None:
        _motor_ligado(cfg)
    m = _meta_existente(cfg, id_)
    if m.situacao != "ativa":
        raise MoverErro(409, "Essa meta está encerrada. Reabra para mexer nela.")
    if not m.tem_alvo:
        raise MoverErro(409, "Essa meta não tem número para somar: quando terminar, marque como concluída.")
    if corpo.valor == 0:
        raise MoverErro(409, "O avanço tem de ser diferente de zero.")
    return (fazer or pedir)(cfg, TaskType.META_AVANCAR, {"id": id_, "valor": corpo.valor, "nota": corpo.nota.strip()},
                 f"app-meta-avancar-{corpo.chave}")


def mudar_meta(cfg: Config, id_: int, corpo: SituacaoMeta, fazer: Optional[Fazer] = None) -> dict[str, Any]:
    _metas_ligado(cfg)
    if fazer is None:
        _motor_ligado(cfg)
    m = _meta_existente(cfg, id_)
    if m.situacao == corpo.situacao:
        raise MoverErro(409, "A meta já está nessa situação.")
    return (fazer or pedir)(cfg, TaskType.META_MUDAR, {"id": id_, "situacao": corpo.situacao},
                 f"app-meta-mudar-{corpo.chave}")


# ---------------------------------------------------------------- agenda (06/12/2026)
DIAS_AGENDA_MAX = 42  # até 6 semanas por leitura (o mês inteiro na tela cabe)


class NovoCompromisso(BaseModel):
    model_config = ConfigDict(extra="forbid")
    titulo: str = Field(min_length=1, max_length=200)
    dia: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    hora: str = Field(default="", pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")  # vazio = dia inteiro
    chave: str = Field(pattern=_CHAVE)


def _agenda_ligada(cfg: Config) -> bool:
    return "agenda" not in cfg.modulos_desligados


def google_do_pc(cfg: Config):
    """O Google Agenda deste PC (cofre do Windows). Montar não lê segredo nem acessa a rede."""
    from app.motor import integracoes_reais
    return integracoes_reais(cfg)["agenda"]


def _dia_do_evento(campo: dict, fuso) -> tuple[str, str]:
    """(AAAA-MM-DD, HH:MM) na hora deste PC; evento de dia inteiro devolve hora vazia."""
    from datetime import datetime as _dt
    if "dateTime" in campo:
        d = _dt.fromisoformat(campo["dateTime"]).astimezone(fuso)
        return d.date().isoformat(), d.strftime("%H:%M")
    return str(campo.get("date") or ""), ""


def _itens_google(google, ini: date, fim: date, fuso) -> list[dict[str, Any]]:
    """Eventos de [ini, fim). O título é dado (só aparece na tela, nunca vira ordem)."""
    from datetime import datetime as _dt, time as _t
    comeco = _dt.combine(ini, _t(0), tzinfo=fuso)
    eventos = google.eventos(comeco, _dt.combine(fim, _t(0), tzinfo=fuso), limite=250)
    itens = []
    for ev in eventos:
        dia, hora = _dia_do_evento(ev.get("start") or {}, fuso)
        dia_fim, ate = _dia_do_evento(ev.get("end") or {}, fuso)
        if not dia:
            continue
        titulo = " ".join(str(ev.get("summary") or "(sem título)").split())[:200]
        base = {"origem": "google", "id": str(ev.get("id") or ""), "titulo": titulo}
        if hora:
            if not ini.isoformat() <= dia < fim.isoformat():
                continue
            itens.append({**base, "dia": dia, "hora": hora, "ate": ate if dia_fim == dia else "", "dia_todo": False})
            continue
        # dia inteiro: o fim do Google é exclusivo; um evento de vários dias aparece em cada dia da janela
        d = max(date.fromisoformat(dia), ini)
        ultimo = min(date.fromisoformat(dia_fim) if dia_fim else d + timedelta(days=1), fim)
        while d < ultimo:
            itens.append({**base, "dia": d.isoformat(), "hora": "", "ate": "", "dia_todo": True})
            d += timedelta(days=1)
    return itens


def _itens_do_motor(cfg: Config, ini: date, fim: date, ids_google: set[str]) -> list[dict[str, Any]]:
    """Tarefas abertas com hora e prazos de metas ativas, dentro de [ini, fim)."""
    from app.integrations.calendar import id_evento
    a, b = ini.isoformat(), fim.isoformat()
    itens = []
    for i in ListaDia(cfg.pasta_estado).itens():
        if i.status != ABERTA or not i.hora or not (a <= i.dia < b):
            continue
        if i.req and id_evento(i.req) in ids_google:  # lembrete: o mesmo evento já veio do Google
            continue
        itens.append({"origem": "tarefa", "id": str(i.id), "titulo": i.texto, "dia": i.dia, "hora": i.hora,
                      "ate": "", "dia_todo": False})
    if "metas" not in cfg.modulos_desligados:
        from app.metas.caderno import CadernoMetas
        for m in CadernoMetas(cfg.pasta_estado).ativas():
            if m.prazo and a <= m.prazo < b:
                itens.append({"origem": "meta", "id": str(m.id), "titulo": f"Prazo da meta: {m.titulo}",
                              "dia": m.prazo, "hora": "", "ate": "", "dia_todo": True})
    return itens


def agenda(cfg: Config, de: Optional[str] = None, dias: int = 7, google=None,
           hoje: Optional[date] = None) -> dict[str, Any]:
    """A agenda de `dias` dias a partir de `de` (padrão: hoje): Google Agenda + tarefas com hora + prazos de metas.
    Se o Google falhar ou não estiver conectado, o resto aparece do mesmo jeito e `google` diz o porquê."""
    from app.integrations.base import IntegracaoErro
    fuso = agora(cfg.fuso).tzinfo
    hoje = hoje or agora(cfg.fuso).date()
    if not 1 <= dias <= DIAS_AGENDA_MAX:
        raise MoverErro(422, f"De 1 a {DIAS_AGENDA_MAX} dias por vez.")
    try:
        ini = date.fromisoformat(de) if de else hoje
    except ValueError:
        raise MoverErro(422, "Data no formato AAAA-MM-DD (ex.: 2026-12-06).") from None
    fim = ini + timedelta(days=dias)
    situacao, frase, do_google = "ok", "", []
    if not _agenda_ligada(cfg):
        situacao, frase = "desligada", "A agenda do Google está desligada neste PC."
    else:
        try:
            google = google if google is not None else google_do_pc(cfg)
            if not google.conectada():
                situacao, frase = "desconectado", "O Google não está conectado neste PC. Conecte para ver seus compromissos."
            else:
                do_google = _itens_google(google, ini, fim, fuso)
        except IntegracaoErro as e:
            log.warning("porta: falha ao ler o Google Agenda (%s)", e.codigo)
            situacao, frase = "erro", "Não consegui ler o Google Agenda agora. Mostrando só o que está no motor."
    itens = do_google + _itens_do_motor(cfg, ini, fim, {x["id"] for x in do_google})
    itens.sort(key=lambda x: (x["dia"], not x["dia_todo"], x["hora"], x["titulo"]))
    return {"hoje": hoje.isoformat(), "de": ini.isoformat(), "ate": (fim - timedelta(days=1)).isoformat(),
            "google": {"situacao": situacao, "frase": frase}, "itens": itens}


def criar_compromisso(cfg: Config, corpo: NovoCompromisso, fazer: Optional[Fazer] = None,
                      hoje: Optional[date] = None) -> dict[str, Any]:
    """Vira o pedido de lembrete (P1): evento no Google Agenda (com alarme) + item com hora na lista do dia.
    O id do evento sai do pedido, então tocar duas vezes nunca cria dois compromissos."""
    try:
        dia = date.fromisoformat(corpo.dia)
    except ValueError:
        raise MoverErro(422, "Esse dia não existe.") from None
    if dia < (hoje or agora(cfg.fuso).date()):
        raise MoverErro(409, "Esse dia já passou. Escolha hoje ou um dia mais para a frente.")
    if fazer is None:
        _motor_ligado(cfg)
    payload = {"description": " ".join(corpo.titulo.split()), "date": dia.isoformat(), "time": corpo.hora}
    return (fazer or pedir)(cfg, TaskType.CREATE_REMINDER, payload, f"app-agenda-{corpo.chave}")


# ---------------------------------------------------------------- chat (03/12/2026)
class TeclaPlayer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tecla: Literal["play_pause", "proxima", "anterior"]


class NovaMensagem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    texto: str = Field(min_length=1, max_length=2000)
    chave: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")  # vira o nome do arquivo e o id da mensagem


def _chat_ligado(cfg: Config) -> None:
    if not cfg.painel_chat:
        raise MoverErro(409, "O chat está desligado neste PC (painel_chat = false).")


def conversa(cfg: Config) -> dict[str, Any]:
    """A mesma conversa do Telegram e do celular (as últimas 25 trocas). Por aqui não se aprova: sem ✅/❌."""
    from app.painel.chat import TROCAS_NA_NUVEM, arquivo_conversa, trecho
    from app.utils.arquivos import ler_json
    _chat_ligado(cfg)
    arq = arquivo_conversa(cfg)
    d = ler_json(arq) if arq.exists() else {}
    return {"mensagens": trecho(list(d.get("mensagens") or []), TROCAS_NA_NUVEM, com_aprovar=False),
            "pensando": bool(d.get("pensando"))}


def mandar_mensagem(cfg: Config, corpo: NovaMensagem) -> dict[str, Any]:
    """Põe a mensagem na caixa do chat (a mesma pasta do painel). Quem responde é o motor, em segundos."""
    from app.painel.chat import pasta_entrada
    from app.utils.arquivos import gravar_atomico, para_json
    _chat_ligado(cfg)
    _motor_ligado(cfg)
    pasta = pasta_entrada(cfg)
    pasta.mkdir(parents=True, exist_ok=True)
    gravar_atomico(pasta / f"{corpo.chave}.json", para_json({"id": corpo.chave, "texto": corpo.texto.strip()}))
    return {"ok": True, "id": corpo.chave}


# ---------------------------------------------------------------- app
def criar_app(cfg: Config, porta: int, senha: str, player=None, google=None) -> FastAPI:
    """`player`: o PlayerPC (app/api/player_pc.py); None = o de verdade. Nos testes, um com janela e teclado falsos.
    `google`: o Google Agenda da tela Agenda; None = o deste PC (cofre do Windows). Nos testes, um falso."""
    if player is None:
        from app.api.player_pc import PlayerPC
        player = PlayerPC()
    app = FastAPI(title="Porta do motor (OrquestrIA v3)", version=VERSAO_API,
                  description="Lê a lista e, para mover um cartão, cria um pedido para o motor. "
                              "Os dados pedem a senha de <pasta_privada>/api/senha (botão Authorize).")
    hosts = {f"127.0.0.1:{porta}", f"localhost:{porta}"}
    origens = {f"http://{h}" for h in hosts}
    portador = HTTPBearer(auto_error=False, description="A senha que está em <pasta_privada>/api/senha")

    @app.middleware("http")
    async def procedencia(request: Request, chamar_proximo):
        motivo = None
        if (request.headers.get("host") or "").lower() not in hosts:
            motivo = "endereço não é este computador"
        elif (o := request.headers.get("origin")) is not None and o.lower() not in origens:
            motivo = "pedido vindo de outro site"
        elif (request.headers.get("sec-fetch-site") or "").lower() == "cross-site":
            motivo = "pedido vindo de outro site"
        if motivo:
            resp = JSONResponse({"erro": motivo}, status_code=403)
        else:
            resp = await chamar_proximo(request)
        for k, v in CABECALHOS_SEGUROS.items():
            resp.headers[k] = v
        return resp

    def com_senha(cred: Optional[HTTPAuthorizationCredentials] = Depends(portador)) -> None:
        if cred is None or not hmac.compare_digest(cred.credentials.encode(), senha.encode()):
            raise HTTPException(status_code=401, detail="sem a senha da porta")

    @app.get("/vivo", summary="O motor está vivo?")
    def vivo() -> dict[str, Any]:
        m = estado_do_motor(cfg)
        return {"porta": "ok", "versao": VERSAO_API, "motor_vivo": m["vivo"], "sinal_de_vida_ha_s": m["batida_ha_s"]}

    @app.get("/tarefas", summary="Lista do dia, separada nas colunas do kanban", dependencies=[Depends(com_senha)])
    def listar_tarefas() -> dict[str, Any]:
        try:
            return tarefas(cfg)
        except (OSError, ValueError) as e:
            log.exception("porta: falha ao ler a lista do dia")
            raise HTTPException(status_code=500, detail=f"não consegui ler a lista ({type(e).__name__})") from None

    def _escrever(request: Request, fazer) -> dict[str, Any]:
        """Toda escrita: corpo em JSON e a frase certa em cada erro. Quem faz é sempre o motor (pedido)."""
        tipo = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if tipo != "application/json":
            raise HTTPException(status_code=415, detail="mande o corpo em JSON")
        try:
            return fazer()
        except MoverErro as e:
            raise HTTPException(status_code=e.status, detail=e.mensagem) from None
        except (OSError, ValueError) as e:
            log.exception("porta: falha ao criar o pedido (%s)", request.url.path)
            raise HTTPException(status_code=500, detail=f"não consegui criar o pedido ({type(e).__name__})") from None

    @app.post("/tarefas/{id_}/mover", summary="Mover o cartão (vira um pedido para o motor)",
              dependencies=[Depends(com_senha)])
    def mover_cartao(id_: int, corpo: Mover, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: mover(cfg, id_, corpo))

    @app.get("/humor", summary="Humor dos últimos 30 dias e as médias", dependencies=[Depends(com_senha)])
    def ler_humor() -> dict[str, Any]:
        try:
            _humor_ligado(cfg)
            return humor(cfg)
        except MoverErro as e:
            raise HTTPException(status_code=e.status, detail=e.mensagem) from None
        except (OSError, ValueError) as e:
            log.exception("porta: falha ao ler o humor")
            raise HTTPException(status_code=500, detail=f"não consegui ler o humor ({type(e).__name__})") from None

    @app.get("/financas", summary="Finanças do mês (centavos), por categoria", dependencies=[Depends(com_senha)])
    def ler_financas(mes: Optional[str] = None) -> dict[str, Any]:
        try:
            return financas(cfg, mes)
        except MoverErro as e:
            raise HTTPException(status_code=e.status, detail=e.mensagem) from None
        except (OSError, ValueError) as e:
            log.exception("porta: falha ao ler as finanças")
            raise HTTPException(status_code=500, detail=f"não consegui ler as finanças ({type(e).__name__})") from None

    @app.post("/financas/notificacao", summary="Notificação do banco (celular): vira gasto ou é descartada",
              dependencies=[Depends(com_senha)])
    def nova_notificacao(corpo: NotificacaoBanco, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: notificacao_banco(cfg, corpo))

    @app.post("/humor", summary="Registrar o humor (vira um pedido para o motor)", dependencies=[Depends(com_senha)])
    def novo_humor(corpo: NovoHumor, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: registrar_humor(cfg, corpo))

    @app.get("/metas", summary="Metas com progresso e prazo", dependencies=[Depends(com_senha)])
    def ler_metas() -> dict[str, Any]:
        try:
            _metas_ligado(cfg)
            return metas(cfg)
        except MoverErro as e:
            raise HTTPException(status_code=e.status, detail=e.mensagem) from None
        except (OSError, ValueError) as e:
            log.exception("porta: falha ao ler as metas")
            raise HTTPException(status_code=500, detail=f"não consegui ler as metas ({type(e).__name__})") from None

    @app.post("/metas", summary="Criar uma meta (vira um pedido para o motor)", dependencies=[Depends(com_senha)])
    def nova_meta(corpo: NovaMeta, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: criar_meta(cfg, corpo))

    @app.post("/metas/{id_}/avancar", summary="Somar no progresso de uma meta (vira um pedido)",
              dependencies=[Depends(com_senha)])
    def avancar(id_: int, corpo: AvancoMeta, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: avancar_meta(cfg, id_, corpo))

    @app.post("/metas/{id_}/situacao", summary="Concluir, arquivar ou reabrir uma meta (vira um pedido)",
              dependencies=[Depends(com_senha)])
    def situacao_meta(id_: int, corpo: SituacaoMeta, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: mudar_meta(cfg, id_, corpo))

    @app.get("/conversa", summary="O chat (mesma conversa do Telegram): as últimas 25 trocas",
             dependencies=[Depends(com_senha)])
    def ler_conversa() -> dict[str, Any]:
        try:
            return conversa(cfg)
        except MoverErro as e:
            raise HTTPException(status_code=e.status, detail=e.mensagem) from None
        except (OSError, ValueError) as e:
            log.exception("porta: falha ao ler a conversa")
            raise HTTPException(status_code=500, detail=f"não consegui ler a conversa ({type(e).__name__})") from None

    @app.post("/conversa", summary="Mandar uma mensagem ao Secretário (o motor responde no chat)",
              dependencies=[Depends(com_senha)])
    def nova_mensagem(corpo: NovaMensagem, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: mandar_mensagem(cfg, corpo))

    @app.get("/agenda", summary="Agenda: Google Agenda + tarefas com hora + prazos de metas",
             dependencies=[Depends(com_senha)])
    def ler_agenda(de: Optional[str] = None, dias: int = 7) -> dict[str, Any]:
        try:
            return agenda(cfg, de, dias, google=google)
        except MoverErro as e:
            raise HTTPException(status_code=e.status, detail=e.mensagem) from None
        except (OSError, ValueError) as e:
            log.exception("porta: falha ao ler a agenda")
            raise HTTPException(status_code=500, detail=f"não consegui ler a agenda ({type(e).__name__})") from None

    @app.post("/agenda", summary="Marcar um compromisso (vira um pedido de lembrete para o motor)",
              dependencies=[Depends(com_senha)])
    def novo_compromisso(corpo: NovoCompromisso, request: Request) -> dict[str, Any]:
        return _escrever(request, lambda: criar_compromisso(cfg, corpo))

    # 05/12/2026: player do cartão "Tocando agora". A tecla vai direto (sem pedido): ver app/api/player_pc.py
    @app.get("/spotify/agora", summary="O que o Spotify deste PC está tocando agora", dependencies=[Depends(com_senha)])
    def spotify_agora() -> dict[str, Any]:
        return player.agora()

    @app.post("/spotify/tecla", summary="Anterior, pausar/tocar ou próxima no Spotify deste PC",
              dependencies=[Depends(com_senha)])
    def spotify_tecla(corpo: TeclaPlayer, request: Request) -> dict[str, Any]:
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(status_code=415, detail="mande o corpo em JSON")
        return player.tecla(corpo.tecla)

    return app


def vaga_livre(porta: int, host: str = "127.0.0.1") -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, porta))
        except OSError:
            return False
    return True


def servir(cfg: Config, porta: Optional[int] = None) -> int:
    import uvicorn
    porta = cfg.api_porta if porta is None else porta
    # vaga ocupada (outra porta ligada): sai ANTES de trocar a senha, senão o app perde a porta que funciona
    if not vaga_livre(porta):
        print(f"A porta do motor não ligou: a porta {porta} já está em uso.")
        return 3
    senha = nova_senha(cfg, arquivo_senha(cfg))
    app = criar_app(cfg, porta, senha)
    print(f"Porta do motor em http://127.0.0.1:{porta}/docs. Senha em {arquivo_senha(cfg)}. "
          "Ctrl+C para parar.")
    try:
        uvicorn.run(app, host="127.0.0.1", port=porta, log_level="warning", server_header=False)
    except OSError as e:
        print(f"A porta do motor não ligou: a porta {porta} está em uso ({e}).")
        return 3
    return 0
