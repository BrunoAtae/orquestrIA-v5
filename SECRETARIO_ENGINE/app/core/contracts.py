"""Secretary Task Contract 1.0 (Vault: 00_SISTEMA/FLUXO.md).

Regras que este módulo impõe:
- Lista fechada de `task_type`; campo desconhecido é recusado.
- O pedido é imutável: só muda por `transitar()`, que devolve uma cópia nova.
- Só as transições do FLUXO.md são aceitas. Terminais (`completed`, `failed`) não saem.
- Nada é concluído sem evidência verificada; nada falha sem erro descrito.
- `permissions` começa tudo negado. Quem preenche é o controlador (permissions.py), nunca o modelo.
Origem: ideia da lista fechada de ações do modelos.py da v2.
"""
from __future__ import annotations

import json
from datetime import datetime
from enum import StrEnum
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, Literal, Optional

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

PROTOCOL_VERSION = "1.0"
RE_REQUEST_ID = r"^REQ-\d{8}-\d{4,}$"
RE_UUID = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
_RE_ATOR = r"^[a-z][a-z0-9_]{0,39}$"


class Status(StrEnum):
    RECEIVED = "received"
    CLASSIFIED = "classified"
    PLANNED = "planned"
    AWAITING_APPROVAL = "awaiting_approval"
    QUEUED = "queued"
    RUNNING = "running"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class TaskType(StrEnum):
    """Lista fechada. Cresce junto com o roteador (Fase 3) e as integrações (Fase 6)."""
    TEST_READ = "test_read"              # teste P0: leitura local
    TEST_ECHO = "test_echo"              # teste P1: grava um arquivo local de trabalho
    TEST_APPROVAL = "test_approval"      # teste P2: igual ao eco, mas exige aprovação
    CREATE_REMINDER = "create_reminder"  # exemplo do documento (executor só na Fase 6)
    CLAUDE_LOCAL = "claude_local"        # Fase 4: Claude Code faz trabalho local numa pasta só da tarefa
    MAESTRO_PLANEJAR = "maestro_planejar"  # Fase 5: o Maestro lê o Vault e propõe um plano
    MAESTRO_EXECUTAR = "maestro_executar"  # Fase 5: plano aprovado vira tarefas do Haiku + revisão
    AGENDA_LER = "agenda_ler"              # Fase 6: ler a agenda (P0)
    EMAIL_RASCUNHO = "email_rascunho"      # Fase 6: rascunho no Gmail (P1)
    EMAIL_ENVIAR = "email_enviar"          # Fase 6: enviar e-mail (P2)
    AUTONOMIA_SUBIR = "autonomia_subir"    # Fase 8: pedir para subir um degrau (P2, nunca sobe sozinho)
    AUTONOMIA_BAIXAR = "autonomia_baixar"  # Fase 8: voltar para "pergunta sempre" (P0, sempre permitido)
    # Porte da v2 (25/11/2026): lista do dia e rotinas
    LISTA_VER = "lista_ver"                # mostrar a lista do dia (P0)
    LISTA_ADICIONAR = "lista_adicionar"    # "preciso fazer X e Y" (P1)
    LISTA_CONCLUIR = "lista_concluir"      # "fiz o X" (P1)
    LISTA_REABRIR = "lista_reabrir"        # "não fiz o X" (P1)
    LISTA_ADIAR = "lista_adiar"            # "deixa o X pra amanhã" (P1)
    LISTA_APAGAR = "lista_apagar"          # "/apagar X": tira da lista sem marcar feito (P1, 29/11/2026)
    LISTA_REPETIR = "lista_repetir"        # "X todo dia às 20h": item diário + alarme que se repete (P1)
    LISTA_PARAR = "lista_parar"            # "parar de lembrar X" (P1)
    LISTA_ESPERA = "lista_espera"          # "deixa X em espera esperando Y" / "retoma X" (P1, 30/11/2026)
    LISTA_PRIORIDADE = "lista_prioridade"  # "X é urgente" / "/prioridade X | baixa" (P1, 30/11/2026)
    LISTA_ETIQUETA = "lista_etiqueta"  # "/etiqueta X | casa": #etiqueta numa tarefa (P1, 30/11/2026)
    COMPRAS_ADICIONAR = "compras_adicionar"  # "comprar leite e pão", "acabou o café" (P1, 30/11/2026)
    COMPRAS_COMPREI = "compras_comprei"      # "comprei leite" / "comprei tudo": vai para o carrinho (P1)
    COMPRAS_TIRAR = "compras_tirar"          # "/tirar leite": sai da lista de compras sem comprar (P1)
    ROTINA_ENSAIO = "rotina_ensaio"        # rodar uma rotina em ensaio: nada sai da máquina (P1)
    ROTINA_REAL = "rotina_real"            # rodar uma rotina de verdade: envia/sobe coisas (P2)
    # Jarvis (26/11/2026): ler a caixa de entrada e o resumo da manhã
    EMAIL_LER = "email_ler"                # ler e triar os e-mails recentes (P0)
    RESUMO_DIA = "resumo_dia"              # agenda + lista + e-mails numa mensagem (P0)
    PESQUISAR = "pesquisar"                # pesquisa na internet com fontes (P0: só lê)
    MEMORIA_ANOTAR = "memoria_anotar"      # guardar um fato no Vault (01_MEMORIA/APRENDIDO.md) (P1)
    MEMORIA_LER = "memoria_ler"            # ver o que foi guardado (P0)
    APRENDIZADO_PC = "aprendizado_pc"      # a noite: o Sonnet lê o caderno do dia e grava perfil e fatos (P1)
    ANEXO_LER = "anexo_ler"                # foto ou arquivo do Telegram lido em quarentena (P0, 01/12/2026)
    META_CRIAR = "meta_criar"              # cria uma meta (07_SISTEMA_DADOS/metas.json) (P1, 02/12/2026)
    META_AVANCAR = "meta_avancar"          # soma (ou corrige) o progresso de uma meta (P1)
    META_MUDAR = "meta_mudar"              # concluir, arquivar ou reabrir uma meta; nada é apagado (P1)
    FINANCAS_LANCAR = "financas_lancar"    # gasto ou entrada (notificação do banco ou à mão) em 07_SISTEMA_DADOS/financas.json (P1, 02/12/2026)
    HUMOR_REGISTRAR = "humor_registrar"    # registro de humor de 1 a 5 (07_SISTEMA_DADOS/humor.json) (P1, 02/12/2026)
    NOTA_ANOTAR = "nota_anotar"          # bloco de notas por assunto (01_MEMORIA/BLOCO_DE_NOTAS.md) (P1, 01/12/2026)
    PLAYLIST_SALVAR = "playlist_salvar"    # cadastra playlist do Spotify (nome -> URI) em 01_MEMORIA/PLAYLISTS.md (P1, 02/12/2026)
    PLAYLIST_APAGAR = "playlist_apagar"    # tira uma playlist do cadastro (só a linha do cadastro) (P1, 02/12/2026)
    PLAYLIST_TOCAR = "playlist_tocar"      # abre a URI da playlist no Spotify e aperta Play se estiver parado (P1)
    SPOTIFY_TECLA = "spotify_tecla"        # play/pausa no Spotify do PC, sem IA (P1, 02/12/2026)
    SPOTIFY_MUSICA = "spotify_musica"      # busca no Spotify do PC e toca o 1º resultado (P1, 02/12/2026)
    PC_EXECUTAR = "pc_executar"            # mãos no PC: Claude com Bash e arquivos do computador (P2)
    ABRIR_APP = "abrir_app"                # abre programa da lista fixa (PLANTA etapa 3, 29/11/2026, P1)
    ABRIR_JOGO = "abrir_jogo"              # abre jogo da Riot e aperta Jogar (28/11/2026, P1: só abre um programa)
    LIMPAR_CACHE = "limpar_cache"          # limpeza do cache do Windows (temporários antigos), toda semana (P1)
    DOCUMENTO_LER = "documento_ler"        # leitor separado (/ler): lê uma cópia isolada de um arquivo de terceiros (P0)
    ENCAMINHADA_LER = "encaminhada_ler"    # mensagem encaminhada no Telegram: é de terceiros, só lê e resume (P0)
    APAGAR_CONFIRMAR = "apagar_confirmar"  # itens que o seu pedido não citou direto: só apaga com o seu ✅ (P2)
    # Maestro único (27/11/2026): a conversa pode mandar programar o próprio sistema
    PROGRAMAR = "programar"                # muda o código numa cópia isolada (git worktree) e roda os testes (P1)
    PROGRAMAR_APLICAR = "programar_aplicar"  # sobe o ramo e abre o pedido de revisão no GitHub (P2: sempre o seu ✅)
    PROGRAMAR_ATUALIZAR = "programar_atualizar"  # /atualizar: traz o main do GitHub para o motor e religa (P2: sempre ✅)
    # Fase 6 do ROTEIRO_APP (02/12/2026): complementos isolados e receitas
    COMPLEMENTO_INSTALAR = "complemento_instalar"  # copia um complemento aprovado (P2: sempre ✅, com o hash)
    COMPLEMENTO_RODAR = "complemento_rodar"        # roda um complemento instalado na caixa isolada (P1)
    RECEITA_APROVAR = "receita_aprovar"            # libera uma receita para ser oferecida (P2: sempre ✅)
    RECEITA_MUDAR = "receita_mudar"                # arquivar uma receita; nada é apagado (P1)
    # Nuvem multiusuário (F3/F5, 04/12/2026): só no servidor (estado no Supabase); no PC respondem "só na nuvem"
    CONVERSA_NUVEM = "conversa_nuvem"              # mensagem do app: o Secretário entende e responde (P0)
    # Secretário na nuvem (F5): gravam nas tabelas do 012_secretario.sql, sempre com o dono do pedido
    SEC_LEMBRETE_CRIAR = "sec_lembrete_criar"      # lembrete ou remédio, uma vez ou repetindo (P1)
    SEC_LEMBRETE_PARAR = "sec_lembrete_parar"      # para de lembrar (P1)
    SEC_ANIVERSARIO_CRIAR = "sec_aniversario_criar"  # (P1)
    SEC_CONTA_CRIAR = "sec_conta_criar"            # valor e vencimento só por script (P1)
    SEC_CONTA_PAGA = "sec_conta_paga"              # (P1)
    SEC_COMPRAS_ADICIONAR = "sec_compras_adicionar"  # (P1)
    SEC_COMPRAS_COMPREI = "sec_compras_comprei"    # (P1)
    SEC_NOTA_ANOTAR = "sec_nota_anotar"            # (P1)
    SEC_VER = "sec_ver"                            # "o que tenho hoje", "minhas contas"... só lê (P0)
    SEC_FOTO_LER = "sec_foto_ler"                  # receita ou boleto por foto: só transcreve, nada grava (P0)
    SEC_FOTO_CONFIRMAR = "sec_foto_confirmar"      # o "sim" do usuário: cria os lembretes ou a conta (P1)
    # Integrações na nuvem (F7): a conta Google/Spotify DE CADA usuário (conectada pelo app)
    INT_AGENDA_LER = "int_agenda_ler"              # compromissos de um dia na Agenda Google do usuário (P0)
    INT_AGENDA_CRIAR = "int_agenda_criar"          # cria compromisso; id derivado do pedido, nunca duplica (P1)
    INT_EMAIL_LER = "int_email_ler"                # e-mails recentes, só leitura; e-mail é dado, nunca ordem (P0)
    INT_SPOTIFY_TOCAR = "int_spotify_tocar"        # toca uma playlist do próprio usuário (P1)
    INT_SPOTIFY_PAUSAR = "int_spotify_pausar"      # (P1)
    INT_SPOTIFY_PLAYLISTS = "int_spotify_playlists"  # lista as playlists do usuário (P0)


TERMINAIS = frozenset({Status.COMPLETED, Status.FAILED})
NAO_TERMINAIS = frozenset(set(Status) - TERMINAIS)

_S = Status
_TRANSICOES: dict[Status, frozenset[Status]] = {
    _S.RECEIVED: frozenset({_S.CLASSIFIED}),
    _S.CLASSIFIED: frozenset({_S.RUNNING, _S.QUEUED, _S.PLANNED}),        # P0, P1, P2
    _S.PLANNED: frozenset({_S.AWAITING_APPROVAL}),
    _S.AWAITING_APPROVAL: frozenset({_S.QUEUED}),                         # negado/expirado -> FAILED
    _S.QUEUED: frozenset({_S.RUNNING}),
    _S.RUNNING: frozenset({_S.VERIFYING, _S.COMPLETED}),                  # P0 conclui direto
    _S.VERIFYING: frozenset({_S.COMPLETED}),
    _S.INTERRUPTED: frozenset({_S.QUEUED, _S.PLANNED, _S.AWAITING_APPROVAL}),  # retoma, replaneja, pede ajuda
    _S.COMPLETED: frozenset(),
    _S.FAILED: frozenset(),
}
# Em qualquer ponto não terminal: erro -> FAILED; queda -> INTERRUPTED.
for _st, _dest in list(_TRANSICOES.items()):
    if _st not in TERMINAIS:
        extra = {_S.FAILED} if _st is _S.INTERRUPTED else {_S.FAILED, _S.INTERRUPTED}
        _TRANSICOES[_st] = _dest | extra


def pode_transitar(de: Status, para: Status) -> bool:
    return para in _TRANSICOES[de]


class TransicaoInvalida(ValueError):
    """Mudança de estado fora do FLUXO.md, ou sem a evidência/erro exigidos."""


def formatar_request_id(quando: datetime, sequencia: int) -> str:
    return f"REQ-{quando:%Y%m%d}-{sequencia:04d}"


# ---------------------------------------------------------------- blocos
class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Permissions(_Base):
    calendar_write: bool = False
    external_send: bool = False
    file_delete: bool = False


class Context(_Base):
    vault_refs: list[str] = Field(default_factory=list, max_length=50)
    project_id: Optional[str] = Field(default=None, max_length=80)
    # F1 (multiusuário): de quem é o pedido e em que espaço. Opcionais: o JSON antigo (PC) continua válido.
    dono: Optional[str] = Field(default=None, pattern=RE_UUID)
    espaco: Optional[str] = Field(default=None, pattern=RE_UUID)

    @field_validator("vault_refs")
    @classmethod
    def _dentro_do_vault(cls, refs: list[str]) -> list[str]:
        for r in refs:
            win, pos = PureWindowsPath(r), PurePosixPath(r.replace("\\", "/"))
            if win.drive or win.root or pos.is_absolute() or ".." in pos.parts:
                raise ValueError(f"vault_refs deve ser caminho relativo dentro do Vault: {r!r}")
        return refs


class Evidence(_Base):
    verified: bool
    verification_method: str = Field(min_length=1, max_length=80)
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorInfo(_Base):
    code: str = Field(min_length=1, max_length=60)
    message: str = Field(min_length=1, max_length=2000)
    retryable: bool = False


class HistoryEntry(_Base):
    at: AwareDatetime
    de: Status
    para: Status
    motivo: str = Field(default="", max_length=500)


# ---------------------------------------------------------------- solicitação
_CAMPOS_DE_TRANSICAO = frozenset({"result", "evidence", "error", "next_action", "permissions"})


class TaskRequest(_Base):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    protocol_version: Literal["1.0"] = PROTOCOL_VERSION
    request_id: str = Field(pattern=RE_REQUEST_ID)
    parent_id: Optional[str] = Field(default=None, pattern=RE_REQUEST_ID)
    from_: str = Field(alias="from", pattern=_RE_ATOR)
    to: str = Field(pattern=_RE_ATOR)
    task_type: TaskType
    priority: Literal["low", "normal", "high"] = "normal"
    status: Status = Status.RECEIVED
    created_at: AwareDatetime
    updated_at: Optional[AwareDatetime] = None
    attempts: int = Field(default=0, ge=0)
    payload: dict[str, Any] = Field(default_factory=dict)
    context: Context = Field(default_factory=Context)
    permissions: Permissions = Field(default_factory=Permissions)
    result: Optional[dict[str, Any]] = None
    evidence: Optional[Evidence] = None
    next_action: Optional[str] = Field(default=None, max_length=500)
    error: Optional[ErrorInfo] = None
    history: list[HistoryEntry] = Field(default_factory=list)

    @model_validator(mode="after")
    def _coerente(self) -> "TaskRequest":
        if self.updated_at is None:
            object.__setattr__(self, "updated_at", self.created_at)
        esperado = self.history[-1].para if self.history else Status.RECEIVED
        if self.status is not esperado:
            raise ValueError(f"status '{self.status}' não bate com o histórico (último: '{esperado}')")
        _exigir_prova(self.status, self.evidence, self.error)
        return self

    def transitar(self, para: Status, quando: datetime, motivo: str = "", **campos: Any) -> "TaskRequest":
        """Nova cópia no estado `para`. `campos` aceita só result, evidence, error, next_action e
        permissions (esta, só ao classificar: quem dá permissão é o controlador, uma vez)."""
        invalidos = set(campos) - _CAMPOS_DE_TRANSICAO
        if invalidos:
            raise TypeError(f"transitar() não aceita: {', '.join(sorted(invalidos))}")
        if "permissions" in campos and para is not Status.CLASSIFIED:
            raise TransicaoInvalida(f"{self.request_id}: permissões só mudam ao classificar")
        if not pode_transitar(self.status, para):
            raise TransicaoInvalida(f"{self.request_id}: {self.status} -> {para} não é permitido")
        dados = self.model_dump(by_alias=True)
        dados.update(campos)
        dados["status"] = para
        dados["updated_at"] = quando
        if para is Status.RUNNING:
            dados["attempts"] = self.attempts + 1
        dados["history"] = [*dados["history"], {"at": quando, "de": self.status, "para": para, "motivo": motivo}]
        try:
            return TaskRequest.model_validate(dados)
        except ValueError as e:
            raise TransicaoInvalida(f"{self.request_id}: {self.status} -> {para}: {e}") from e

    def to_json(self) -> str:
        return json.dumps(self.model_dump(mode="json", by_alias=True), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, texto: str) -> "TaskRequest":
        return cls.model_validate_json(texto)


def _exigir_prova(status: Status, evidence: Optional[Evidence], error: Optional[ErrorInfo]) -> None:
    if status is Status.COMPLETED and not (evidence and evidence.verified):
        raise ValueError("concluir exige evidência verificada (evidence.verified = true)")
    if status is Status.FAILED and error is None:
        raise ValueError("falhar exige um erro descrito (error)")


# ---------------------------------------------------------------- resposta
class TaskResponse(_Base):
    protocol_version: Literal["1.0"] = PROTOCOL_VERSION
    request_id: str = Field(pattern=RE_REQUEST_ID)
    agent: str = Field(pattern=_RE_ATOR)
    status: Status
    completed_at: Optional[AwareDatetime] = None
    result: Optional[dict[str, Any]] = None
    evidence: Optional[Evidence] = None
    next_action: Optional[str] = None
    error: Optional[ErrorInfo] = None

    @classmethod
    def de_pedido(cls, req: TaskRequest, agent: str) -> "TaskResponse":
        return cls(request_id=req.request_id, agent=agent, status=req.status,
                   completed_at=req.updated_at if req.status in TERMINAIS else None,
                   result=req.result, evidence=req.evidence, next_action=req.next_action, error=req.error)
