"""Permissões P0/P1/P2 fixas por tipo de tarefa (Vault: 00_SISTEMA/PERMISSOES.md).

Quem decide é este código, nunca o modelo. Nas fases 1 a 7 não há escada: cada tipo tem um nível fixo.

Aprovação (P2, ou pedido de ajuda da recuperação):
- vale para um `request_id` e para o conteúdo exato (hash do tipo + payload);
- expira (padrão: 7 dias, como as propostas da v2);
- a decisão é gravada uma vez só: clique repetido devolve a mesma decisão e não executa de novo.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Optional

from app.core.contracts import Permissions, Status, TaskRequest, TaskType
from app.utils.arquivos import criar_exclusivo, ler_json, para_json


class Nivel(StrEnum):
    P0 = "P0"  # leitura: livre
    P1 = "P1"  # operação autorizada: faz, mostra, oferece Desfazer
    P2 = "P2"  # restrito: com aprovação, ou autoaprovado (config `p2_autoaprovado`)


# Decisão do usuário (26/11/2026): com `p2_autoaprovado`, o P2 vai direto para a fila com este motivo
# no histórico, e o resultado é mandado ao dono no Telegram depois de feito.
MOTIVO_P2_AUTO = "P2 autoaprovado (decisão do usuário, 26/11/2026): faz e manda o resumo depois"


REGRAS: dict[TaskType, tuple[Nivel, Permissions]] = {
    # Nuvem (F3): a mensagem do app só é lida e respondida; o que ela pedir vira OUTRO pedido, com o nível dele
    TaskType.CONVERSA_NUVEM: (Nivel.P0, Permissions()),
    # Secretário na nuvem (F5): anotar e marcar é P1 (faz e mostra); ver é P0
    TaskType.SEC_LEMBRETE_CRIAR: (Nivel.P1, Permissions()),
    TaskType.SEC_LEMBRETE_PARAR: (Nivel.P1, Permissions()),
    TaskType.SEC_ANIVERSARIO_CRIAR: (Nivel.P1, Permissions()),
    TaskType.SEC_CONTA_CRIAR: (Nivel.P1, Permissions()),
    TaskType.SEC_CONTA_PAGA: (Nivel.P1, Permissions()),
    TaskType.SEC_COMPRAS_ADICIONAR: (Nivel.P1, Permissions()),
    TaskType.SEC_COMPRAS_COMPREI: (Nivel.P1, Permissions()),
    TaskType.SEC_NOTA_ANOTAR: (Nivel.P1, Permissions()),
    TaskType.SEC_VER: (Nivel.P0, Permissions()),
    TaskType.SEC_FOTO_LER: (Nivel.P0, Permissions()),
    TaskType.SEC_FOTO_CONFIRMAR: (Nivel.P1, Permissions()),
    # Integrações na nuvem (F7): ler é P0; criar compromisso e mexer no Spotify é P1 (faz e mostra)
    TaskType.INT_AGENDA_LER: (Nivel.P0, Permissions()),
    TaskType.INT_AGENDA_CRIAR: (Nivel.P1, Permissions(calendar_write=True)),
    TaskType.INT_EMAIL_LER: (Nivel.P0, Permissions()),
    TaskType.INT_SPOTIFY_TOCAR: (Nivel.P1, Permissions()),
    TaskType.INT_SPOTIFY_PAUSAR: (Nivel.P1, Permissions()),
    TaskType.INT_SPOTIFY_PLAYLISTS: (Nivel.P0, Permissions()),
    TaskType.TEST_READ: (Nivel.P0, Permissions()),
    TaskType.TEST_ECHO: (Nivel.P1, Permissions()),
    TaskType.TEST_APPROVAL: (Nivel.P2, Permissions()),
    TaskType.CREATE_REMINDER: (Nivel.P1, Permissions(calendar_write=True)),  # PERMISSOES.md: lembrete é P1
    # Trabalho local, numa pasta só da tarefa, sem Bash nem rede (limites em app/agents/claude_cli.py)
    TaskType.CLAUDE_LOCAL: (Nivel.P1, Permissions()),
    # Fluxo B: planejar só lê o Vault (P1); o plano passa por aprovação uma vez antes de executar (P2)
    TaskType.MAESTRO_PLANEJAR: (Nivel.P1, Permissions()),
    TaskType.MAESTRO_EXECUTAR: (Nivel.P2, Permissions()),
    # Integrações (PERMISSOES.md): ler é P0; lembrete, tarefa e rascunho são P1; ENVIAR e-mail é P2
    TaskType.AGENDA_LER: (Nivel.P0, Permissions()),
    TaskType.EMAIL_RASCUNHO: (Nivel.P1, Permissions()),
    TaskType.EMAIL_ENVIAR: (Nivel.P2, Permissions(external_send=True)),
    # Escada de autonomia (Fase 8): subir é sempre P2 (e a própria escada nunca sobe); baixar é P0
    TaskType.AUTONOMIA_SUBIR: (Nivel.P2, Permissions()),
    TaskType.AUTONOMIA_BAIXAR: (Nivel.P0, Permissions()),
    # Lista do dia (PERMISSOES.md: anotar item e marcar "feito" é P1; ver é P0). Só mexe num arquivo local.
    TaskType.LISTA_VER: (Nivel.P0, Permissions()),
    TaskType.LISTA_ADICIONAR: (Nivel.P1, Permissions()),
    TaskType.LISTA_CONCLUIR: (Nivel.P1, Permissions()),
    TaskType.LISTA_REABRIR: (Nivel.P1, Permissions()),
    TaskType.LISTA_APAGAR: (Nivel.P1, Permissions()),
    TaskType.LISTA_ADIAR: (Nivel.P1, Permissions()),
    TaskType.LISTA_ESPERA: (Nivel.P1, Permissions()),      # só muda o item na lista_dia.json
    TaskType.LISTA_PRIORIDADE: (Nivel.P1, Permissions()),
    TaskType.LISTA_ETIQUETA: (Nivel.P1, Permissions()),
    # lista de compras (30/11/2026): como a lista do dia, só mexe em 07_SISTEMA_DADOS/compras.json
    TaskType.COMPRAS_ADICIONAR: (Nivel.P1, Permissions()),
    TaskType.COMPRAS_COMPREI: (Nivel.P1, Permissions()),
    TaskType.COMPRAS_TIRAR: (Nivel.P1, Permissions()),
    # repetir/parar: como o lembrete (P1); mexe na agenda só para o alarme, nunca apaga evento
    TaskType.LISTA_REPETIR: (Nivel.P1, Permissions(calendar_write=True)),
    TaskType.LISTA_PARAR: (Nivel.P1, Permissions(calendar_write=True)),
    # Rotinas: ensaio não tira nada da máquina (P1); de verdade age em sistema externo (P2, PERMISSOES.md)
    TaskType.ROTINA_ENSAIO: (Nivel.P1, Permissions()),
    TaskType.ROTINA_REAL: (Nivel.P2, Permissions(external_send=True)),
    # Jarvis (26/11/2026): só leitura. O conteúdo lido é DADO: nunca vira ação sozinho.
    TaskType.EMAIL_LER: (Nivel.P0, Permissions()),
    TaskType.RESUMO_DIA: (Nivel.P0, Permissions()),
    TaskType.ABRIR_APP: (Nivel.P1, Permissions()),  # só abre um programa da lista fechada (29/11/2026)
    TaskType.ABRIR_JOGO: (Nivel.P1, Permissions()),  # só abre um programa da lista fechada (28/11/2026)
    TaskType.LIMPAR_CACHE: (Nivel.P1, Permissions()),  # liberado pelo usuário em 26/11/2026
    TaskType.PESQUISAR: (Nivel.P0, Permissions()),       # rede só de leitura, sem arquivos (claude_cli web=True)
    TaskType.DOCUMENTO_LER: (Nivel.P0, Permissions()),   # só lê uma cópia isolada; não age, não cria pedido
    TaskType.MEMORIA_ANOTAR: (Nivel.P1, Permissions()),  # só acrescenta linha num arquivo do Vault
    TaskType.MEMORIA_LER: (Nivel.P0, Permissions()),
    TaskType.APRENDIZADO_PC: (Nivel.P1, Permissions()),   # grava só no Vault (perfil e fatos), como o /guarda
    TaskType.ANEXO_LER: (Nivel.P0, Permissions()),  # só lê uma cópia isolada do anexo; não grava nada
    TaskType.NOTA_ANOTAR: (Nivel.P1, Permissions()),  # só acrescenta nota num arquivo do Vault
    TaskType.META_CRIAR: (Nivel.P1, Permissions()),    # só acrescenta uma meta em metas.json (P-56 Fase 2)
    TaskType.META_AVANCAR: (Nivel.P1, Permissions()),  # só acrescenta um avanço (total nunca abaixo de zero)
    TaskType.META_MUDAR: (Nivel.P1, Permissions()),    # muda a situação; tem volta (reabrir), nada é apagado
    TaskType.FINANCAS_LANCAR: (Nivel.P1, Permissions()),  # só acrescenta um lançamento em financas.json (P-56 Fase 3)
    TaskType.HUMOR_REGISTRAR: (Nivel.P1, Permissions()),  # só acrescenta um registro em humor.json (P-56 Fase 2)
    # Playlists do Spotify (02/12/2026): só mexem na linha do cadastro (Vault) ou abrem a URI local + tecla de mídia
    TaskType.PLAYLIST_SALVAR: (Nivel.P1, Permissions()),
    TaskType.PLAYLIST_APAGAR: (Nivel.P1, Permissions()),
    TaskType.PLAYLIST_TOCAR: (Nivel.P1, Permissions()),
    TaskType.SPOTIFY_TECLA: (Nivel.P1, Permissions()),
    TaskType.SPOTIFY_MUSICA: (Nivel.P1, Permissions()),
    # Mãos no PC: P2. Com o P2 automático, roda sozinho quando VOCÊ pede; de qualquer outra origem, o freio pergunta.
    TaskType.PC_EXECUTAR: (Nivel.P2, Permissions()),
    # Etapa 3 (27/11/2026): encaminhada é texto de terceiros. Só lê, sem ferramenta nenhuma; nunca vira ação.
    TaskType.ENCAMINHADA_LER: (Nivel.P0, Permissions()),
    # Etapa 2 (27/11/2026): item só dentro da pasta citada, sem bater com o critério do pedido. Sempre pede o ✅.
    TaskType.APAGAR_CONFIRMAR: (Nivel.P2, Permissions()),
    # Maestro único (27/11/2026): programar mexe só numa cópia isolada (P1); aplicar muda o motor (P2, sempre ✅).
    TaskType.PROGRAMAR: (Nivel.P1, Permissions()),
    TaskType.PROGRAMAR_APLICAR: (Nivel.P2, Permissions()),
    # 02/12/2026: código só entra no main pelo Merge no GitHub; /atualizar traz para o motor (P2, sempre ✅).
    TaskType.PROGRAMAR_ATUALIZAR: (Nivel.P2, Permissions()),
    # Fase 6 (02/12/2026): instalar complemento e aprovar receita SEMPRE pedem ✅ (freio abaixo). Rodar o complemento
    # é P1 porque ele só roda na caixa (sem rede, sem segredo, sem o PC); arquivar receita não apaga nada.
    TaskType.COMPLEMENTO_INSTALAR: (Nivel.P2, Permissions()),
    TaskType.COMPLEMENTO_RODAR: (Nivel.P1, Permissions()),
    TaskType.RECEITA_APROVAR: (Nivel.P2, Permissions()),
    TaskType.RECEITA_MUDAR: (Nivel.P1, Permissions()),
}


# ---------------------------------------------------------------- freio do P2 automático
# Decisão do usuário (26/11/2026, proposta JARVIS.md item 2): mesmo com `p2_autoaprovado`, estes casos
# continuam pedindo ✅/❌ no Telegram. Motivo: quando o assistente lê e-mails e sites, um texto de
# terceiros pode tentar dar ordens; o freio garante que nada sai para fora sem você ver.
ORIGENS_DO_DONO = frozenset({"telegram", "cli"})  # pedido digitado por você (Telegram ou linha de comando)
# Ajuste da PLANTA (seção 8, 27/11/2026, "tudo liberado, com aprendizado à vista"): o comando que a IA da conversa
# sugeriu a partir de uma mensagem SUA no Telegram roda como se fosse seu, mas leva a etiqueta "telegram_ia".
ORIGENS_DO_DONO = ORIGENS_DO_DONO | {"telegram_ia"}
# Comandos sugeridos pela IA da conversa (Telegram ou painel). Exceção na confiança acima: o /pc sugerido pela IA
# sempre pede o seu OK (Auditoria Etapa 1, C1), porque um texto plantado na conversa poderia levá-la a sugerir.
ORIGENS_IA = frozenset({"telegram_ia", "painel_ia"})


def _endereco(texto: str) -> str:
    t = (texto or "").strip().lower()
    if "<" in t and ">" in t:
        t = t[t.index("<") + 1:t.index(">")]
    return t.strip()


def motivo_do_freio(req: TaskRequest, enderecos_proprios: frozenset[str] = frozenset()) -> Optional[str]:
    """None = pode seguir no automático. Texto = este P2 pede o seu OK, e o texto diz por quê."""
    if nivel(req.task_type) is not Nivel.P2:
        return None
    if req.task_type is TaskType.APAGAR_CONFIRMAR:  # sempre, venha de onde vier
        return ("o seu pedido citou a pasta, mas estes itens não batem com o que você pediu "
                "(pode ter vindo de algum arquivo que eu li). Confira a lista antes de apagar")
    if req.task_type is TaskType.PROGRAMAR_APLICAR:  # sempre: manda código do próprio motor para o GitHub
        return ("vou subir esta mudança para o GitHub e abrir um pedido de revisão (ela só entra no sistema "
                "depois do seu Merge). Confira o resumo da mudança")
    if req.task_type is TaskType.PROGRAMAR_ATUALIZAR:  # sempre: troca o código que roda no motor
        return "atualizar troca o código do próprio motor pelo que está no GitHub e religa"
    if req.task_type is TaskType.COMPLEMENTO_INSTALAR:  # sempre (Fase 6): código de fora só entra com o seu ✅
        return ("vou instalar um complemento de fora. Confira de onde veio, o resumo (hash) do código, o que ele "
                "pede e os alertas de nome parecido")
    if req.task_type is TaskType.RECEITA_APROVAR:  # sempre (Fase 6): receita nova ou mudada só vale com o seu ✅
        return "aprovar esta receita deixa eu oferecer este passo a passo nos pedidos parecidos. Confira os passos"
    if req.task_type is TaskType.MAESTRO_EXECUTAR:  # sempre (Auditoria Etapa 1, C2): regra, não depender da origem
        return "o plano do Maestro mexe em várias coisas de uma vez. Confira o plano antes de rodar"
    if req.task_type is TaskType.PC_EXECUTAR and req.from_ in ORIGENS_IA:  # Auditoria Etapa 1, C1
        return ("o /pc foi sugerido pela IA da conversa, não digitado por você. "
                "Confira a instrução antes de o PC rodar")
    if req.from_ not in ORIGENS_DO_DONO:
        return f"o pedido não foi digitado por você (origem: {req.from_})"
    if req.task_type is TaskType.EMAIL_ENVIAR:
        para = _endereco(str(req.payload.get("para", "")))
        if para not in {_endereco(e) for e in enderecos_proprios}:
            return f"e-mail para outra pessoa ({para or 'sem destinatário'})"
    if req.task_type is TaskType.ROTINA_REAL:
        return "rotina de verdade: envia ou sobe arquivos para fora do PC"
    if req.task_type is TaskType.AUTONOMIA_SUBIR:
        return "subir a autonomia é decisão sua"
    return None


class PermissaoErro(Exception):
    """Tipo sem regra de permissão, ou aprovação inválida."""


def nivel(task_type: TaskType) -> Nivel:
    try:
        return REGRAS[task_type][0]
    except KeyError:
        raise PermissaoErro(f"'{task_type}' não tem nível definido: nada roda sem regra.") from None


def conceder(task_type: TaskType) -> Permissions:
    nivel(task_type)
    return REGRAS[task_type][1]


def hash_conteudo(req: TaskRequest) -> str:
    bruto = json.dumps({"task_type": req.task_type.value, "payload": req.payload},
                       ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


class Situacao(StrEnum):
    PENDENTE = "pendente"
    APROVADO = "aprovado"
    NEGADO = "negado"
    EXPIRADO = "expirado"
    ALTERADO = "alterado"  # o conteúdo mudou depois do pedido de aprovação


@dataclass(frozen=True)
class Decisao:
    aprovado: bool
    por: str
    em: datetime
    ja_existia: bool  # True = clique repetido; nada novo foi decidido


def rodada(req: TaskRequest) -> int:
    """Quantas vezes o pedido já entrou em AWAITING_APPROVAL (cada vez é uma aprovação nova)."""
    return sum(1 for h in req.history if h.para is Status.AWAITING_APPROVAL)


class Aprovacoes:
    def __init__(self, pasta: Path | str, validade_horas: float = 168):
        self.pasta = Path(pasta)
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.validade = timedelta(hours=validade_horas)

    def _arq(self, request_id: str, n: int, tipo: str) -> Path:
        return self.pasta / f"{request_id}.{n}.{tipo}.json"

    def solicitar(self, req: TaskRequest, motivo: str, agora: datetime, tipo: str = "p2") -> dict:
        """Grava o pedido de aprovação da próxima rodada. `tipo`: 'p2' ou 'ajuda' (recuperação)."""
        n = rodada(req) + 1
        dados = {"request_id": req.request_id, "rodada": n, "tipo": tipo, "motivo": motivo,
                 "task_type": req.task_type.value, "payload": req.payload, "hash": hash_conteudo(req),
                 "pedido_em": agora.isoformat(timespec="seconds"),
                 "expira_em": (agora + self.validade).isoformat(timespec="seconds")}
        if not criar_exclusivo(self._arq(req.request_id, n, "pedido"), para_json(dados)):
            dados = ler_json(self._arq(req.request_id, n, "pedido"))
        return dados

    def pedido_atual(self, request_id: str, n: int) -> Optional[dict]:
        p = self._arq(request_id, n, "pedido")
        return ler_json(p) if p.exists() else None

    def decidir(self, req: TaskRequest, aprovado: bool, por: str, agora: datetime,
                hash_visto: Optional[str] = None) -> Decisao:
        if req.status is not Status.AWAITING_APPROVAL:
            raise PermissaoErro(f"{req.request_id} não está aguardando aprovação (está '{req.status}').")
        n = rodada(req)
        pedido = self.pedido_atual(req.request_id, n)
        if pedido is None:
            raise PermissaoErro(f"{req.request_id} não tem pedido de aprovação gravado.")
        if hash_visto is not None and hash_visto != pedido["hash"]:
            raise PermissaoErro("O conteúdo mudou desde que a aprovação foi pedida. Nada foi aprovado.")
        arq = self._arq(req.request_id, n, "decisao")
        if not arq.exists() and agora > datetime.fromisoformat(pedido["expira_em"]):
            # OK depois do prazo não valeria (situacao() daria EXPIRADO): recusa já no clique, sem gravar
            raise PermissaoErro("Esse pedido de aprovação venceu. Nada foi aprovado; peça de novo se ainda quiser.")
        nova = {"aprovado": aprovado, "por": por, "em": agora.isoformat(timespec="seconds")}
        criou = criar_exclusivo(arq, para_json(nova))
        d = nova if criou else ler_json(arq)
        return Decisao(aprovado=bool(d["aprovado"]), por=str(d["por"]),
                       em=datetime.fromisoformat(d["em"]), ja_existia=not criou)

    def situacao(self, req: TaskRequest, agora: datetime) -> tuple[Situacao, Optional[dict]]:
        n = rodada(req)
        pedido = self.pedido_atual(req.request_id, n)
        if pedido is None:
            raise PermissaoErro(f"{req.request_id} não tem pedido de aprovação gravado.")
        if pedido["hash"] != hash_conteudo(req):
            return Situacao.ALTERADO, pedido
        expira = datetime.fromisoformat(pedido["expira_em"])
        arq = self._arq(req.request_id, n, "decisao")
        if not arq.exists():
            return (Situacao.EXPIRADO if agora > expira else Situacao.PENDENTE), pedido
        d = ler_json(arq)
        if datetime.fromisoformat(d["em"]) > expira:
            return Situacao.EXPIRADO, pedido
        return (Situacao.APROVADO if d["aprovado"] else Situacao.NEGADO), pedido
