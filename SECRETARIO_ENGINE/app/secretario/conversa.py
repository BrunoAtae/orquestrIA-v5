"""F5: a resposta à mensagem do app (`conversa_nuvem`).

1. Nível 1: regras (`regras.entender`). 1b. Preset aprovado pela pessoa (aprendizado da noite, 05/12/2026): a
   mesma frase de sempre, resolvida sem IA. 2. Se nada disso entendeu: Nível 2 (Haiku pelo Gateway), quando houver.
3. Faltou algo → pergunta (nada inventado). "Ver" (só lê, P0) → responde na hora.
4. O resto vira OUTRO pedido (filho da conversa), com o nível dele em permissions.py e o mesmo dono e espaço.
   A conversa responde o que vai ser feito; o filho grava e aparece na Central de Atividades.
O resultado leva `nivel` (quem resolveu) e `acao` (o tipo da ação): é o que o aprendizado da noite lê
(`app/aprendizado/`) para contar repetições e ver onde a IA foi chamada.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Optional

from app.core.contracts import TaskRequest, TaskType
from app.modulos.secretario_nuvem import cliente_da_nuvem
from app.secretario.interpretar_ia import InterpretacaoErro, interpretar
from app.secretario.payloads import validar as validar_sec
from app.secretario.regras import Intencao, entender
from app.secretario.repositorio import Repositorio
from app.secretario.tarefas_nuvem import fuso_do, reais, ver

NAO_ENTENDI = ("Não entendi. Pode dizer de outro jeito? Exemplos: \"me lembra de pagar a luz amanhã às 9h\", "
               "\"comprar leite e pão\", \"anota: ideia do cardápio\", \"o que tenho hoje\".")
ORIGEM_FILHO = "secretario"
_MAESTRO = re.compile(r"^\s*(?:/maestro\b|maestro\s*[,:])\s*(.*)$", re.IGNORECASE | re.DOTALL)


def pedido_ao_maestro(texto: str) -> Optional[str]:
    """"/maestro monte X" ou "Maestro, monte X" → "monte X". Outra mensagem → None (o Secretário cuida)."""
    m = _MAESTRO.match(texto or "")
    return m.group(1).strip() if m else None


def previa(tipo: TaskType, p: dict[str, Any], fuso) -> str:
    if tipo is TaskType.SEC_LEMBRETE_CRIAR:
        quando = datetime.fromisoformat(p["quando"]).astimezone(fuso).strftime("%d/%m às %H:%M")
        return f"Vou te lembrar de {p['texto']} em {quando}."
    if tipo is TaskType.SEC_ANIVERSARIO_CRIAR:
        return f"Vou anotar o aniversário de {p['nome']} ({p['dia']:02d}/{p['mes']:02d})."
    if tipo is TaskType.SEC_CONTA_CRIAR:
        venc = date.fromisoformat(p["vencimento"]).strftime("%d/%m/%Y")
        return f"Vou anotar a conta {p['descricao']}: {reais(p['centavos'])}, vence {venc}."
    if tipo is TaskType.SEC_CONTA_PAGA:
        return f"Vou marcar a conta {p.get('descricao') or p.get('id')} como paga."
    if tipo is TaskType.SEC_COMPRAS_ADICIONAR:
        return "Vou pôr na lista: " + ", ".join(p["itens"]) + "."
    if tipo is TaskType.SEC_COMPRAS_COMPREI:
        return "Vou tirar da lista: " + ", ".join(p.get("itens") or [str(p.get("id"))]) + "."
    if tipo is TaskType.SEC_NOTA_ANOTAR:
        return f"Vou anotar: {p['assunto']}."
    if tipo is TaskType.SEC_LEMBRETE_PARAR:
        return f"Vou parar de lembrar: {p.get('texto') or p.get('id')}."
    if tipo is TaskType.INT_AGENDA_CRIAR:
        return f"Vou marcar na sua agenda: {p['titulo']}."
    if tipo is TaskType.INT_SPOTIFY_TOCAR:
        if p.get("estilo"):
            return f"Vou procurar {p['estilo']} no que você ouve e tocar no Spotify."
        return f"Vou tocar {p.get('busca') or p['playlist']} no Spotify."
    if tipo is TaskType.INT_SPOTIFY_PAUSAR:
        return "Vou pausar o Spotify."
    return "Certo."


def validar(tipo: TaskType, payload: dict[str, Any]) -> dict[str, Any]:
    if tipo.value.startswith("int_"):   # F7: Agenda, Gmail e Spotify da conta do próprio usuário
        from app.integrations.payloads_nuvem import validar as validar_int
        return validar_int(tipo, payload)
    return validar_sec(tipo, payload)


class ResponderSecretario:
    """`gateway`: o Gateway de IA (F2) para o Nível 2. None = Nível 2 desligado (só regras)."""

    def __init__(self, servicos, gateway=None):
        self.servicos = servicos
        self.gateway = gateway

    def __call__(self, req: TaskRequest, texto: str) -> dict[str, Any]:
        cliente = cliente_da_nuvem(self.servicos)
        dono, espaco = req.context.dono, req.context.espaco
        agora = self.servicos.relogio()
        fuso = fuso_do(cliente, dono)
        resto = pedido_ao_maestro(texto)
        if resto is not None:
            return {**self._maestro(req, resto, agora), "nivel": "maestro"}
        intencao, nivel = entender(texto, agora, fuso), "regras"
        if intencao is None:
            from app.aprendizado.presets import achar
            achado = achar(cliente, dono, texto)
            if achado is not None:
                intencao, nivel = Intencao(achado[0], achado[1]), "preset"
        if intencao is None and self.gateway is not None:
            nivel = "haiku"
            arm = self.servicos.armazem
            from app.aprendizado.propostas import perfil_de
            try:
                intencao = interpretar(texto, dono, espaco, agora, self.gateway,
                                       registros=getattr(arm, "registros", None), op_id=req.request_id,
                                       perfil=perfil_de(cliente, dono) or "")
            except InterpretacaoErro as e:
                return {"resposta": str(e), "tipo": "falhou", "nivel": nivel}
        if intencao is None:
            return {"resposta": NAO_ENTENDI, "tipo": "nao_entendi", "nivel": nivel}
        if intencao.tipo is None:
            return {"resposta": intencao.pergunta or NAO_ENTENDI, "tipo": "pergunta", "nivel": nivel}
        payload = validar(intencao.tipo, intencao.payload)
        marca = {"nivel": nivel, "acao": intencao.tipo.value, "acao_payload": payload}
        if intencao.tipo is TaskType.SEC_VER:
            return {"resposta": ver(Repositorio(cliente), dono, payload["o_que"], fuso, agora), "tipo": "ver",
                    **marca}
        from app.integrations.payloads_nuvem import LEITURAS
        if intencao.tipo in LEITURAS:   # F7: ler a Agenda, o Gmail ou as playlists é P0 → responde na hora
            return {**self._ler_integracao(req, intencao.tipo, payload), **marca}
        filho = self.servicos.armazem.estado.criar(
            intencao.tipo, intencao.payload, origem=ORIGEM_FILHO, quando=agora, parent_id=req.request_id,
            chave_idempotencia=f"filho-de-{req.request_id}", dono=dono, espaco=espaco)
        return {"resposta": f"Certo! {previa(intencao.tipo, payload, fuso)}", "tipo": "pedido",
                "pedido": filho.request_id, **marca}

    def maestro_ligado(self) -> bool:
        cfg = self.servicos.cfg
        return self.gateway is not None and "maestro" not in cfg.modulos_desligados

    def _maestro(self, req: TaskRequest, resto: str, agora: datetime) -> dict[str, Any]:
        """F6 na nuvem: o pedido vira um plano do Maestro (filho da conversa). Executar o plano pede o OK no app."""
        if not self.maestro_ligado():
            return {"resposta": "O Maestro ainda não está ligado neste servidor.", "tipo": "falhou"}
        from app.core.router import NovoPedido
        from app.modulos.maestro import comando_maestro
        decisao = comando_maestro(resto)
        if not isinstance(decisao, NovoPedido):
            return {"resposta": decisao.texto, "tipo": "pergunta"}
        filho = self.servicos.armazem.estado.criar(
            decisao.task_type, decisao.payload, origem=ORIGEM_FILHO, quando=agora, parent_id=req.request_id,
            chave_idempotencia=f"filho-de-{req.request_id}", dono=req.context.dono, espaco=req.context.espaco)
        return {"resposta": "Certo! Pedi ao Maestro um plano. Quando ficar pronto, ele aparece em Aprovações com "
                            "quanto deve usar da sua cota do mês.", "tipo": "pedido", "pedido": filho.request_id}

    def _ler_integracao(self, req: TaskRequest, tipo: TaskType, payload: dict[str, Any]) -> dict[str, Any]:
        from app.integrations.nuvem_comum import IntegracaoNuvemErro
        modulo = (self.servicos.integracoes or {}).get("nuvem")
        if modulo is None:
            return {"resposta": "As conexões com Google e Spotify não estão ligadas neste servidor.", "tipo": "falhou"}
        leitura = req.model_copy(update={"task_type": tipo, "payload": payload})
        try:
            return {"resposta": modulo.ler_na_hora(leitura), "tipo": "ver"}
        except IntegracaoNuvemErro as e:
            registros = getattr(self.servicos.armazem, "registros", None)
            if registros is not None:
                try:   # a falha aparece na Central (sem conteúdo nem token: só a frase)
                    registros.operacao(f"{req.request_id}-{tipo.value}", req.context.dono, req.context.espaco,
                                       tipo.value, "falhou", str(e))
                except Exception:  # noqa: BLE001 - registro nunca atrapalha a resposta
                    pass
            return {"resposta": str(e), "tipo": "falhou"}


__all__ = ["ResponderSecretario", "NAO_ENTENDI", "previa"]
