"""Chat do Painel do Maestro (27/11/2026, decisão do usuário: "Sim, monta o chat").

Caminho de uma mensagem:
1. A página do app grava `<pasta_privada>/painel/entrada/<id>.json` ({"id", "texto"}): é a única coisa que ela grava.
2. Esta linha de execução lê a caixa, passa o texto pelo MESMO roteador do Telegram e responde em
   `<pasta_privada>/painel/conversa.json` (escrito só pelo Python; a página só lê).
3. Pedido criado aqui tem origem "painel". Ela NÃO está em ORIGENS_DO_DONO, então todo P2 vindo do painel
   pede o seu ✅ no Telegram (freio). Motivo: qualquer programa da sua conta do Windows consegue gravar
   nessa pasta; o painel faz pedidos, mas aprovar continua só no Telegram.

4. App do celular (P-56, 03/12/2026): a mensagem chega pela nuvem (`receber`, canal "celular", só depois do login
   no Supabase). Pedido dela tem origem "celular" e, quando precisa do OK, os botões ✅/❌ aparecem AQUI também
   (decisão do usuário: "a confirmação P2 continua pelos 2"), com a mesma regra do Telegram (`decidir_clique`).
   Botão de aprovar vindo da pasta do painel (qualquer programa do PC grava nela) continua recusado.

- Nunca altera pedido existente: só cria (Estado.criar, com chave "painel:<id>") e acompanha até o fim.
- Mensagem com nome, tamanho ou conteúdo estranho é descartada e anotada no log.
- Erro aqui nunca derruba o motor: vira log e a próxima volta tenta de novo.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from app.config import Config
from app.core import porta as pt
from app.core.contracts import TERMINAIS, Status, TaskType
from app.core.permissions import rodada
from app.core.router import Consultar, Conversar, NovoPedido, Responder, Roteador
from app.core.state_manager import Estado, EstadoErro
from app.telegram import textos
from app.telegram.callbacks import callbacks_aprovacao, decidir_clique, ler_clique
from app.utils.arquivos import gravar_atomico, ler_json, para_json

log = logging.getLogger("secretario.painel")

ORIGEM = "painel"
ORIGEM_IA = "painel_ia"  # comando que a IA da conversa sugeriu (PLANTA, seção 8). Também fora de ORIGENS_DO_DONO
CELULAR = "celular"      # canal (e origem dos pedidos) do app pela nuvem; fora de ORIGENS_DO_DONO: P2 pede OK
RE_RUMO = re.compile(r"^/rumo ([0-9a-f]{8}) ([sc])$")  # botão da porta única, gravado pela página como mensagem
RE_DECIDIR = re.compile(r"^/decidir (\S+)$")  # botão ✅/❌ do chat do app: "/decidir a:REQ-...:1:abcd1234"
TROCAS_NA_NUVEM = 25    # decisão do usuário (03/12/2026): o celular mostra as últimas 25 trocas
AVISO_OK_APP = "🔐 Este pedido precisa do seu OK. Aprove aqui ou no Telegram."
RE_NOME = re.compile(r"^[A-Za-z0-9_-]{8,64}\.json$")
LIMITE_ARQUIVO = 16 * 1024      # bytes de um arquivo da caixa de entrada
LIMITE_TEXTO = 2000             # caracteres de uma mensagem
POR_VOLTA = 5                   # mensagens tratadas por volta (o resto fica para a próxima)
GUARDAR = 200                   # mensagens guardadas na conversa
ESPERA_ESCRITA_S = 30           # JSON quebrado mais novo que isso pode estar sendo gravado: espera
AVISO_OK = "🔐 Este pedido precisa do seu OK. Aprove ou negue no Telegram; eu aviso aqui quando terminar."


def pasta_entrada(cfg: Config) -> Path:
    return cfg.pasta_privada / "painel" / "entrada"


def arquivo_conversa(cfg: Config) -> Path:
    return cfg.pasta_privada / "painel" / "conversa.json"


def consultar(estado: Estado, c: Consultar) -> str:
    """Mesma resposta do Telegram para status e pedidos (leitura, P0)."""
    if c.qual == "status":
        return textos.texto_contagem(estado.contagem())
    if c.qual == "pedido" and c.request_id:
        try:
            return textos.texto_pedido(estado.carregar(c.request_id))
        except EstadoErro:
            return textos.texto_pedido(None)
    recentes = sorted(estado.listar(), key=lambda r: r.created_at, reverse=True)[:10]
    if not recentes:
        return "Nenhum pedido ativo."
    return "Pedidos mais recentes:\n" + "\n".join(textos.linha_estado(r) for r in recentes)


class ChatPainel:
    def __init__(self, cfg: Config, estado: Estado, roteador: Roteador, relogio: Callable[[], datetime],
                 servico=None, porta=None, code=None, aprovacoes=None):
        self.cfg, self.estado, self.roteador, self.relogio = cfg, estado, roteador, relogio
        self.aprovacoes = aprovacoes  # None = botões ✅/❌ no app desligados (aprovar só no Telegram)
        self._origem = ORIGEM         # origem dos pedidos da mensagem que está sendo tratada agora
        self.servico = servico  # Maestro único: ServicoConversa (a mesma conversa do Telegram); None = sem conversa
        self.code = code        # Code: ServicoConversa com o Opus (None = o Code cai no /maestro, como antes)
        self.porta = porta      # Porta única: Secretário ou Code (None = todo texto livre vai para a conversa)
        self.ao_final = None    # (request_id, texto) -> None: a conversa fica sabendo do resultado (ligado no motor)
        self.entrada = pasta_entrada(cfg)
        self.arquivo = arquivo_conversa(cfg)
        self.entrada.mkdir(parents=True, exist_ok=True)
        self._trava = threading.RLock()  # a resposta da conversa chega por outra linha de execução
        self.conversa = self._ler()
        self._pensando_gravado = self.conversa["pensando"]  # "pensando" velho de antes de religar é corrigido na 1ª volta
        for s in (servico, code):
            if s is not None:
                s.espelhos.append(self.espelhar)

    # ---------------------------------------------------------------- conversa (só o Python escreve)
    def _ler(self) -> dict[str, Any]:
        try:
            d = ler_json(self.arquivo) if self.arquivo.exists() else {}
        except (OSError, ValueError):
            log.warning("chat: conversa.json ilegível; começando uma nova")
            d = {}
        return {"mensagens": list(d.get("mensagens") or []), "pendentes": dict(d.get("pendentes") or {}),
                "pensando": bool(d.get("pensando"))}

    def _pensando(self) -> bool:
        return any(s is not None and s.pendentes() > 0 for s in (self.servico, self.code))

    def _gravar(self) -> None:
        with self._trava:
            self.conversa["mensagens"] = self.conversa["mensagens"][-GUARDAR:]
            self.conversa["atualizado"] = self._agora()
            self.conversa["pensando"] = self._pensando_gravado = self._pensando()
            gravar_atomico(self.arquivo, para_json(self.conversa))

    def _agora(self) -> str:
        return self.relogio().isoformat(timespec="seconds")

    def _dizer(self, texto: str, responde_a: str, pedido: Optional[str] = None,
               opcoes: Optional[list[dict]] = None) -> None:
        m = {"de": "maestro", "texto": str(texto)[:4000], "quando": self._agora(), "responde_a": responde_a,
             "pedido": pedido}
        if opcoes:  # botões: a página grava o `texto` da opção na caixa de entrada, como uma mensagem sua
            m["opcoes"] = opcoes
        self.conversa["mensagens"].append(m)

    def _ja_vi(self, mid: str) -> bool:
        return any(m.get("id") == mid for m in self.conversa["mensagens"] if m.get("de") == "voce")

    # ---------------------------------------------------------------- uma volta
    def volta(self) -> int:
        """Trata a caixa de entrada e acompanha os pedidos. Devolve quantas mensagens novas escreveu."""
        with self._trava:
            antes = len(self.conversa["mensagens"])
            mudou = False
            for arq in self._caixa()[:POR_VOLTA]:
                mudou = self._uma_entrada(arq) or mudou
            mudou = self._acompanhar() or mudou
            if mudou or self._pensando() != self._pensando_gravado:
                self._gravar()
            return len(self.conversa["mensagens"]) - antes

    def _caixa(self) -> list[Path]:
        try:
            return sorted((p for p in self.entrada.iterdir() if p.is_file() and p.suffix == ".json"),
                          key=lambda p: p.stat().st_mtime)
        except OSError:
            return []

    def _descartar(self, arq: Path, motivo: str) -> None:
        log.warning("chat: descartei %s (%s)", arq.name, motivo)
        arq.unlink(missing_ok=True)

    def _uma_entrada(self, arq: Path) -> bool:
        if not RE_NOME.match(arq.name):
            self._descartar(arq, "nome fora do padrão")
            return False
        try:
            if arq.stat().st_size > LIMITE_ARQUIVO:
                self._descartar(arq, "grande demais")
                return False
            d = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            try:
                novo = time.time() - arq.stat().st_mtime < ESPERA_ESCRITA_S
            except OSError:
                return False
            if not novo:
                self._descartar(arq, "conteúdo ilegível")
            return False
        mid = arq.stem
        texto = d.get("texto") if isinstance(d, dict) else None
        if not isinstance(texto, str) or not texto.strip():
            self._descartar(arq, "sem texto")
            return False
        if self._ja_vi(mid):  # caiu depois de responder e antes de apagar: não responde de novo
            arq.unlink(missing_ok=True)
            return False
        self._tratar_texto(mid, texto.strip(), canal=None)
        self._gravar()  # grava antes de apagar: se cair no meio, o _ja_vi evita resposta dobrada
        arq.unlink(missing_ok=True)
        return True

    def receber(self, mid: str, texto: str, canal: str = CELULAR) -> bool:
        """Mensagem que não veio da pasta (o app pela nuvem). Mesma conversa e mesmo roteador.
        Repetida (mesmo `mid`) não é respondida de novo. Devolve se tratou."""
        with self._trava:
            texto = (texto or "").strip()
            if not texto or self._ja_vi(mid):
                return False
            self._tratar_texto(mid, texto, canal)
            self._gravar()
            return True

    def _tratar_texto(self, mid: str, texto: str, canal: Optional[str]) -> None:
        clique = RE_RUMO.match(texto)
        if clique:  # botão "Secretário ou Code?" (ou "era para o outro")
            self._clique_rumo(mid, clique.group(1), pt.DE_CURTO[clique.group(2)])
            return
        decidir = RE_DECIDIR.match(texto)
        if decidir:  # botão ✅/❌ do chat do app
            self._clique_decidir(mid, decidir.group(1), canal)
            return
        voce = {"de": "voce", "id": mid, "texto": texto[:LIMITE_TEXTO], "quando": self._agora()}
        if canal:
            voce["via"] = canal
        self.conversa["mensagens"].append(voce)
        if len(texto) > LIMITE_TEXTO:
            self._dizer(f"Mensagem longa demais (máximo {LIMITE_TEXTO} caracteres). Pode dividir em partes?", mid)
            return
        self._origem = CELULAR if canal == CELULAR else ORIGEM
        try:
            self._responder(mid, texto)
        finally:
            self._origem = ORIGEM

    # ---------------------------------------------------------------- ✅/❌ no chat do app
    def _canal(self, mid: str) -> Optional[str]:
        for m in reversed(self.conversa["mensagens"]):
            if m.get("de") == "voce" and m.get("id") == mid:
                return m.get("via")
        return None

    def _tirar_botoes(self, rid: str) -> None:
        for m in self.conversa["mensagens"]:
            if any(f":{rid}:" in str(o.get("texto", "")) for o in m.get("opcoes") or []):
                m.pop("opcoes", None)

    def _clique_decidir(self, mid: str, dado: str, canal: Optional[str]) -> None:
        lido = ler_clique(dado)
        rotulo = "❌ Negar" if dado.startswith("n:") else "✅ Aprovar"
        self.conversa["mensagens"].append({"de": "voce", "id": mid, "texto": rotulo, "quando": self._agora(),
                                           **({"via": canal} if canal else {})})
        if canal != CELULAR or self.aprovacoes is None:
            self._dizer("Por aqui não dá para aprovar. Aprove no Telegram ou no app do celular.", mid)
            return
        if lido is None:
            self._dizer("Botão desconhecido.", mid)
            return
        aprovar, rid, n, h8 = lido
        try:
            req = self.estado.carregar(rid)
        except EstadoErro:
            self._dizer("Pedido não encontrado.", mid)
            return
        _, final = decidir_clique(self.estado, self.aprovacoes, self.relogio, req, aprovar, n, h8,
                                  por="celular:app")
        self._tirar_botoes(rid)
        self._dizer(final or "Nada foi decidido.", mid, rid)

    def avisar(self, texto: str) -> None:
        """Um aviso do motor no chat, sem ser resposta a uma mensagem (ex.: botão do app recusado)."""
        with self._trava:
            self._dizer(texto, "")
            self._gravar()

    def recentes(self, trocas: int = TROCAS_NA_NUVEM) -> dict[str, Any]:
        """O que vai para a nuvem: a conversa a partir da sua `trocas`-ésima mensagem mais recente."""
        with self._trava:
            return {"mensagens": trecho(self.conversa["mensagens"], trocas), "pensando": bool(self._pensando())}

    def _responder(self, mid: str, texto: str) -> None:
        try:
            decisao = self.roteador.decidir(texto)
        except Exception as e:  # noqa: BLE001 - o tradutor pode falhar (cota, rede); a conversa segue
            log.exception("chat: o roteador falhou")
            self._dizer(f"Não consegui entender agora ({type(e).__name__}). Tente de novo em instantes.", mid)
            return
        if isinstance(decisao, Conversar):
            if self.porta is None:
                self._ao_secretario(decisao.texto, mid)
                return
            rumo = self.porta.decidir(decisao.texto)
            pid = self.porta.guardar(rumo, "painel", {"mid": mid})
            if rumo.destino is None:  # na dúvida, você decide (e eu aprendo com a escolha)
                self._dizer(pt.texto_pergunta(rumo.texto), mid, opcoes=[
                    {"rotulo": rotulo, "texto": f"/rumo {pid} {c}"} for rotulo, c in pt.botoes_pergunta()])
                return
            if rumo.por in ("aprendido", "palpite"):  # foi sozinho: mostra para onde, com o botão de corrigir
                rotulo, c = pt.botao_corrigir(rumo.destino)
                self._dizer(pt.texto_rumo(rumo.destino, rumo.por, rumo.certeza), mid,
                            opcoes=[{"rotulo": rotulo, "texto": f"/rumo {pid} {c}"}])
            elif rumo.aprendeu:
                self._dizer(rumo.aprendeu, mid)
            self._seguir(rumo.destino, rumo.texto, mid)
            return
        self._aplicar(decisao, mid)

    # ---------------------------------------------------------------- porta única (Secretário ou Code)
    def _seguir(self, destino: str, texto: str, mid: str, sufixo: str = "") -> None:
        if destino == pt.CODE and self.code is not None:  # o Opus responde direto; trabalho com arquivo vira /maestro
            self.code.pedir(texto, "painel", lambda r: self._entregar(r, mid))
        elif destino == pt.CODE:  # sem o Code ligado: o Maestro planeja e executar pede o seu OK
            self._aplicar(NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": texto[:8000]}), mid, sufixo=sufixo)
        else:
            self._ao_secretario(texto, mid)

    def _clique_rumo(self, mid_clique: str, pid: str, destino: str) -> None:
        esc = self.porta.escolher(pid, destino) if self.porta is not None else None
        if esc is None:
            self._dizer("Esse botão venceu. Mande o pedido de novo.", mid_clique)
            return
        mid = str((esc.pendente.get("contexto") or {}).get("mid") or mid_clique)
        nome = pt.NOMES[esc.destino]
        self.conversa["mensagens"].append({"de": "voce", "id": mid_clique, "quando": self._agora(),
                                           "texto": f"{pt.ICONES[esc.destino]} {nome}"})
        for m in self.conversa["mensagens"]:  # os botões daquela pergunta somem depois do clique
            if any(f"/rumo {pid} " in str(o.get("texto", "")) for o in m.get("opcoes") or []):
                m.pop("opcoes", None)
        if esc.ja_era:
            self._dizer(f"Já foi para o {nome}.", mid)
            return
        self._dizer(pt.texto_escolha(esc), mid)
        # correção: a mesma mensagem vai para o outro lado; a chave muda para não cair no pedido que já existe
        self._seguir(esc.destino, str(esc.pendente.get("texto", "")), mid,
                     sufixo=f":{esc.destino}" if esc.correcao else "")

    def _ao_secretario(self, texto: str, mid: str) -> None:
        if self.servico is None:
            self._dizer("A conversa está desligada neste PC. Mande /ajuda para ver os comandos.", mid)
        else:
            self.servico.pedir(texto, "painel", lambda r: self._entregar(r, mid))

    def _entregar(self, r, mid: str) -> None:
        """Roda na linha da conversa: a resposta entra no chat e os comandos dela viram pedidos normais.
        Cada comando sugerido pela IA vira um pedido com a etiqueta "painel_ia" e uma chave própria."""
        with self._trava:
            self._dizer(r.resposta, mid)
            for i, comando in enumerate(r.comandos):
                self._aplicar(self.roteador.decidir(comando), mid, origem=ORIGEM_IA, sufixo=f":ia{i}")
            self._gravar()

    def espelhar(self, canal: str, texto: str, r) -> None:
        """O que você conversou pelo Telegram também aparece aqui (é a mesma conversa)."""
        if canal == "painel":
            return
        with self._trava:
            agora = self._agora()
            self.conversa["mensagens"] += [{"de": "voce", "texto": str(texto)[:LIMITE_TEXTO], "quando": agora, "via": canal},
                                           {"de": "maestro", "texto": str(r.resposta)[:4000], "quando": agora, "via": canal}]
            self._gravar()

    def _aplicar(self, decisao, mid: str, origem: Optional[str] = None, sufixo: str = "") -> None:
        origem = origem or self._origem
        if isinstance(decisao, Responder):
            self._dizer(decisao.texto, mid)
        elif isinstance(decisao, Consultar):
            self._dizer(consultar(self.estado, decisao), mid)
        elif isinstance(decisao, NovoPedido):
            try:
                req = self.estado.criar(decisao.task_type, decisao.payload, origem=origem, quando=self.relogio(),
                                        priority=decisao.priority, chave_idempotencia=f"painel:{mid}{sufixo}")
            except (EstadoErro, ValueError) as e:
                self._dizer(f"Não consegui registrar o pedido: {str(e)[:300]}", mid)
                return
            if not textos.simples(req):
                self._dizer(textos.texto_recebido(req), mid, req.request_id)
            self.conversa["pendentes"][req.request_id] = {"responde_a": mid, "avisou_ok": False}

    def _acompanhar(self) -> bool:
        mudou = False
        for rid, info in list(self.conversa["pendentes"].items()):
            try:
                req = self.estado.carregar(rid)
            except EstadoErro:
                self._dizer(f"Perdi o rastro do pedido {rid}.", info.get("responde_a", ""), rid)
                del self.conversa["pendentes"][rid]
                mudou = True
                continue
            if info.get("botoes") and req.status is not Status.AWAITING_APPROVAL:
                self._tirar_botoes(rid)  # decidido aqui ou no Telegram: os botões somem
                info["botoes"] = False
                mudou = True
            if req.status in TERMINAIS:
                final = textos.texto_final(req)
                self._dizer(final, info.get("responde_a", ""), rid)
                if self.ao_final is not None:
                    try:
                        self.ao_final(rid, final)
                    except Exception:  # noqa: BLE001 - anotar na conversa nunca atrapalha o chat
                        log.exception("chat: não consegui anotar o resultado de %s na conversa", rid)
                del self.conversa["pendentes"][rid]
                # plano do Maestro (Code): o trabalho de verdade é o pedido de execução; segue com ele até o fim
                filho = (req.result or {}).get("execucao") if req.status is Status.COMPLETED else None
                if isinstance(filho, str) and filho and filho not in self.conversa["pendentes"]:
                    self.conversa["pendentes"][filho] = {"responde_a": info.get("responde_a", ""), "avisou_ok": False}
                mudou = True
            elif req.status is Status.AWAITING_APPROVAL and info.get(
                    "avisou_rodada", rodada(req) if info.get("avisou_ok") else None) != rodada(req):  # antigo: só avisou_ok
                mid = info.get("responde_a", "")
                if self.aprovacoes is not None and self._canal(mid) == CELULAR:
                    self._tirar_botoes(rid)  # nova rodada: os botões antigos não valem mais
                    self._dizer(AVISO_OK_APP, mid, rid, opcoes=[
                        {"rotulo": rotulo, "texto": f"/decidir {dado}"} for rotulo, dado in callbacks_aprovacao(req)])
                    info["botoes"] = True
                else:
                    self._dizer(AVISO_OK, mid, rid)
                info["avisou_ok"] = True
                info["avisou_rodada"] = rodada(req)
                mudou = True
        return mudou


def trecho(mensagens: list[dict], trocas: int = TROCAS_NA_NUVEM, com_aprovar: bool = True) -> list[dict]:
    """As mensagens a partir da sua `trocas`-ésima mais recente. `com_aprovar=False` (app do PC, pela porta): os
    botões ✅/❌ saem, porque por ali não se aprova."""
    suas = [i for i, m in enumerate(mensagens) if m.get("de") == "voce"]
    inicio = suas[-trocas] if len(suas) >= trocas else 0
    saida = []
    for m in mensagens[inicio:]:
        m = dict(m)
        if not com_aprovar and m.get("opcoes"):
            m["opcoes"] = [o for o in m["opcoes"] if not str(o.get("texto", "")).startswith("/decidir ")]
            if not m["opcoes"]:
                del m["opcoes"]
        saida.append(m)
    return saida


class LinhaChat(threading.Thread):
    """Linha própria: o tradutor (Haiku) pode levar segundos, e o laço do motor não pode esperar por ele."""

    def __init__(self, chat: ChatPainel, parar: threading.Event, intervalo_s: float = 1.5):
        super().__init__(name="chat-painel", daemon=True)
        self.chat, self.parar, self.intervalo_s = chat, parar, intervalo_s
        self.ultimo_erro: Optional[str] = None

    def run(self) -> None:
        while not self.parar.is_set():
            try:
                self.chat.volta()
                self.ultimo_erro = None
            except Exception as e:  # noqa: BLE001 - o chat nunca derruba o motor
                if self.ultimo_erro != type(e).__name__:
                    log.exception("chat: erro numa volta")
                self.ultimo_erro = type(e).__name__
            self.parar.wait(self.intervalo_s)
