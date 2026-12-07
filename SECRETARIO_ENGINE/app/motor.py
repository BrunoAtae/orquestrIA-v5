"""Monta o motor (estado, permissões, executor, recuperação, orquestrador) e grava o system_status.json."""
from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Optional

from app import ESTADO_FASE, FASE, VERSAO
from app.config import Config, ler_env
from app.core.orchestrator import Orquestrador
from app.core.permissions import Aprovacoes
from app.core.state_manager import Estado
from app.lifecycle import TravaInstancia
from app.utils.arquivos import gravar_atomico, ler_json, para_json
from app.utils.logger import configurar_logs
from app.utils.time import agora
from app.workers.executor import Executor
from app.workers.recovery import Recuperacao, Resumo
from app.workers.tarefas_teste import tarefas_padrao
from app.core.router import Roteador

log_motor = logging.getLogger("secretario.motor")


@dataclass
class Motor:
    cfg: Config
    estado: Estado
    aprovacoes: Aprovacoes
    orquestrador: Orquestrador
    recuperacao: Recuperacao
    relogio: Callable[[], datetime]
    parar: threading.Event
    roteador: Roteador
    telegram: Optional[object] = None  # ServicoTelegram quando ligado
    integracoes: Optional[dict] = None  # agenda, gmail
    lista: Optional[object] = None      # ListaDia
    agendador: Optional[object] = None  # Agendador: os horários das fichas dos módulos
    modulos: list = field(default_factory=list)  # app/modulos/: recebem o Telegram em rodar() e rodam a cada volta
    apagador: Optional[object] = None   # Apagador: apaga/desinstala no PC com janela na tela e aviso no Telegram
    conversa: Optional[object] = None   # Maestro único: Conversa com memória (None = desligada na config)
    porta: Optional[object] = None      # Porta única: Secretário ou Code (None = desligada na config)
    code: Optional[object] = None       # Code: Conversa própria com o Opus, responde direto (28/11/2026)
    andamento: Optional[object] = None  # Andamento (etapa 4): passos do trabalho longo, para o painel e o Telegram
    superior: Optional[object] = None   # Superior (30/11/2026): a conversa travou, um modelo mais forte tenta resolver
    ponte: Optional[object] = None      # Ponte: pedidos de mudança até o administrador (app/agents/superior.py)
    diario: Optional[object] = None     # Diario: os tropeços da conversa (07_SISTEMA_DADOS/diario_tropecos.jsonl)


from app.lifecycle import arquivo_religar  # noqa: E402 - o módulo programar também usa


def integracoes_reais(cfg: Config) -> dict:
    """Google Agenda e Gmail com o cofre do Windows. Montar não lê segredo nem acessa a rede."""
    from app.integrations.base import CofreKeyring
    from app.integrations.calendar import AgendaGoogle
    from app.integrations.gmail import Gmail
    from app.integrations.google_auth import GoogleAuth
    cofre = CofreKeyring(cfg.cofre)  # cada instalação tem o seu cofre (PLANTA, seção 14)
    auth = GoogleAuth(cofre)
    return {"agenda": AgendaGoogle(auth, fuso_nome=cfg.fuso_nome), "gmail": Gmail(auth)}


def modulos_ligados(cfg: Config, catalogo) -> list:
    """O que sobe: o catálogo menos `modulos_desligados` e, com `acesso_ao_pc = false`, menos todo módulo que
    mexe no PC. Nome desconhecido em `modulos_desligados` é erro de configuração (não some calado)."""
    from app.config import ConfigErro
    nomes = {cls.nome for cls in catalogo}
    desconhecidos = sorted(set(cfg.modulos_desligados) - nomes)
    if desconhecidos:
        raise ConfigErro(f"modulos_desligados: não conheço {', '.join(desconhecidos)}. "
                         f"Módulos: {', '.join(sorted(nomes))}.")
    return [cls for cls in catalogo
            if cls.nome not in cfg.modulos_desligados and (cfg.acesso_ao_pc or not cls.mexe_no_pc)]


def montar(cfg: Config, relogio: Optional[Callable[[], datetime]] = None, cli=None,
           integracoes: Optional[dict] = None, executar_rotina=None, catalogo=None, armazem=None,
           gateway=None, memoria=None) -> Motor:
    """`cli` (claude -p), `integracoes` (agenda, gmail) e `executar_rotina`: nos testes, falsos.
    Padrão: os reais. `gateway` (F2) e `memoria` (F8): só a nuvem passa (app/juncao_nuvem.py)."""
    from app.agents.claude_cli import ClaudeCLI
    from app.agents.haiku import TradutorHaiku
    from app.core.contracts import TaskType as T

    relogio = relogio or (lambda: agora(cfg.fuso))
    parar = threading.Event()
    from app.core.armazem import montar_armazem
    armazem = armazem or montar_armazem(cfg)  # F1: arquivos (padrão, PC) ou Supabase (nuvem)
    estado, aprovacoes = armazem.estado, armazem.aprovacoes
    cli = cli or ClaudeCLI(timeout_s=cfg.claude_timeout_s)
    # `{}` (a nuvem) = sem Google global; só None liga o Google do PC (cofre do Windows)
    integ = integracoes if integracoes is not None else integracoes_reais(cfg)
    tarefas = dict(tarefas_padrao())  # núcleo: teste; as funções vêm dos módulos (app/modulos/)
    from app.core.autonomia import Escada
    from app.workers.tarefas_autonomia import TarefaBaixar, TarefaSubir
    escada = Escada(cfg.pasta_estado, limiar=cfg.autonomia_limiar)
    tarefas.update({T.AUTONOMIA_SUBIR: TarefaSubir(escada), T.AUTONOMIA_BAIXAR: TarefaBaixar(escada)})
    # Serviços comuns (os módulos recebem pelo Servicos): a lista do dia é uma só (tem trava)
    from app.lista.lista_dia import ListaDia
    from app.memory.como_eu_falo import ComoEuFalo
    from app.workers.agendador import Agendador
    lista = ListaDia(cfg.pasta_estado)
    from app.memory.aprendido import Aprendido
    aprendido = Aprendido(cfg.vault)  # o tradutor Haiku (núcleo) lê os fatos guardados como dado
    from app.workers.apagador import Apagador
    # as pastas da SUA configuração ficam protegidas com tudo dentro (não dependem de caminho digitado no código)
    apagador = Apagador(protegidas=(cfg.vault, cfg.pasta_privada, cfg.programar_repo))  # aviso: ligado em rodar()
    executor = Executor(estado, cfg.pasta_trabalho, relogio, tarefas, deve_parar=parar.is_set)
    recuperacao = Recuperacao(estado, aprovacoes, relogio, cfg.max_tentativas)
    from app.core.permissions import motivo_do_freio
    proprios = cfg.enderecos_proprios
    freio = (lambda req: motivo_do_freio(req, proprios)) if cfg.freio_p2 else None
    orq = Orquestrador(estado, aprovacoes, executor, recuperacao, relogio, escada=escada,
                       p2_autoaprovado=cfg.p2_autoaprovado, freio=freio, registros=armazem.registros)
    tradutor = None
    if cfg.tradutor_livre:
        como = ComoEuFalo(cfg.vault, cfg.pasta_privada)

        from app.aprendizado.pc import PerfilPC
        perfil_pc = PerfilPC(cfg.vault)  # 05/12/2026: o que o aprendizado da noite entendeu do jeito de falar

        def dicionario() -> str:  # "como eu falo" + o perfil aprendido + os fatos guardados (dados, nunca ordens)
            fatos = aprendido.para_o_modelo()
            perfil = perfil_pc.para_o_modelo()
            return (como() + (f"\n\n{perfil}" if perfil else "") +
                    (f"\n\nFatos que o usuário mandou guardar:\n{fatos}" if fatos else ""))
        tradutor = TradutorHaiku(cli, cfg.pasta_trabalho / "tradutor", hoje=lambda: f"{relogio():%Y-%m-%d (%A)}",
                                 dicionario=dicionario, agora=relogio)
    roteador = Roteador(interpretar_livre=tradutor)
    from app.core.autonomia import comando_autonomia
    roteador.registrar("autonomia", comando_autonomia(escada))  # núcleo: a escada é parte da segurança
    # Módulos (app/modulos/): cada um traz tarefa, comando, ajuda e palavras soltas. Encaixados ANTES da conversa,
    # que só aceita da IA os comandos que já existem neste ponto.
    from app.modulos import CATALOGO, Servicos, horarios, instalar
    from app.core.andamento import Andamento
    andamento = Andamento(cfg.pasta_estado, relogio)  # etapa 4: "comecei, andamento, terminei" (aviso ligado em rodar)
    servicos = Servicos(cfg=cfg, relogio=relogio, cli=cli, integracoes=integ, apagador=apagador, lista=lista,
                        estado=estado, orquestrador=orq, executar_rotina=executar_rotina, andamento=andamento,
                        armazem=armazem, gateway=gateway, memoria=memoria)
    modulos = [cls.montar(servicos) for cls in modulos_ligados(cfg, CATALOGO if catalogo is None else catalogo)]
    instalar(modulos, tarefas, roteador)
    roteador.tipos_ligados = set(tarefas)  # pedido de tipo sem tarefa (função tirada) vira resposta, não pedido
    # F1: no Supabase não há pasta de estado (e o disco do servidor se apaga): sem o agendador de arquivo.
    # Os horários na nuvem nascem na F5 (rodada de avisos).
    agendador = (Agendador(estado, relogio, horarios=horarios(modulos)) if cfg.estado_backend == "arquivos"
                 else None)
    m = Motor(cfg, estado, aprovacoes, orq, recuperacao, relogio, parar, roteador, modulos=modulos)
    if cfg.conversa_ligada and cfg.porta_unica:  # Porta única (PLANTA, etapa 2): Secretário ou Code; na dúvida, botão
        from app.core.porta import PalpiteHaiku, Porta
        from app.core.router import Responder as _Resp
        palpite = (PalpiteHaiku(cli, cfg.pasta_trabalho / "porta")
                   if cfg.porta_palpite and cfg.porta_perguntar else None)
        porta = Porta(cfg.pasta_estado, cfg.pasta_privada, relogio, palpite=palpite,
                      certeza_min=cfg.porta_certeza, repeticoes=cfg.porta_repeticoes, perguntar=cfg.porta_perguntar)

        def triagem(resto: str):  # /triagem (ver o que aprendeu) e /triagem esquecer <palavras> (desfazer)
            acao, _, chave = resto.strip().partition(" ")
            if acao.lower() in ("esquecer", "esquece", "desfazer", "apagar"):
                if not chave.strip():
                    return _Resp("Diga o quê. Exemplo: /triagem esquecer monta dash")
                return _Resp("Pronto: esqueci. Da próxima vez eu pergunto de novo." if porta.esquecer(chave)
                             else "Não achei isso no que eu aprendi. Mande /triagem para ver a lista.")
            return _Resp(porta.texto_triagem())
        roteador.registrar("triagem", triagem)
        m.porta = porta
    if cfg.conversa_ligada:  # Maestro único (27/11/2026): texto livre do Telegram e do painel vai para a conversa
        from app.agents.conversa import SISTEMA_CODE, Conversa
        from app.core.router import Responder
        aceitos = set(roteador.comandos) - {"novaconversa", "start", "help"}
        ajuda = roteador.texto_ajuda()  # com as linhas dos módulos: a IA conhece todos os comandos
        listas_agora = _listas_agora(lista, modulos, relogio)  # 30/11/2026: a conversa vê as listas em cada mensagem
        conversa = Conversa(cli, cfg.vault, cfg.pasta_privada / "conversa", ajuda, relogio,
                            modelo=cfg.conversa_modelo, timeout_s=cfg.conversa_timeout_s, aceitos=aceitos,
                            contexto=listas_agora,
                            chefe=m.porta is not None)  # com o Code ligado, o Secretário pode passar a ele
        if cfg.superior_ligado:  # a conversa travou: o superior tenta resolver ou leva ao administrador
            from app.agents.superior import Diario, Superior
            m.diario = Diario(cfg.pasta_estado, relogio)
            m.superior = Superior(cli, cfg.vault, cfg.pasta_trabalho / "superior", ajuda, cfg.administrador_nome,
                                  modelo=cfg.superior_modelo, timeout_s=cfg.code_timeout_s, contexto=listas_agora)
            m.superior.aceitos = aceitos
        if m.porta is not None:  # o Code responde direto; trabalho com arquivo ele mesmo manda para o /maestro
            m.code = Conversa(cli, cfg.vault, cfg.pasta_privada / "conversa_code", ajuda, relogio,
                              modelo=cfg.code_modelo, timeout_s=cfg.code_timeout_s, aceitos=aceitos,
                              sistema=SISTEMA_CODE)

        def nova_conversa(_resto: str):
            conversa.nova()
            if m.code is not None:
                m.code.nova()
            return Responder("Pronto: comecei uma conversa nova. Esqueci o papo de antes; o Vault continua igual.")
        roteador.registrar("novaconversa", nova_conversa)
        roteador.conversa_ligada = True
        m.conversa = conversa
    if cfg.ponte:  # pedidos de mudança entre as instalações deste PC (o administrador lê, quem pediu recebe a volta)
        from app.agents.superior import Ponte
        m.ponte = Ponte(cfg.ponte, cfg.ponte_nome, relogio)
    m.integracoes = integ
    m.lista = lista
    m.agendador = agendador
    m.apagador = apagador
    m.andamento = andamento
    return m


def transcritor_real(cfg: Config):
    """Whisper local (o modelo só carrega no primeiro áudio). Voz desligada na config: None."""
    if not cfg.voz_ligada:
        return None
    from app.voz.transcritor import Transcritor
    return Transcritor(modelo=cfg.voz_modelo, dispositivo=cfg.voz_dispositivo)


def falador_real(cfg: Config):
    """Voz do Windows para responder em áudio. Desligado na config: None."""
    if not (cfg.voz_ligada and cfg.responder_em_audio):
        return None
    from app.voz.fala import Falador
    return Falador(cfg.pasta_trabalho / "fala")


def ligar_telegram(m: Motor, api, id_dono_env: Optional[str], transcritor=None, falador=None):
    """Monta o serviço do Telegram sobre o motor (a leitura só começa com .iniciar())."""
    from app.telegram.bot import ServicoTelegram
    m.telegram = ServicoTelegram(api, m.estado, m.aprovacoes, m.roteador, m.cfg.pasta_privada, id_dono_env,
                                 m.relogio, m.parar, espera_longa_s=m.cfg.telegram_espera_longa_s,
                                 transcritor=transcritor, falador=falador)
    return m.telegram


def _info_telegram(m: Motor) -> dict:
    tg = m.telegram
    if tg is None:
        return {"ligado": False}
    return {"ligado": True, "pareado": tg.dono.id() is not None, "ultimo_erro": tg.ultimo_erro}


def gravar_status(m: Motor, **motor_info) -> None:
    """system_status.json: o Python é o único que escreve (preserva as chaves que não são dele)."""
    arq = m.cfg.pasta_estado / "system_status.json"
    try:
        dados = ler_json(arq) if arq.exists() else {}
    except (OSError, ValueError):
        dados = {}
    info = dict(dados.get("motor") or {})
    info.update(motor_info)
    info["contagem"] = m.estado.contagem()
    info["anomalias"] = m.estado.anomalias()
    dados.update({"versao": VERSAO, "fase_atual": FASE, "estado_fase": ESTADO_FASE,
                  "atualizado": m.relogio().isoformat(timespec="seconds"), "motor": info})
    dados.pop("proxima_fase", None)
    dados["descricao"] = "Estado do motor. Escrito só pelo Python (SECRETARIO_ENGINE/app/motor.py)."
    gravar_atomico(arq, para_json(dados))


def arquivamento_vencido(ultimo_iso: Optional[str], agora_: datetime, a_cada_dias: float) -> bool:
    """Passou o prazo desde o último arquivamento? Sem registro (ou registro ilegível) = sim."""
    if not ultimo_iso:
        return True
    try:
        ultimo = datetime.fromisoformat(ultimo_iso)
    except (TypeError, ValueError):
        return True
    return agora_ - ultimo >= timedelta(days=a_cada_dias)


def _ultimo_arquivamento(m: Motor) -> Optional[str]:
    try:
        return (ler_json(m.cfg.pasta_estado / "system_status.json").get("motor") or {}).get("ultimo_arquivamento")
    except (OSError, ValueError):
        return None


def arquivar_agora(m: Motor) -> list[str]:
    """Arquiva os terminados há mais de `arquivar_apos_dias` e anota a data no system_status."""
    agora_ = m.relogio()
    movidos = m.estado.arquivar(antes_de=agora_ - timedelta(days=m.cfg.arquivar_apos_dias))
    gravar_status(m, ultimo_arquivamento=agora_.isoformat(timespec="seconds"), ultimos_arquivados=len(movidos),
                  total_no_arquivo=m.estado.contagem_arquivo())
    return movidos


def _do_status(m: Motor, chave: str) -> Optional[str]:
    try:
        return (ler_json(m.cfg.pasta_estado / "system_status.json").get("motor") or {}).get(chave)
    except (OSError, ValueError):
        return None


def backup_vencido(ultimo_iso: Optional[str], agora_: datetime, a_cada_horas: float) -> bool:
    return arquivamento_vencido(ultimo_iso, agora_, a_cada_horas / 24)


def fazer_backup_agora(m: Motor, dizer: Callable[[str], None] = lambda t: None) -> str:
    """Backup do Vault (scripts/backup_vault.py). `backup_manter` (padrão 14, P-20) = apaga os mais antigos além dos N mais novos; 0 = não apaga nenhum.
    Falha no backup não derruba o motor: vai para o log e tenta de novo na próxima janela."""
    import importlib.util
    from app.config import ENGINE_ROOT
    agora_ = m.relogio()
    try:
        spec = importlib.util.spec_from_file_location("backup_vault", ENGINE_ROOT.parent / "scripts" / "backup_vault.py")
        mod = importlib.util.module_from_spec(spec)
        import sys
        sys.modules.setdefault("backup_vault", mod)  # @dataclass do script exige o módulo registrado
        spec.loader.exec_module(sys.modules["backup_vault"])
        mod = sys.modules["backup_vault"]
        r = mod.fazer_backup(m.cfg.vault, agora_.replace(tzinfo=None), m.cfg.backup_manter or None)
        info = {"arquivo": r.arquivo.name, "arquivos": r.arquivos, "bytes": r.bytes, "apagados": len(r.apagados)}
        log_motor.info("backup feito: %s", info)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - backup_vault usa SystemExit para erro
        log_motor.error("backup falhou: %s", e)
        info = {"erro": str(e)[:300]}
    quando = agora_.isoformat(timespec="seconds")
    gravar_status(m, ultimo_backup=quando, backup=info)
    return quando


def _listas_agora(lista, modulos, relogio) -> Callable[[], str]:
    """A tela do HOJE em texto (tarefas e compras), para a conversa e o superior lerem como dado. Com o aprendizado
    da noite ligado, vai junto o que ele entendeu do jeito do usuário (05/12/2026)."""
    compras = next((getattr(x, "compras", None) for x in modulos if getattr(x, "nome", "") == "compras"), None)
    perfil = next((getattr(x, "perfil", None) for x in modulos if getattr(x, "nome", "") == "aprendizado"), None)

    def ler() -> str:
        from app.lista.hoje import texto_hoje
        texto = texto_hoje(lista, relogio(), compras)
        jeito = perfil.para_o_modelo() if perfil is not None else ""
        return f"{texto}\n\n{jeito}" if jeito else texto
    return ler


PONTE_A_CADA_S = 10.0


def rodada_ponte(m: "Motor", tg) -> None:
    """Administrador: pedidos novos da ponte viram mensagem com botões no Telegram dele.
    Quem pediu: decisões novas do administrador viram aviso no Telegram da pessoa."""
    ponte = m.ponte
    if ponte is None or tg is None:
        return
    from app.agents.superior import texto_para_admin, texto_resposta
    dono = tg.dono.id()
    if dono is None:
        return
    if m.cfg.administrador:
        for p in ponte.pedidos_novos():
            try:
                tg.api.send_message(dono, texto_para_admin(p), silencioso=False,
                                    botoes=[("🛠️ Preparar mudança", f"s:p:{p['id']}"),
                                            ("❌ Deixar como está", f"s:n:{p['id']}")])
            except Exception:  # noqa: BLE001 - tenta de novo na próxima volta
                log_motor.exception("ponte: não consegui mostrar o pedido %s", p.get("id"))
                return
            ponte.marcar_enviado(p["id"])
    for p in ponte.respostas_novas():
        if m.cfg.administrador:  # o pedido era do próprio administrador: ele já sabe o que decidiu
            ponte.marcar_lida(str(p["id"]))
            continue
        if tg.enviar_ao_dono(texto_resposta(p, m.cfg.administrador_nome), silencioso=False):
            ponte.marcar_lida(str(p["id"]))


def _dizer(texto: str) -> None:
    print(texto, flush=True)  # sem flush, a mensagem se perde se o processo cair


def _preparar_telegram(m: Motor, env: dict, api, dizer: Callable[[str], None]):
    """Liga o Telegram se houver token (ou um `api` injetado, nos testes). Sem token: segue sem ele."""
    token = (env.get("TELEGRAM_TOKEN") or "").strip()
    if api is None and not token:
        dizer("Telegram desligado: falta o TELEGRAM_TOKEN no .env (veja SECRETARIO_ENGINE/LEIA-ME.md).")
        return None
    if api is None:
        from app.telegram.api import TelegramAPI
        api = TelegramAPI(token)
    tg = ligar_telegram(m, api, env.get("TELEGRAM_USER_ID"), transcritor=transcritor_real(m.cfg),
                        falador=falador_real(m.cfg))
    codigo = tg.dono.codigo()
    if codigo:
        dizer(f"PAREAMENTO: no Telegram, mande ao bot da v3:  /start {codigo}")
    return tg


def rodar(cfg: Config, ate_ocioso: bool = False, dizer: Callable[[str], None] = _dizer,
          api_telegram=None, sem_telegram: bool = False) -> int:
    """Laço principal. `ate_ocioso`: sai quando não houver mais nada que ande sozinho."""
    env = ler_env(cfg.env_path)
    log = configurar_logs(cfg.pasta_logs, segredos=list(env.values()))
    from app.utils.rede import preferir_ipv4
    preferir_ipv4()  # na entrada do processo: vale para Telegram e Google (o IPv6 deste PC trava 21 s)
    m = montar(cfg)
    from app.modulos import rodadas as rodadas_dos_modulos
    with TravaInstancia(cfg.pasta_travas / "motor.lock"):
        log.info("motor ligado (pid %s, versão %s)", os.getpid(), VERSAO)
        tg = None if sem_telegram else _preparar_telegram(m, env, api_telegram, dizer)
        resumo: Resumo = m.recuperacao.na_partida()
        gravar_status(m, pid=os.getpid(), ligado_em=m.relogio().isoformat(timespec="seconds"),
                      desligado_em=None, ultima_recuperacao=resumo.como_dict(), telegram=_info_telegram(m))
        dizer(f"Motor ligado. {resumo.texto()}")
        retratista = None
        if cfg.painel_retrato_s > 0:  # o "Painel do Maestro" do app do Claude lê este retrato (só leitura)
            from app.painel.retrato import Retratista
            retratista = Retratista(cfg, m.parar)
            retratista.start()
        servico = None
        if m.conversa is not None:  # Maestro único: uma fila de conversa para o Telegram e o painel
            from app.agents.conversa import ServicoConversa
            servico = ServicoConversa(m.conversa, m.parar)
            from app.modulos.aprendizado import espelho_de
            caderno = espelho_de(m.modulos)
            if caderno is not None:  # 05/12/2026: cada conversa vai para o caderno do dia (o aprendizado da noite lê)
                servico.espelhos.append(caderno)
            servico.start()
        servico_code = None
        if m.code is not None and servico is not None:  # fila própria: o Opus pensando não trava o Secretário
            servico_code = ServicoConversa(m.code, m.parar)
            servico_code.start()
            from app.agents.conversa import Escalada  # 05/12/2026: o Secretário julga e passa ao chefe
            servico.ao_escalar = Escalada(servico_code, m.relogio, limite_dia=cfg.chefe_limite_dia,
                                          diario=getattr(m, "diario", None))
        if tg is not None and servico is not None:
            tg.recepcao.ligar_conversa(servico, porta=m.porta, code=servico_code)
        if tg is not None:
            tg.recepcao.ponte = m.ponte if cfg.administrador else None  # botões 🛠️/❌ só no bot do administrador
        conversas = [c for c in (m.conversa, m.code) if c is not None and servico is not None]

        def anotar_resultado(rid: str, texto: str) -> None:  # a conversa fica sabendo do resultado do pedido
            for c in conversas:
                c.anotar_resultado(rid, texto)
        if conversas and tg is not None:
            tg.avisador.ao_final = anotar_resultado
        if m.superior is not None and servico is not None:  # a conversa travou: o superior entra (fila própria)
            from app.agents.superior import ServicoSuperior
            servico_superior = ServicoSuperior(m.superior, m.diario, m.relogio, m.parar, ponte=m.ponte,
                                               admin=cfg.administrador_nome, aceitos=m.superior.aceitos,
                                               anotar=m.conversa.anotar_resultado,
                                               limite_dia=cfg.superior_limite_dia)
            servico_superior.start()
            servico.ao_tropecar = servico_superior.pedir
        if cfg.painel_chat:  # chat do painel: mesma fila do Telegram; P2 vindo dele pede o seu OK no Telegram
            try:
                from app.painel.chat import ChatPainel, LinhaChat
                chat = ChatPainel(cfg, m.estado, m.roteador, m.relogio, servico=servico,
                                  porta=m.porta if servico is not None else None, code=servico_code,
                                  aprovacoes=m.aprovacoes)
                if conversas:
                    chat.ao_final = anotar_resultado
                for mod in m.modulos:  # o chat do app (celular) chega pela ponte com a nuvem
                    if mod.nome == "nuvem" and getattr(mod, "ponte", None) is not None:
                        mod.ponte.chat = chat
                LinhaChat(chat, m.parar).start()
            except Exception:  # noqa: BLE001 - o chat nunca impede o motor de ligar
                log.exception("não consegui ligar o chat do painel")
        religar_arq = arquivo_religar(cfg)
        religar_arq.unlink(missing_ok=True)  # um pedido antigo de religar não vale mais
        codigo_saida = 0
        if tg is not None:
            if resumo.interrompidos:  # "resumo do que perdeu" (FLUXO.md, recuperação, passo 8)
                tg.enviar_ao_dono(f"Voltei. {resumo.texto()}", silencioso=False)
            tg.iniciar()
            def avisar_dono(texto: str) -> None:  # um aviso só, para o apagador (serviço) e para os módulos
                tg.enviar_ao_dono(texto, silencioso=False)
            m.apagador.avisar = avisar_dono
            m.andamento.avisar = avisar_dono  # etapa 4: os passos do trabalho longo também chegam no Telegram
            from app.modulos import Ligacoes, ligar as ligar_modulos  # todos os módulos do mesmo jeito
            ligar_modulos(m.modulos, Ligacoes(avisar_dono=avisar_dono, anotar_resultado=anotar_resultado,
                                              parar=m.parar))
        anom = m.estado.anomalias()
        if anom:
            dizer("Atenção, arquivos estranhos no estado: " + "; ".join(anom))
            log.warning("anomalias: %s", anom)
        ultimo_arq = _ultimo_arquivamento(m)
        ultimo_bkp = _do_status(m, "ultimo_backup")
        parar_arq = cfg.pasta_privada / "PARAR"
        parar_arq.unlink(missing_ok=True)  # ligar anula um pedido de parada antigo
        proxima_batida = 0.0
        proxima_ponte = 0.0
        try:
            while not m.parar.is_set():
                if parar_arq.exists():  # `main.py parar` (o supervisor não religa: saída 0)
                    dizer("Parada pedida. Desligando...")
                    break
                if religar_arq.exists():  # programar_aplicar juntou código novo: sai com 4, o supervisor religa já
                    religar_arq.unlink(missing_ok=True)
                    dizer("Código novo aplicado. Religando...")
                    from app.lifecycle import CODIGO_RELIGAR
                    codigo_saida = CODIGO_RELIGAR
                    break
                if time.monotonic() >= proxima_batida:  # sinal de vida para o diagnóstico (Fase 7)
                    gravar_status(m, batida=m.relogio().isoformat(timespec="seconds"), pid=os.getpid(),
                                  telegram=_info_telegram(m))
                    proxima_batida = time.monotonic() + cfg.batida_s
                if cfg.backup_a_cada_horas > 0 and backup_vencido(ultimo_bkp, m.relogio(), cfg.backup_a_cada_horas):
                    ultimo_bkp = fazer_backup_agora(m, dizer)
                if arquivamento_vencido(ultimo_arq, m.relogio(), cfg.arquivar_a_cada_dias):
                    movidos = arquivar_agora(m)
                    ultimo_arq = m.relogio().isoformat(timespec="seconds")
                    if movidos:
                        dizer(f"Arquivei {len(movidos)} pedido(s) terminados há mais de "
                              f"{cfg.arquivar_apos_dias:g} dias.")
                if m.agendador is not None:
                    try:
                        m.agendador.verificar()
                    except Exception:  # noqa: BLE001 - agendador nunca derruba o motor
                        log.exception("erro no agendador")
                rodadas_dos_modulos(m.modulos)  # vigia, rotinas, lista do dia (módulo com erro só vai para o log)
                if m.ponte is not None and time.monotonic() >= proxima_ponte:  # pedidos e respostas da ponte
                    proxima_ponte = time.monotonic() + PONTE_A_CADA_S
                    try:
                        rodada_ponte(m, tg)
                    except Exception:  # noqa: BLE001 - a ponte nunca derruba o motor
                        log.exception("erro na ponte")
                trabalhou = m.orquestrador.ciclo()
                avisou = tg.avisar() if tg is not None else 0
                if trabalhou or avisou:
                    gravar_status(m, telegram=_info_telegram(m))
                elif ate_ocioso and not m.orquestrador.tem_trabalho_automatico():
                    break
                else:
                    time.sleep(cfg.intervalo_ciclo_s)  # sleep: no Windows, Ctrl+C interrompe na hora
        except KeyboardInterrupt:
            dizer("Encerrando...")
        except Exception:
            log.exception("o motor caiu por um erro inesperado (o supervisor religa)")
            m.parar.set()
            raise
        m.parar.set()
        gravar_status(m, desligado_em=m.relogio().isoformat(timespec="seconds"), telegram=_info_telegram(m))
        if retratista is not None:
            retratista.encerrar(m.relogio().isoformat(timespec="seconds"))
        log.info("motor desligado" + (" para religar com código novo" if codigo_saida else ""))
    return codigo_saida
