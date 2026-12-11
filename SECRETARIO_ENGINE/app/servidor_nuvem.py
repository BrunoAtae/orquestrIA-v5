"""F3: o servidor na nuvem (Railway). Um processo só: `python main.py nuvem`.

- A API (FastAPI + uvicorn) atende o app na linha principal, em 0.0.0.0:$PORT.
- O laço do motor roda numa linha (thread) separada, lendo a fila do Supabase. É o mesmo motor do PC
  (`app/motor.py`), montado com o armazém do Supabase (F1). Sem Telegram, sem painel local, sem supervisor:
  se o processo cair, o Railway religa.
- O Railway manda SIGTERM para desligar: o uvicorn para de aceitar pedidos e, quando ele volta, o laço é parado
  com calma (o pedido em andamento termina o passo; o que ficar pela metade a próxima partida recupera).

Variáveis (nenhuma no código): SUPABASE_URL, SUPABASE_CHAVE_SERVICO, SUPABASE_CHAVE_PUBLICA, ORQUESTRIA_ADMIN_ID,
PORT (o Railway define). Opcionais: FIREBASE_CONTA_JSON_B64 (push), ORQUESTRIA_CONFIG_NUVEM (caminho do toml),
ORQUESTRIA_WEB=desligado (tira a página /web do ar).
"""
from __future__ import annotations

import logging
import os
import sys
import threading
import time
from typing import Callable, Mapping, Optional

from app.config import Config, ConfigErro
from app.core.state_manager import EstadoErro

log = logging.getLogger("secretario.nuvem")

BATIDA_S = 30   # renova o sinal de vida dos pedidos em execução (F1, 4b)


class LacoNuvem(threading.Thread):
    """O laço do motor na nuvem. Erro numa volta vai para o log e a volta seguinte tenta de novo."""

    def __init__(self, motor, intervalo_s: float, monotonic: Callable[[], float] = time.monotonic):
        super().__init__(name="laco-motor-nuvem", daemon=True)
        self.motor = motor
        self.intervalo_s = intervalo_s
        self.monotonic = monotonic
        self.rodadas: list[Callable[[], None]] = []   # F5: a rodada de avisos entra aqui
        self.erros = 0
        self._proxima_batida = 0.0
        self._acordar = threading.Event()

    def acordar(self) -> None:
        """Chegou pedido novo (ou um OK): a próxima volta é agora, sem esperar o intervalo."""
        self._acordar.set()

    def parar(self) -> None:
        self.motor.parar.set()
        self._acordar.set()

    def volta(self) -> bool:
        estado = self.motor.estado
        if hasattr(estado, "bater") and self.monotonic() >= self._proxima_batida:
            self._proxima_batida = self.monotonic() + BATIDA_S
            estado.bater()
        for rodada in list(self.rodadas):
            try:
                rodada()
            except Exception:  # noqa: BLE001 - uma rodada com erro não para as outras nem o motor
                self.erros += 1
                log.exception("erro numa rodada do servidor")
        return self.motor.orquestrador.ciclo()

    def run(self) -> None:
        log.info("laço do motor na nuvem ligado")
        while not self.motor.parar.is_set():
            try:
                trabalhou = self.volta()
            except EstadoErro as e:
                self.erros += 1
                log.warning("volta do motor sem banco: %s", e)
                trabalhou = False
            except Exception:  # noqa: BLE001 - o laço não cai; o Railway só religa se o processo morrer
                self.erros += 1
                log.exception("erro inesperado no laço do motor")
                trabalhou = False
            if not trabalhou:
                self._acordar.wait(self.intervalo_s)
            self._acordar.clear()
        log.info("laço do motor na nuvem desligado")


def _exigir(env: Mapping[str, str], *nomes: str) -> None:
    faltam = [n for n in nomes if not (env.get(n) or "").strip()]
    if faltam:
        raise ConfigErro(f"faltam variáveis de ambiente: {', '.join(faltam)}")


def id_admin(valor: str) -> str:
    """O ORQUESTRIA_ADMIN_ID sem espaço, aspas nem maiúscula (colar com aspas no Railway quebrava a comparação e a
    assinatura recusava o próprio dono). Valor que não é um ID de usuário: avisa no log e fica vazio."""
    from app.gateway.contrato import eh_uuid
    limpo = (valor or "").strip().strip("\"'").strip().lower()
    if limpo and not eh_uuid(limpo):
        log.error("ORQUESTRIA_ADMIN_ID não parece um User UID do Supabase (formato xxxxxxxx-xxxx-...): "
                  "ninguém será administrador e a assinatura não atende ninguém")
        return ""
    return limpo


def url_supabase(url: str) -> str:
    """O endereço do projeto, sem nada no fim. O painel do Supabase às vezes mostra com "/rest/v1/" e as pessoas colam
    assim; o servidor põe /rest/v1, /auth/v1 e /storage/v1 sozinho."""
    limpo = (url or "").strip().rstrip("/")
    for sufixo in ("/rest/v1", "/auth/v1", "/storage/v1"):
        if limpo.endswith(sufixo):
            log.warning("SUPABASE_URL veio com %s no fim; usando só o endereço do projeto", sufixo)
            limpo = limpo[: -len(sufixo)].rstrip("/")
    return limpo


def montar_nuvem(cfg: Config, env: Mapping[str, str] = os.environ, transporte=None, login=None,
                 relogio=None, gateway=None, memoria=None, conector=None):
    """(motor, app, laço) prontos, sem ligar nada. `transporte` e `login`: falsos nos testes.
    `gateway` (F2) e `memoria` (F8): None = montados pelas variáveis (app/juncao_nuvem.py); nos testes, falsos.
    `conector` (F7): None = o ConectorOAuth das variáveis; o modo demo passa a conta Google de exemplo."""
    if cfg.estado_backend != "supabase":
        raise ConfigErro("na nuvem o estado tem que ser supabase (estado_backend = \"supabase\")")
    _exigir(env, "SUPABASE_URL", "SUPABASE_CHAVE_SERVICO", "SUPABASE_CHAVE_PUBLICA")
    env = {**env, "SUPABASE_URL": url_supabase(env["SUPABASE_URL"]),
           "ORQUESTRIA_ADMIN_ID": id_admin(env.get("ORQUESTRIA_ADMIN_ID", ""))}
    from app.api.login_nuvem import ConferidorLogin
    from app.api.nuvem import criar_app_nuvem
    from app.core.armazem import montar_armazem
    from app.motor import montar
    from app.utils.time import agora
    relogio = relogio or (lambda: agora(cfg.fuso))
    armazem = montar_armazem(cfg, env=env, transporte=transporte, agora=relogio)
    # Junção da Frente B: Gateway (F2) e memória (F8). O aviso ao dono procura o avisador quando ele existir.
    avisos: dict = {}
    admin = (env.get("ORQUESTRIA_ADMIN_ID") or "").strip().lower()

    def avisar_dono(texto: str) -> None:
        log.warning("aviso ao dono: %s", texto)
        avisador = avisos.get("avisador")
        if avisador is not None and admin:
            try:
                avisador.avisar(admin, "OrquestrIA", texto[:300])
            except Exception:  # noqa: BLE001 - o aviso nunca derruba a chamada de IA
                log.exception("não consegui avisar o dono")
    from app.juncao_nuvem import montar_gateway_nuvem, montar_memoria_nuvem
    if gateway is None:
        try:
            gateway = montar_gateway_nuvem(env, armazem.registros, relogio, avisar_dono)
        except (ValueError, NotImplementedError) as e:
            raise ConfigErro(f"Gateway de IA: {e}") from None
    if memoria is None:
        memoria = montar_memoria_nuvem(env, armazem.registros, relogio)
    if memoria is not None and getattr(memoria, "cliente", "") is None:  # perfil e combinados no contexto (018)
        memoria.cliente = armazem.cliente
        if getattr(memoria, "licoes", "") is None and getattr(memoria, "indice", None) is not None:
            from app.aprendizado.licoes import Licoes   # lições compartilhadas do Maestro (019)
            memoria.licoes = Licoes(armazem.cliente, memoria.indice.embedder)
    if gateway is None and "maestro" not in cfg.modulos_desligados:  # sem Gateway, o Maestro não tem com quem falar
        cfg = Config({**cfg.dados, "modulos_desligados": [*cfg.dados["modulos_desligados"], "maestro"]})
    motor = montar(cfg, relogio=relogio, armazem=armazem, integracoes={}, gateway=gateway, memoria=memoria)
    login = login or ConferidorLogin(env["SUPABASE_URL"], env["SUPABASE_CHAVE_PUBLICA"], transporte)
    extras = _rotas_extras(cfg, env, armazem, motor, transporte, relogio, conector)
    app = criar_app_nuvem(armazem, login, cfg, admin_id=env.get("ORQUESTRIA_ADMIN_ID", ""), relogio=relogio,
                          rotas_extras=extras)
    laco = LacoNuvem(motor, cfg.intervalo_ciclo_s)
    app.state.motor, app.state.laco = motor, laco
    app.state.gateway, app.state.memoria = gateway, memoria
    app.state.ctx.acordar = laco.acordar
    _ligar_extras(cfg, env, armazem, motor, laco, app, transporte, relogio)
    avisos["avisador"] = app.state.avisador
    _ligar_frente_b(motor, laco, app, memoria)
    _ligar_aprendizado(env, armazem, gateway, memoria, laco, relogio)
    return motor, app, laco


def _ligar_aprendizado(env, armazem, gateway, memoria, laco, relogio) -> None:
    """05/12/2026: o aprendizado da noite (app/aprendizado/). Sem Gateway, fica desligado (não há IA)."""
    from app.aprendizado.rodada import montar_rodada
    rodada = montar_rodada(armazem.cliente, gateway, memoria, armazem.registros, relogio, dict(env))
    if rodada is not None:  # linha própria: o Sonnet pensando não trava os pedidos do app
        laco.rodadas.append(a_cada(RODADA_APRENDIZADO_S, em_segundo_plano(rodada.uma_volta, "aprendizado")))
    laco.aprendizado = rodada


def em_segundo_plano(funcao: Callable[[], object], nome: str) -> Callable[[], None]:
    """Roda `funcao` numa linha própria; se a vez anterior ainda não terminou, esta vez é pulada."""
    rodando = threading.Event()

    def trabalhar() -> None:
        try:
            funcao()
        except Exception:  # noqa: BLE001 - erro na linha própria vai para o log e não derruba nada
            log.exception("erro na rodada %s", nome)
        finally:
            rodando.clear()

    def disparar() -> None:
        if rodando.is_set():
            return
        rodando.set()
        threading.Thread(target=trabalhar, name=f"rodada-{nome}", daemon=True).start()
    return disparar


RODADA_APRENDIZADO_S = 60.0  # olha a hora uma vez por minuto; trabalha só depois da hora marcada


def _rotas_extras(cfg, env, armazem, motor, transporte, relogio, conector=None) -> list:
    """Rotas das outras partes do servidor (cada frente acrescenta a sua aqui)."""
    from app.api.integracoes_nuvem import rotas_integracoes   # F7: Google e Spotify de cada usuário
    if conector is None:
        from app.integrations.oauth_web import ConectorOAuth
        conector = ConectorOAuth(armazem.cliente, env, transporte=transporte, relogio=relogio)
    for m in motor.modulos:            # as tarefas de Agenda, Gmail e Spotify usam o mesmo conector
        if m.nome == "integracoes_nuvem":
            m.conector = conector
    from app.api.saude_nuvem import rotas_saude               # o dono confere a IA sem abrir o log do Railway
    from app.api.aprendizado_nuvem import rotas_aprendizado   # sugestões do aprendizado da noite (018)
    rotas = [rotas_integracoes(conector), rotas_saude, rotas_aprendizado]
    equipe = _equipe_do_maestro(motor)
    if equipe is not None:             # F6: link temporário das entregas do Maestro
        from app.api.maestro_nuvem import rotas_maestro
        rotas.append(rotas_maestro(lambda: equipe.entregas))
    from app.api.web_nuvem import rotas_web, web_ligada  # versão web: a conversa no navegador (/web)
    if web_ligada(env):
        rotas.append(rotas_web(env["SUPABASE_URL"], env["SUPABASE_CHAVE_PUBLICA"]))
    return rotas


def _equipe_do_maestro(motor):
    return next((getattr(m, "equipe", None) for m in motor.modulos if m.nome == "maestro"), None)


def _ligar_frente_b(motor, laco, app, memoria) -> None:
    """F6: a parte "no seu PC" do Maestro vira trabalho das mãos locais (app Windows). F8: rodada das notas."""
    equipe = _equipe_do_maestro(motor)
    if equipe is not None:
        from app.api.maos_nuvem import maos_de

        def criar_trabalho_pc(dono, espaco, request_id, tipo, payload):
            return maos_de(app).criar_trabalho_pc(dono, espaco, request_id, tipo, payload)
        equipe.criar_trabalho_pc = criar_trabalho_pc
    if memoria is not None:
        laco.rodadas.append(a_cada(RODADA_MEMORIA_S, memoria.rodada.uma_volta))


RODADA_MEMORIA_S = 60.0  # o laço gira a cada ~2 s; indexar notas uma vez por minuto basta


def a_cada(segundos: float, funcao: Callable[[], object], relogio: Callable[[], float] = time.monotonic):
    """Roda `funcao` no máximo uma vez a cada `segundos` (a primeira vez, já)."""
    ultima: list[float] = []

    def rodada() -> None:
        agora_ = relogio()
        if ultima and agora_ - ultima[0] < segundos:
            return
        ultima[:] = [agora_]
        funcao()
    return rodada


def _ligar_extras(cfg, env, armazem, motor, laco, app, transporte, relogio) -> None:
    """Ligações depois de montar (avisos, rodadas). Cada frente acrescenta a sua aqui."""
    from app.api.avisos_nuvem import ligar_avisos, montar_avisador
    app.state.avisador = montar_avisador(env, armazem.cliente, transporte=transporte)  # sem FIREBASE_CONTA_JSON_B64: desligado
    ligar_avisos(motor, app.state.avisador)
    from app.api.maos_nuvem import maos_de
    maos = maos_de(app)
    laco.rodadas.append(lambda: maos.rodada_pc_desligado(app.state.avisador))  # "seu PC parece desligado"
    from app.secretario.rodada_avisos import RodadaAvisos   # F5: lembretes, remédios, contas e aniversários
    laco.rodadas.append(RodadaAvisos(armazem.cliente, lambda: app.state.avisador, armazem.registros, relogio))
    from app.aprendizado.iniciativas import RodadaIniciativas   # iniciativas aprovadas, no horário (020)
    laco.rodadas.append(RodadaIniciativas(armazem.cliente, lambda: app.state.avisador, armazem.registros, relogio))


def _servir_uvicorn(app, porta: int) -> None:
    import uvicorn
    uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=porta, log_level="info", proxy_headers=True,
                                  forwarded_allow_ips="*")).run()


def rodar_nuvem(cfg: Config, env: Mapping[str, str] = os.environ, transporte=None,
                servir: Optional[Callable] = None) -> int:
    """Liga a API e o laço do motor. Devolve o código de saída (0 ok, 2 configuração)."""
    try:
        motor, app, laco = montar_nuvem(cfg, env=env, transporte=transporte)
    except ConfigErro as e:
        print(f"Configuração inválida: {e}", file=sys.stderr)
        return 2
    try:
        resumo = motor.recuperacao.na_partida()
        log.info("servidor na nuvem ligando. %s", resumo.texto())
    except EstadoErro as e:  # banco fora na partida: liga assim mesmo; o laço tenta de novo
        log.warning("recuperação na partida sem banco: %s", e)
    laco.start()
    try:
        if servir is not None:
            servir(app)
        else:
            _servir_uvicorn(app, int(env.get("PORT") or 8080))
    finally:
        laco.parar()
        laco.join(30)
    return 0
