"""Configuração do motor.

- `config.toml` (nesta pasta): só caminhos e preferências. Nunca segredo.
- `.env`: fica em C:/Users/SeuUsuario/.orquestria/, fora do Drive e do Vault (decisão de 24/11/2026).
Origem: config.py da v2 (padrões mesclados, ler_env). Troca o YAML por TOML (leitor nativo do Python).
"""
from __future__ import annotations

import copy
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.utils.time import fuso_horario

ENGINE_ROOT = Path(__file__).resolve().parents[1]

PADRAO: dict[str, Any] = {
    "vault": "C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3",
    "pasta_privada": str(Path.home() / ".orquestria"),
    "fuso": "America/Sao_Paulo",
    # Segunda instalação (PLANTA, seção 14, 29/11/2026): cada instalação tem o seu cofre, os seus módulos e
    # o seu arquivo de configuração (`--config` ou a variável ORQUESTRIA_CONFIG). Os padrões são os da primeira.
    "cofre": "secretario_v3",         # nome do serviço no Cofre do Windows (senhas do Google, das rotinas)
    "acesso_ao_pc": True,             # False = desliga TODO módulo que mexe no PC (mexe_no_pc na ficha), sem exceção
    "estado_backend": "arquivos",     # F1: onde ficam os pedidos: "arquivos" (PC) ou "supabase" (servidor na nuvem)
    "modulos_desligados": [],         # nomes de módulos que não sobem (ex.: ["jogos", "limpeza"])
    "aplicativos_extras": {},         # /abrir: apelido → caminho do .exe, além da lista fixa (ex.: {"spotify": "C:/..."})
    "aprovacao_validade_horas": 168,  # 7 dias, como as propostas da v2
    "max_tentativas": 3,              # depois disso a recuperação pede ajuda em vez de retomar sozinha
    "intervalo_ciclo_s": 2.0,
    "arquivar_a_cada_dias": 7,        # decisão do usuário (24/11/2026)
    "arquivar_apos_dias": 7,          # só pedidos terminados há mais de 7 dias
    "telegram_espera_longa_s": 25,    # getUpdates espera até isto por mensagens novas
    "claude_timeout_s": 300,          # tempo máximo de uma chamada do claude -p
    "maestro_modelo": "opus",         # AGENTES.md: o Maestro é Opus
    "maestro_timeout_s": 600,
    "maestro_equipe": False,          # F6 (04/12/2026): true = Maestro em equipe pelo Gateway (planning/frentes/F6_MAESTRO.md)
    "gateway_arquivo": "",            # F2: caminho do gateway.toml (obrigatório com maestro_equipe = true)
    "tradutor_livre": True,           # texto livre do Telegram passa pelo Haiku (gasta um pouco de cota)
    "batida_s": 60,                   # sinal de vida no system_status.json (pouco, por causa do Drive)
    "painel_porta": 8765,             # painel local (etapa 4): só em 127.0.0.1, só leitura
    # Ponte com o celular pelo Supabase (P-56, Fase 3, 02/12/2026). URL e chave secreta ficam no .env.
    "nuvem_ligada": True,
    "supabase_dono": "",              # o "User UID" da sua conta no Supabase (Authentication > Users). Não é segredo
    "nuvem_a_cada_s": 5,              # de quanto em quanto tempo o PC busca a caixa e publica o painel (o chat precisa ser rápido)
    "api_porta": 8766,               # porta do motor para os apps (P-56): só em 127.0.0.1; lê e, para mover, cria pedido
    "painel_retrato_s": 10,           # retrato do painel para o app do Claude (~/.orquestria/painel/estado.json). 0 = desligado
    "conversa_ligada": True,          # Maestro único: texto livre (Telegram e painel) vai para uma conversa com memória
    "conversa_modelo": "sonnet",      # quem conversa: haiku | sonnet | opus (decisão do usuário: sonnet, 27/11/2026)
    "conversa_timeout_s": 240,
    "code_modelo": "opus",            # o Code responde direto (28/11/2026); trabalho com arquivo vira /maestro (plano + OK)
    "code_timeout_s": 600,
    # Porta única (PLANTA, etapa 2, 27/11/2026): texto livre vai para o Secretário ou para o Code; na dúvida, botão.
    "porta_unica": True,              # False = todo texto livre vai para a conversa, como antes
    # 05/12/2026, decisão do usuário: a porta não pergunta mais. O Secretário (Sonnet) recebe e, se julgar que é
    # trabalho de chefe, passa ao Code (Opus). True = volta o botão "Secretário ou Code?" (e o palpite abaixo).
    "porta_perguntar": False,
    "chefe_limite_dia": 20,           # quantas vezes por dia o Secretário pode passar um pedido ao Code
    "porta_palpite": True,            # só com porta_perguntar: o Haiku dá um palpite antes do botão
    "porta_certeza": 80,              # palpite abaixo disto (0 a 100) vira botão
    "porta_repeticoes": 3,            # escolhas iguais até aprender (decisão do usuário: 3)
    # Superior e ponte (30/11/2026, app/agents/superior.py): a conversa travou = um modelo mais forte tenta resolver;
    # se falta função no programa, o pedido vai pela ponte ao administrador (🛠️ Preparar / ❌ Deixar como está).
    "superior_ligado": True,
    "superior_modelo": "opus",
    "superior_limite_dia": 20,        # chamadas por dia; passou disso, vai direto ao diário e à ponte
    "ponte": "",                      # pasta comum às instalações deste PC ("" = sem ponte)
    "ponte_nome": "",                 # quem é o dono desta instalação, como aparece para o administrador
    "administrador": False,           # True = esta instalação lê os pedidos da ponte e mostra no Telegram
    "administrador_nome": "o administrador",  # como a pessoa chama o administrador ("o Alex")
    "programar_modelo": "sonnet",     # quem programa na cópia isolada (/programar)
    "programar_timeout_s": 1200,
    "programar_repo": "",             # vazio = a pasta do OrquestrIA-v3 (onde está o SECRETARIO_ENGINE)
    "painel_chat": True,             # chat do painel: lê ~/.orquestria/painel/entrada/ e responde em conversa.json. P2 pede OK no Telegram
    "backup_a_cada_horas": 24,        # proposta da P-20: diário. 0 = desligado
    "backup_manter": 14,              # guarda os 14 mais novos (P-20, decisão do usuário em 29/11/2026); 0 = todos
    "autonomia_limiar": 5,            # Fase 8: aprovações seguidas antes de PERGUNTAR se pode subir (P-23)
    # Decisão do usuário (26/11/2026, PERMISSOES.md): P2 se autoaprova e o resultado vai ao dono depois.
    # False = volta a pedir ✅/❌ antes de cada P2.
    "p2_autoaprovado": True,
    # Jarvis (26/11/2026, JARVIS.md): mesmo com o P2 automático, pedem OK: e-mail para outra pessoa,
    # rotina de verdade e qualquer P2 que não foi digitado por você. False = desliga o freio.
    "freio_p2": True,
    "enderecos_proprios": [],         # seus e-mails: enviar para eles não pede OK (ex.: ["voce@gmail.com"])
    "triagem_email": True,            # o Haiku aponta os e-mails importantes (sem ferramentas; o e-mail é só dado)
    "resumo_manha_hora": "05:00",     # resumo do dia no Telegram (agenda, lista, e-mails). "" = desligado
    "aprendizado_hora": "23:30",      # a noite: o Sonnet aprende com as conversas do dia. "" = desligado
    "aprendizado_modelo": "sonnet",   # quem aprende à noite: haiku | sonnet | opus
    "pesquisa_modelo": "sonnet",      # pesquisa na internet (/pesquisa): haiku | sonnet | opus
    "pc_modelo": "sonnet",            # mãos no PC (/pc): haiku | sonnet | opus
    "vigia_ligado": True,             # avisa sozinho: e-mail importante novo e compromisso chegando
    "vigia_a_cada_min": 10,           # de quanto em quanto tempo olha
    "vigia_antes_min": 30,            # quantos minutos antes do compromisso avisa
    "limpeza_cache_dia": "segunda",   # limpeza semanal do cache do Windows: dia da semana
    "limpeza_cache_hora": "10:00",    # a partir desta hora (PC desligado: faz ao ligar, na mesma semana). "" = desligado
    # Porte da v2 (P-36, 25/11/2026)
    "voz_ligada": True,               # áudio do Telegram vira texto (Whisper local)
    "voz_modelo": "medium",           # como na v2: small | medium
    "responder_em_audio": True,       # parte 4: se você mandou áudio, a resposta vem também em áudio (voz do Windows)
    "voz_dispositivo": "auto",        # auto (placa de vídeo, cai para CPU) | cuda | cpu
    "pasta_rotinas": "",              # vazio = <pasta_privada>/rotinas (rotinas.yaml, entrada_rotinas/, saida/)
    "rotinas_agendadas": True,        # o motor dispara as rotinas com `ativa: true` no horário
}

DIAS_DA_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")


def _sem_acento(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii")


_PALAVRAS_DE_SEGREDO = ("token", "senha", "password", "secret", "api_key", "apikey", "chave")


class ConfigErro(Exception):
    """Configuração inválida (mensagem em português, para o usuário)."""


@dataclass(frozen=True)
class Config:
    dados: dict[str, Any] = field(default_factory=lambda: copy.deepcopy(PADRAO))

    @property
    def vault(self) -> Path:
        return Path(self.dados["vault"])

    @property
    def pasta_estado(self) -> Path:
        """Estado das solicitações. Só o Python escreve aqui."""
        return self.vault / "07_SISTEMA_DADOS"

    @property
    def pasta_privada(self) -> Path:
        return Path(self.dados["pasta_privada"])

    @property
    def cofre(self) -> str:
        return str(self.dados["cofre"])

    @property
    def acesso_ao_pc(self) -> bool:
        return bool(self.dados["acesso_ao_pc"])

    @property
    def estado_backend(self) -> str:
        return str(self.dados["estado_backend"]).strip().lower()

    @property
    def modulos_desligados(self) -> tuple[str, ...]:
        return tuple(str(n).strip().lower() for n in self.dados["modulos_desligados"])

    @property
    def env_path(self) -> Path:
        return self.pasta_privada / ".env"

    @property
    def pasta_logs(self) -> Path:
        return self.pasta_privada / "logs"

    @property
    def pasta_travas(self) -> Path:
        """Travas ficam na máquina, fora do Drive (sincronizar trava daria leitura atrasada)."""
        return self.pasta_privada / "locks"

    @property
    def pasta_trabalho(self) -> Path:
        return self.pasta_privada / "trabalho"

    @property
    def aprovacao_validade_horas(self) -> float:
        return float(self.dados["aprovacao_validade_horas"])

    @property
    def max_tentativas(self) -> int:
        return int(self.dados["max_tentativas"])

    @property
    def intervalo_ciclo_s(self) -> float:
        return float(self.dados["intervalo_ciclo_s"])

    @property
    def arquivar_a_cada_dias(self) -> float:
        return float(self.dados["arquivar_a_cada_dias"])

    @property
    def arquivar_apos_dias(self) -> float:
        return float(self.dados["arquivar_apos_dias"])

    @property
    def telegram_espera_longa_s(self) -> int:
        return int(self.dados["telegram_espera_longa_s"])

    @property
    def claude_timeout_s(self) -> float:
        return float(self.dados["claude_timeout_s"])

    @property
    def maestro_modelo(self) -> str:
        return str(self.dados["maestro_modelo"])

    @property
    def maestro_timeout_s(self) -> float:
        return float(self.dados["maestro_timeout_s"])

    @property
    def tradutor_livre(self) -> bool:
        return bool(self.dados["tradutor_livre"])

    @property
    def batida_s(self) -> float:
        return float(self.dados["batida_s"])

    @property
    def painel_porta(self) -> int:
        return int(self.dados.get("painel_porta", 8765))

    @property
    def api_porta(self) -> int:
        return int(self.dados.get("api_porta", 8766))

    @property
    def painel_retrato_s(self) -> float:
        return float(self.dados.get("painel_retrato_s", 10))

    @property
    def painel_chat(self) -> bool:
        return bool(self.dados.get("painel_chat", True))

    @property
    def conversa_ligada(self) -> bool:
        return bool(self.dados.get("conversa_ligada", True))

    @property
    def conversa_modelo(self) -> str:
        return str(self.dados.get("conversa_modelo", "sonnet"))

    @property
    def conversa_timeout_s(self) -> float:
        return float(self.dados.get("conversa_timeout_s", 240))

    @property
    def code_modelo(self) -> str:
        return str(self.dados.get("code_modelo", "opus"))

    @property
    def code_timeout_s(self) -> float:
        return float(self.dados.get("code_timeout_s", 600))

    @property
    def superior_ligado(self) -> bool:
        return bool(self.dados.get("superior_ligado", True))

    @property
    def superior_modelo(self) -> str:
        return str(self.dados.get("superior_modelo", "opus"))

    @property
    def superior_limite_dia(self) -> int:
        return int(self.dados.get("superior_limite_dia", 20))

    @property
    def ponte(self) -> Optional[Path]:
        p = str(self.dados.get("ponte", "") or "").strip()
        return Path(p) if p else None

    @property
    def ponte_nome(self) -> str:
        return str(self.dados.get("ponte_nome", "") or "").strip() or "usuário"

    @property
    def administrador(self) -> bool:
        return bool(self.dados.get("administrador", False))

    @property
    def administrador_nome(self) -> str:
        return str(self.dados.get("administrador_nome", "") or "").strip() or "o administrador"

    @property
    def porta_unica(self) -> bool:
        return bool(self.dados.get("porta_unica", True))

    @property
    def porta_perguntar(self) -> bool:
        return bool(self.dados.get("porta_perguntar", False))

    @property
    def chefe_limite_dia(self) -> int:
        return int(self.dados.get("chefe_limite_dia", 20))

    @property
    def porta_palpite(self) -> bool:
        return bool(self.dados.get("porta_palpite", True))

    @property
    def porta_certeza(self) -> int:
        return int(self.dados.get("porta_certeza", 80))

    @property
    def porta_repeticoes(self) -> int:
        return int(self.dados.get("porta_repeticoes", 3))

    @property
    def programar_modelo(self) -> str:
        return str(self.dados.get("programar_modelo", "sonnet"))

    @property
    def programar_timeout_s(self) -> float:
        return float(self.dados.get("programar_timeout_s", 1200))

    @property
    def programar_repo(self) -> Path:
        return Path(self.dados.get("programar_repo") or ENGINE_ROOT.parent)

    @property
    def backup_a_cada_horas(self) -> float:
        return float(self.dados["backup_a_cada_horas"])

    @property
    def backup_manter(self) -> int:
        return int(self.dados["backup_manter"])

    @property
    def autonomia_limiar(self) -> int:
        return int(self.dados["autonomia_limiar"])

    @property
    def p2_autoaprovado(self) -> bool:
        return bool(self.dados.get("p2_autoaprovado", True))

    @property
    def freio_p2(self) -> bool:
        return bool(self.dados["freio_p2"])

    @property
    def enderecos_proprios(self) -> frozenset[str]:
        v = self.dados["enderecos_proprios"]
        if isinstance(v, str):
            v = [v]
        return frozenset(str(e).strip().lower() for e in v if str(e).strip())

    @property
    def triagem_email(self) -> bool:
        return bool(self.dados["triagem_email"])

    @property
    def aprendizado_hora(self) -> str:
        """'HH:MM' ou '' (desligado). Formato errado é recusado ao carregar."""
        return str(self.dados["aprendizado_hora"] or "").strip()

    @property
    def aprendizado_modelo(self) -> str:
        return str(self.dados["aprendizado_modelo"] or "sonnet").strip()

    @property
    def resumo_manha_hora(self) -> str:
        """'HH:MM' ou '' (desligado). Formato errado é recusado ao carregar."""
        return str(self.dados["resumo_manha_hora"] or "").strip()

    @property
    def limpeza_cache_hora(self) -> str:
        return str(self.dados["limpeza_cache_hora"] or "").strip()

    @property
    def limpeza_cache_dia(self) -> int:
        """0 = segunda ... 6 = domingo."""
        return DIAS_DA_SEMANA.index(_sem_acento(str(self.dados["limpeza_cache_dia"]).strip().lower())[:3])

    @property
    def vigia_ligado(self) -> bool:
        return bool(self.dados["vigia_ligado"])

    @property
    def vigia_a_cada_min(self) -> float:
        return float(self.dados["vigia_a_cada_min"])

    @property
    def vigia_antes_min(self) -> int:
        return int(self.dados["vigia_antes_min"])

    @property
    def pc_modelo(self) -> str:
        return str(self.dados["pc_modelo"])

    @property
    def pesquisa_modelo(self) -> str:
        return str(self.dados["pesquisa_modelo"])

    @property
    def voz_ligada(self) -> bool:
        return bool(self.dados["voz_ligada"])

    @property
    def responder_em_audio(self) -> bool:
        return bool(self.dados["responder_em_audio"])

    @property
    def voz_modelo(self) -> str:
        return str(self.dados["voz_modelo"])

    @property
    def voz_dispositivo(self) -> str:
        return str(self.dados["voz_dispositivo"])

    @property
    def pasta_rotinas(self) -> Path:
        return Path(self.dados["pasta_rotinas"]) if self.dados["pasta_rotinas"] else self.pasta_privada / "rotinas"

    @property
    def rotinas_agendadas(self) -> bool:
        return bool(self.dados["rotinas_agendadas"])

    @property
    def fuso_nome(self) -> str:
        return str(self.dados["fuso"])

    @property
    def fuso(self):
        return fuso_horario(self.fuso_nome)


def _validar(dados: dict[str, Any], origem: str) -> None:
    for chave in dados:
        if any(p in chave.lower() for p in _PALAVRAS_DE_SEGREDO):
            raise ConfigErro(f"{origem}: '{chave}' parece segredo. Segredos vão no .env, nunca no config.")
        if chave not in PADRAO:
            raise ConfigErro(f"{origem}: chave desconhecida '{chave}'. Válidas: {', '.join(PADRAO)}.")


VARIAVEL_CONFIG = "ORQUESTRIA_CONFIG"


def arquivo_config_padrao() -> Path:
    """Sem `--config`: a variável ORQUESTRIA_CONFIG (segunda instalação) ou o config.toml desta pasta."""
    return Path(os.environ[VARIAVEL_CONFIG]) if os.environ.get(VARIAVEL_CONFIG) else ENGINE_ROOT / "config.toml"


def config_dos_argumentos(argv: list[str]) -> tuple[Optional[str], list[str]]:
    """Para os scripts: tira `--config CAMINHO` da linha de comando e devolve (caminho, resto)."""
    resto, caminho, i = [], None, 0
    while i < len(argv):
        if argv[i] == "--config" and i + 1 < len(argv):
            caminho, i = argv[i + 1], i + 2
            continue
        resto.append(argv[i])
        i += 1
    return caminho, resto


def carregar_config(arquivo: Path | str | None = None,
                    sobrescrever: dict[str, Any] | None = None) -> Config:
    dados = copy.deepcopy(PADRAO)
    arq = Path(arquivo) if arquivo else arquivo_config_padrao()
    if arquivo is None and VARIAVEL_CONFIG in os.environ and not arq.exists():
        raise ConfigErro(f"{VARIAVEL_CONFIG} aponta para {arq}, que não existe.")
    if arq.exists():
        try:
            lido = tomllib.loads(arq.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ConfigErro(f"O arquivo {arq.name} tem um erro de escrita: {e}. "
                             "Dica: caminhos do Windows vão entre aspas simples ('C:\\pasta').") from e
        _validar(lido, arq.name)
        dados.update(lido)
    if sobrescrever:
        _validar(sobrescrever, "sobrescrever")
        dados.update(sobrescrever)
    cfg = Config(dados=dados)
    import re
    if cfg.resumo_manha_hora and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", cfg.resumo_manha_hora):
        raise ConfigErro(f"resumo_manha_hora deve ser HH:MM (ex.: '08:00') ou vazio; veio {cfg.resumo_manha_hora!r}.")
    if cfg.aprendizado_hora and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", cfg.aprendizado_hora):
        raise ConfigErro(f"aprendizado_hora deve ser HH:MM (ex.: '23:30') ou vazio; veio {cfg.aprendizado_hora!r}.")
    if cfg.limpeza_cache_hora and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", cfg.limpeza_cache_hora):
        raise ConfigErro(f"limpeza_cache_hora deve ser HH:MM (ex.: '10:00') ou vazio; veio {cfg.limpeza_cache_hora!r}.")
    if _sem_acento(str(cfg.dados["limpeza_cache_dia"]).strip().lower())[:3] not in DIAS_DA_SEMANA:
        raise ConfigErro("limpeza_cache_dia deve ser um dia da semana (ex.: 'segunda'); "
                         f"veio {cfg.dados['limpeza_cache_dia']!r}.")
    if not isinstance(cfg.dados["cofre"], str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,60}", cfg.dados["cofre"]):
        raise ConfigErro(f"cofre deve ser um nome simples (letras, números, _ . -); veio {cfg.dados['cofre']!r}.")
    if cfg.estado_backend not in ("arquivos", "supabase"):
        raise ConfigErro(f"estado_backend deve ser 'arquivos' ou 'supabase'; veio {cfg.dados['estado_backend']!r}.")
    if not isinstance(cfg.dados["acesso_ao_pc"], bool):
        raise ConfigErro(f"acesso_ao_pc deve ser true ou false; veio {cfg.dados['acesso_ao_pc']!r}.")
    if not isinstance(cfg.dados["modulos_desligados"], list) or not all(
            isinstance(n, str) for n in cfg.dados["modulos_desligados"]):
        raise ConfigErro("modulos_desligados deve ser uma lista de nomes (ex.: [\"jogos\", \"limpeza\"]).")
    extras = cfg.dados["aplicativos_extras"]
    if not isinstance(extras, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and v.lower().endswith(".exe") for k, v in extras.items()):
        raise ConfigErro("aplicativos_extras deve ser apelido = 'C:/caminho/programa.exe' (só .exe).")
    if cfg.env_path.resolve().is_relative_to(cfg.vault.resolve()):
        raise ConfigErro("O .env não pode ficar dentro do Vault. Ajuste 'pasta_privada'.")
    return cfg


def ler_env(caminho: Path | str) -> dict[str, str]:
    """Lê chave=valor de um .env simples (sem expandir variáveis). Origem: v2."""
    saida: dict[str, str] = {}
    p = Path(caminho)
    if not p.exists():
        return saida
    for linha in p.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        k, v = linha.split("=", 1)
        saida[k.strip()] = v.strip().strip('"').strip("'")
    return saida
