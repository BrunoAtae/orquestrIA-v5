"""Recepção: cada atualização do Telegram vira resposta, consulta ou pedido (com request_id).

Ordem fixa: 1) quem mandou é o dono? (ID numérico) 2) pareamento 3) botão 4) roteador.
A recepção NUNCA altera um pedido existente: só cria pedidos (Estado.criar) e grava decisões de
aprovação (arquivo exclusivo). Quem anda com o pedido é o laço principal.
Idempotência: a chave "telegram:<chat>:<mensagem>" garante um pedido só por mensagem, mesmo se o
Telegram entregar a mesma atualização de novo (queda antes de gravar o offset).
Origem: canal_telegram.py + pareamento do nucleo.py da v2.
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import re

from app.core import porta as pt
from app.core.contracts import Status, TaskType
from app.core.router import Consultar, Conversar, NovoPedido, Responder, Roteador
from app.core.state_manager import Estado, EstadoErro
from app.telegram import textos
from app.telegram.api import API, TelegramErro
from app.telegram.callbacks import Botoes
from app.telegram.vinculos import Dono, Vinculos
from app.voz.transcritor import VozErro

log = logging.getLogger("secretario.telegram")

NAO_AUTORIZADO = "Não autorizado."
SO_TEXTO = ("Eu entendo texto, comandos, áudio, foto e arquivo (PDF, planilha .xlsx/.csv, texto). "
            "Esse tipo de mensagem eu ainda não leio.")
SEM_ANEXO = "Recebi o anexo, mas a leitura de fotos e arquivos está desligada neste bot. Nada foi feito."
DIAS_ANEXO = 7  # a caixa de entrada de anexos guarda o arquivo por 7 dias e depois apaga
SEM_VOZ = "Recebi um áudio, mas a voz está desligada neste PC. Mande por texto, por favor."
LIMITE_AUDIO_S = 300  # 5 min: áudio maior que isso trava o bot por muito tempo
ORIGEM_IA = "telegram_ia"  # comando que a IA da conversa sugeriu (ajuste da PLANTA, seção 8): roda igual, com etiqueta
_RE_RUMO = re.compile(r"^t:([0-9a-f]{8}):([sc])$")  # botão da porta única: "t:<id>:<s|c>"
_RE_BOTAO_PONTE = re.compile(r"^s:([pn]):(\d{14}-[0-9a-f]{6})$")  # ponte: preparar / deixar (30/11/2026)
_RE_BOTAO_LISTA = re.compile(r"^l:([fcvpe]):([^\s]{1,40})$")  # botões das telas da lista (P-55 etapa 5)


def _nome_de(d: Optional[dict]) -> str:
    d = d or {}
    nome = " ".join(x for x in (d.get("first_name"), d.get("last_name")) if x) or d.get("title") or ""
    return str(nome or (f"@{d['username']}" if d.get("username") else ""))


def origem_encaminhada(msg: dict) -> Optional[str]:
    """Mensagem encaminhada (etapa 3, 27/11/2026)? Devolve de quem ("" se o Telegram não diz); None = não é.
    Cobre o formato novo (forward_origin: user, hidden_user, chat, channel), o antigo (forward_from,
    forward_from_chat, forward_sender_name, forward_date) e o repasse automático de canal para grupo."""
    o = msg.get("forward_origin")
    if isinstance(o, dict):
        tipo = o.get("type")
        if tipo == "user":
            return _nome_de(o.get("sender_user"))
        if tipo == "hidden_user":
            return str(o.get("sender_user_name") or "")
        if tipo == "chat":
            return _nome_de(o.get("sender_chat"))
        if tipo == "channel":
            return _nome_de(o.get("chat"))
        return ""
    if msg.get("forward_from"):
        return _nome_de(msg["forward_from"])
    if msg.get("forward_from_chat"):
        return _nome_de(msg["forward_from_chat"])
    if msg.get("forward_sender_name"):
        return str(msg["forward_sender_name"])
    if msg.get("forward_date") or msg.get("is_automatic_forward"):
        return ""
    return None


def falar_em_audio(api, falador, chat_id: str, texto: str) -> bool:
    """Manda o texto também como áudio. Falhou? Fica só o texto (o áudio nunca atrapalha a resposta)."""
    if falador is None:
        return False
    ogg = None
    try:
        ogg = falador.falar(texto)
        api.send_voice(chat_id, ogg)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("não consegui responder em áudio: %s", e)
        return False
    finally:
        if ogg is not None:
            Path(ogg).unlink(missing_ok=True)


class Recepcao:
    def __init__(self, api: API, estado: Estado, roteador: Roteador, dono: Dono, vinculos: Vinculos,
                 botoes: Botoes, relogio: Callable[[], datetime], transcritor=None,
                 pasta_voz: Optional[Path] = None, falador=None, pasta_anexos: Optional[Path] = None):
        self.api = api
        self.estado = estado
        self.roteador = roteador
        self.dono = dono
        self.vinculos = vinculos
        self.botoes = botoes
        self.relogio = relogio
        self.transcritor = transcritor
        self.pasta_voz = Path(pasta_voz) if pasta_voz else None
        self.pasta_anexos = Path(pasta_anexos) if pasta_anexos else None  # caixa de entrada (fora do Drive)
        self.falador = falador  # parte 4: responde também em áudio quando você mandou áudio
        self.conversa = None  # Maestro único: ServicoConversa (ligado no motor quando a conversa está ligada)
        self.code = None      # Code: ServicoConversa com o Opus (None = o Code cai no /maestro, como antes)
        self.porta = None     # Porta única: Secretário ou Code (None = todo texto livre vai para a conversa)
        self.ponte = None     # Ponte (30/11/2026): só no bot do administrador; botões 🛠️ Preparar / ❌ Deixar

    def ligar_conversa(self, conversa, porta=None, code=None) -> None:
        """Ligado pelo motor depois que as filas da conversa começam (o painel recebe as mesmas no construtor)."""
        self.conversa, self.porta, self.code = conversa, porta, code

    def _falar(self, chat_id: str, texto: str) -> None:
        falar_em_audio(self.api, self.falador, chat_id, texto)

    def _ouvir(self, msg: dict, chat_id: str) -> Optional[str]:
        """Áudio -> texto. Responde 'Entendi: ...' para o usuário conferir. None = nada a fazer."""
        audio = msg.get("voice") or msg.get("audio") or {}
        if self.transcritor is None or self.pasta_voz is None:
            self._responder(chat_id, SEM_VOZ)
            return None
        if int(audio.get("duration") or 0) > LIMITE_AUDIO_S:
            self._responder(chat_id, "Áudio longo demais (máximo 5 minutos). Pode dividir em partes?")
            return None
        arq = self.pasta_voz / f"{chat_id}_{msg.get('message_id', 'x')}.ogg"
        self.api.digitando(chat_id)
        try:
            self.api.baixar_arquivo(str(audio.get("file_id", "")), arq)
            texto = self.transcritor.transcrever(arq)
        except TelegramErro as e:
            log.warning("não consegui baixar o áudio: %s", e)
            self._responder(chat_id, "Não consegui baixar o áudio. Tente de novo ou mande por texto.")
            return None
        except VozErro as e:
            self._responder(chat_id, f"{e} Tente de novo ou mande por texto.")
            return None
        finally:
            arq.unlink(missing_ok=True)  # o áudio não fica guardado
        if not texto:
            self._responder(chat_id, "Não ouvi fala nesse áudio. Pode repetir?")
            return None
        self._responder(chat_id, f"🎤 Entendi: «{texto[:1000]}»")
        return texto

    def _responder(self, chat_id: str, texto: str) -> Optional[int]:
        try:
            return self.api.send_message(chat_id, texto)
        except TelegramErro as e:
            log.warning("não consegui responder: %s", e)
            return None

    def tratar(self, update: dict) -> None:
        if "callback_query" in update:
            q = update["callback_query"]
            user_id = str((q.get("from") or {}).get("id", ""))
            if not self.dono.autorizado(user_id):
                log.warning("clique de quem não é o dono (id %s) ignorado", user_id)
                self.api.answer_callback(str(q.get("id", "")), NAO_AUTORIZADO)
                return
            if str(q.get("data", "")).startswith("t:"):  # porta única: Secretário ou Code
                self._clique_rumo(q)
                return
            if str(q.get("data", "")).startswith("l:"):  # telas da lista: ☑️ feito, 🧺 comprado, 🔄 📁 🛒 #
                self._clique_lista(q)
                return
            if str(q.get("data", "")).startswith("s:"):  # ponte: pedido de mudança vindo de outra instalação
                self._clique_ponte(q)
                return
            self.botoes.tratar(q, user_id)
            return
        msg = update.get("message")
        if not msg:
            return
        user_id = str((msg.get("from") or {}).get("id", ""))
        chat_id = str((msg.get("chat") or {}).get("id", user_id))
        texto = msg.get("text")

        if not self.dono.autorizado(user_id):
            self._estranho(user_id, chat_id, texto)
            return
        de = origem_encaminhada(msg)
        if msg.get("photo") or msg.get("document"):  # foto ou arquivo (também encaminhado): leitura em quarentena
            self._anexo(msg, chat_id, de)
            return
        if de is not None:  # encaminhada: é de outra pessoa. Nunca passa pelo roteador; só é lida e resumida.
            self._encaminhada(msg, chat_id, de)
            return
        veio_audio = texto is None and bool(msg.get("voice") or msg.get("audio"))
        if veio_audio:
            texto = self._ouvir(msg, chat_id)
            if texto is None:
                return
        if texto is None:
            self._responder(chat_id, SO_TEXTO)
            return
        if not texto.startswith("/"):
            self.api.digitando(chat_id)  # frase livre pode ir para o Haiku: mostra que está pensando
        decisao = self.roteador.decidir(texto)
        if isinstance(decisao, Responder) and decisao.texto == self.roteador.texto_ajuda():  # (re)coloca o menu
            try:
                self.api.mostrar_menu(chat_id, decisao.texto, self.roteador.menu())
            except TelegramErro as e:
                log.warning("não consegui mostrar o menu: %s", e)
        elif isinstance(decisao, Responder):
            if decisao.botoes:
                self._responder_com_botoes(chat_id, decisao.texto, list(decisao.botoes))
            else:
                self._responder(chat_id, decisao.texto)
            if veio_audio:
                self._falar(chat_id, decisao.texto)
        elif isinstance(decisao, Consultar):
            resposta = self._consultar(decisao)
            self._responder(chat_id, resposta)
            if veio_audio:
                self._falar(chat_id, resposta)
        elif isinstance(decisao, NovoPedido):
            self._novo_pedido(decisao, chat_id, msg.get("message_id"), audio=veio_audio)
        elif isinstance(decisao, Conversar):
            self._conversar(decisao.texto, chat_id, veio_audio, msg.get("message_id"))

    # ---------------------------------------------------------------- porta única (Secretário ou Code)
    def _conversar(self, texto: str, chat_id: str, audio: bool, message_id: Optional[int] = None) -> None:
        if self.porta is None:
            self._ao_secretario(texto, chat_id, audio, message_id)
            return
        rumo = self.porta.decidir(texto)
        pid = self.porta.guardar(rumo, "telegram", {"chat_id": chat_id, "audio": audio, "message_id": message_id})
        if rumo.destino is None:  # na dúvida, você decide (e eu aprendo com a escolha)
            self._responder_com_botoes(chat_id, pt.texto_pergunta(rumo.texto), [
                (rotulo, f"t:{pid}:{c}") for rotulo, c in pt.botoes_pergunta()])
            return
        if rumo.por in ("aprendido", "palpite"):  # foi sozinho: mostra para onde, com o botão de corrigir
            rotulo, c = pt.botao_corrigir(rumo.destino)
            self._responder_com_botoes(chat_id, pt.texto_rumo(rumo.destino, rumo.por, rumo.certeza),
                                       [(rotulo, f"t:{pid}:{c}")])
        elif rumo.aprendeu:
            self._responder(chat_id, rumo.aprendeu)
        self._seguir(rumo.destino, rumo.texto, chat_id, audio, message_id)

    def _seguir(self, destino: str, texto: str, chat_id: str, audio: bool, message_id: Optional[int],
                chave: Optional[str] = None) -> None:
        if destino == pt.CODE and self.code is not None:  # o Opus responde direto; trabalho com arquivo vira /maestro
            self.api.digitando(chat_id)
            self.code.pedir(texto, "Telegram", lambda r: self._entregar(r, chat_id, audio, message_id),
                            enquanto=lambda: self.api.digitando(chat_id))  # etapa 4: aceso até a resposta
        elif destino == pt.CODE:  # sem o Code ligado: o Maestro planeja e executar pede o seu OK
            self._novo_pedido(NovoPedido(TaskType.MAESTRO_PLANEJAR, {"pedido": texto[:8000]}), chat_id, message_id,
                              audio=audio, chave=chave)
        else:
            self._ao_secretario(texto, chat_id, audio, message_id)

    def _clique_rumo(self, q: dict) -> None:
        cb_id = str(q.get("id", ""))
        m = _RE_RUMO.match(str(q.get("data", "")))
        esc = self.porta.escolher(m.group(1), pt.DE_CURTO[m.group(2)]) if (m and self.porta is not None) else None
        if esc is None:
            self.api.answer_callback(cb_id, "Esse botão venceu. Mande o pedido de novo.")
            return
        nome = pt.NOMES[esc.destino]
        if esc.ja_era:
            self.api.answer_callback(cb_id, f"Já foi para o {nome}.")
            return
        self.api.answer_callback(cb_id, f"Vai para o {nome}.")
        ctx = esc.pendente.get("contexto") or {}
        chat_id = str(ctx.get("chat_id") or ((q.get("message") or {}).get("chat") or {}).get("id", ""))
        texto = pt.texto_escolha(esc)
        msg = q.get("message") or {}
        if msg.get("message_id") is not None:
            try:
                self.api.edit_message(chat_id, int(msg["message_id"]), texto, botoes=None)  # tira os botões
            except TelegramErro as e:
                log.warning("não consegui atualizar a mensagem do botão: %s", e)
                self._responder(chat_id, texto)
        else:
            self._responder(chat_id, texto)
        mid = ctx.get("message_id")
        # correção: a mesma mensagem vai para o outro lado; a chave muda para não cair no pedido que já existe
        chave = f"telegram:{chat_id}:{mid}:{esc.destino}" if (esc.correcao and mid is not None) else None
        self._seguir(esc.destino, str(esc.pendente.get("texto", "")), chat_id, bool(ctx.get("audio")),
                     None if esc.correcao else mid, chave=chave)

    def _responder_com_botoes(self, chat_id: str, texto: str, botoes: list) -> Optional[int]:
        try:
            return self.api.send_message(chat_id, texto, botoes=botoes)
        except TelegramErro as e:
            log.warning("não consegui responder: %s", e)
            return None

    # ---------------------------------------------------------------- Maestro único (conversa com memória)
    def _ao_secretario(self, texto: str, chat_id: str, audio: bool, message_id: Optional[int] = None) -> None:
        if self.conversa is None:
            self._responder(chat_id, "A conversa está desligada neste PC. Mande /ajuda para ver os comandos.")
            return
        self.conversa.pedir(texto, "Telegram", lambda r: self._entregar(r, chat_id, audio, message_id))

    def _entregar(self, r, chat_id: str, audio: bool, message_id: Optional[int] = None) -> None:
        """Roda na linha da conversa: manda a resposta e transforma os comandos dela em pedidos normais.
        O pedido sai com a origem "telegram_ia" (sugerido pela IA): roda como se fosse seu, e aparece com etiqueta."""
        self._responder(chat_id, r.resposta)
        if audio:
            self._falar(chat_id, r.resposta)
        for i, comando in enumerate(r.comandos):
            d = self.roteador.decidir(comando)
            if isinstance(d, NovoPedido):
                # o superior responde depois à MESMA mensagem: chave própria, senão o pedido dele some como repetido
                de = f"{r.origem}:" if getattr(r, "origem", "") else ""
                chave = f"conversa:{chat_id}:{message_id}:{de}{i}" if message_id is not None else None
                self._novo_pedido(d, chat_id, None, origem=ORIGEM_IA, chave=chave)
            elif isinstance(d, Consultar):
                self._responder(chat_id, self._consultar(d))
            elif isinstance(d, Responder):
                if d.botoes:
                    self._responder_com_botoes(chat_id, d.texto, list(d.botoes))
                else:
                    self._responder(chat_id, d.texto)

    # ---------------------------------------------------------------- botões das telas da lista (P-55 etapa 5)
    def _clique_lista(self, q: dict) -> None:
        """'l:f:7' = fiz o item 7; 'l:c:7' = comprei o 7; 'l:v:h|c|p' = HOJE, compras, projetos; 'l:p:7' = projeto
        do item 7; 'l:e:casa' = só #casa. Marcar vira um pedido normal (P1, com prova), como se ela digitasse
        '/fiz id:7'; o botão tocado some da mensagem. Ver é só leitura: troca a tela na mesma mensagem."""
        cb_id = str(q.get("id", ""))
        data = str(q.get("data", ""))
        msg = q.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or (q.get("from") or {}).get("id", ""))
        mid = msg.get("message_id")
        m = _RE_BOTAO_LISTA.match(data)
        comando = None
        if m:
            tipo, valor = m.groups()
            if tipo == "f" and valor.isdigit():
                comando = f"/fiz id:{valor}"
            elif tipo == "c" and valor.isdigit():
                comando = f"/comprei id:{valor}"
            elif tipo == "v":
                comando = {"h": "/hoje", "t": "/tarefas", "c": "/compras", "p": "/projetos"}.get(valor)
            elif tipo == "p" and valor.isdigit():
                comando = f"/projeto id:{valor}"
            elif tipo == "e":
                comando = f"/ver {valor}"
        d = self.roteador.decidir(comando) if comando else None
        if isinstance(d, NovoPedido):
            self.api.answer_callback(cb_id, "🧺 No carrinho!" if m.group(1) == "c" else "☑️ Feito!")
            self._novo_pedido(d, chat_id, None, chave=f"botao:{chat_id}:{mid}:{data}")
            if mid is not None:  # o botão tocado some; o resto da tela continua
                restantes = [(b.get("text", ""), b.get("callback_data", ""))
                             for linha in (msg.get("reply_markup") or {}).get("inline_keyboard", [])
                             for b in linha if b.get("callback_data") != data]
                try:
                    self.api.edit_message(chat_id, int(mid), str(msg.get("text", "")), botoes=restantes)
                except TelegramErro as e:
                    log.warning("não consegui tirar o botão tocado: %s", e)
        elif isinstance(d, Responder):
            self.api.answer_callback(cb_id)
            if mid is not None:
                try:
                    self.api.edit_message(chat_id, int(mid), d.texto, botoes=list(d.botoes))
                    return
                except TelegramErro as e:
                    if "not modified" in str(e).lower():  # 🔄 sem nada novo: a tela já está certa
                        return
                    log.warning("não consegui trocar a tela; mando nova: %s", e)
            self._responder_com_botoes(chat_id, d.texto, list(d.botoes))
        else:
            self.api.answer_callback(cb_id, "Esse botão venceu. Mande /hoje de novo.")

    def _clique_ponte(self, q: dict) -> None:
        """'s:p:<id>' = preparar a mudança (vira um /programar normal, com o texto que você acabou de ler; aplicar
        continua pedindo o seu ✅); 's:n:<id>' = deixar como está. A decisão volta pela ponte para quem pediu."""
        cb_id = str(q.get("id", ""))
        msg = q.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id") or (q.get("from") or {}).get("id", ""))
        m = _RE_BOTAO_PONTE.match(str(q.get("data", "")))
        if self.ponte is None or not m:
            self.api.answer_callback(cb_id, "Esse botão não vale aqui.")
            return
        acao, pid = m.groups()
        pedido = self.ponte.pedido(pid)
        if pedido is None or pedido.get("decisao"):
            self.api.answer_callback(cb_id, "Esse pedido já foi decidido.")
            return
        decisao = None
        if acao == "p":
            from app.agents.superior import pedido_programar
            decisao = self.roteador.decidir(f"/programar {pedido_programar(pedido)}")
            if not isinstance(decisao, NovoPedido):
                self.api.answer_callback(cb_id, "O /programar está desligado neste PC.")
                return
        if self.ponte.responder(pid, "preparar" if acao == "p" else "recusar") is None:
            self.api.answer_callback(cb_id, "Esse pedido já foi decidido.")
            return
        self.api.answer_callback(cb_id, "Vou preparar." if acao == "p" else "Fica como está.")
        if decisao is not None:
            self._novo_pedido(decisao, chat_id, None, chave=f"ponte:{pid}")
        if msg.get("message_id") is not None:
            fim = ("\n\n🛠️ Você mandou preparar. O ✅ para aplicar vem depois dos testes." if acao == "p"
                   else "\n\n❌ Você decidiu deixar como está.")
            try:
                self.api.edit_message(chat_id, int(msg["message_id"]), str(msg.get("text", "")) + fim, botoes=None)
            except TelegramErro as e:
                log.warning("não consegui atualizar o pedido da ponte: %s", e)

    def _encaminhada(self, msg: dict, chat_id: str, de: str) -> None:
        """O seu comentário, se houver, chega numa mensagem SEPARADA (é assim que o Telegram encaminha) e
        segue como pedido seu. Esta aqui é só o conteúdo de terceiros: vira leitura em quarentena (P0)."""
        texto = msg.get("text") or msg.get("caption")
        if texto is None and (msg.get("voice") or msg.get("audio")):
            texto = self._ouvir(msg, chat_id)
            if texto is None:
                return
        if not texto or not str(texto).strip():
            self._responder(chat_id, SO_TEXTO)
            return
        ligados = self.roteador.tipos_ligados
        if ligados is not None and TaskType.ENCAMINHADA_LER not in ligados:  # leitor desligado: nunca vira pedido
            self._responder(chat_id, "Recebi a mensagem encaminhada, mas o leitor está desligado neste PC. "
                                     "Nada foi feito.")
            return
        self._novo_pedido(NovoPedido(TaskType.ENCAMINHADA_LER, {"texto": str(texto)[:8000], "origem": de[:200]}),
                          chat_id, msg.get("message_id"))

    def _anexo(self, msg: dict, chat_id: str, de: Optional[str]) -> None:
        """Foto ou arquivo -> caixa de entrada fixa, com nome gerado aqui (o nome que veio é só informação) ->
        pedido `anexo_ler` (P0) com o NOME. A sua legenda vira a pergunta; legenda de encaminhada é dado de terceiro."""
        from app.workers.tarefas_anexos import LEGIVEIS, LIMITE_MB
        ligados = self.roteador.tipos_ligados
        if self.pasta_anexos is None or (ligados is not None and TaskType.ANEXO_LER not in ligados):
            self._responder(chat_id, SEM_ANEXO)
            return
        if msg.get("photo"):
            info, tipo, ext, original = (msg["photo"] or [{}])[-1], "foto", ".jpg", ""  # o último é o maior
        else:
            info, tipo = msg.get("document") or {}, "documento"
            original = str(info.get("file_name") or "")[:200]
            ext = Path(original).suffix.lower()
            if not ext and str(info.get("mime_type") or "") in ("image/jpeg", "image/png", "image/webp"):
                ext = ".jpg" if info["mime_type"] == "image/jpeg" else "." + info["mime_type"].split("/")[1]
            if ext not in LEGIVEIS:
                self._responder(chat_id, f"Esse tipo de arquivo ({ext or 'sem extensão'}) eu ainda não leio. Mande "
                                         "foto, PDF, planilha (.xlsx ou .csv) ou texto (.txt).")
                return
        if int(info.get("file_size") or 0) > LIMITE_MB * 1024 * 1024:
            self._responder(chat_id, f"Arquivo grande demais: o Telegram só me entrega até {LIMITE_MB} MB.")
            return
        mid = msg.get("message_id", "x")
        nome = f"{str(chat_id).lstrip('-')}_{mid}{ext}"
        self._limpar_anexos_velhos()
        try:
            self.api.baixar_arquivo(str(info.get("file_id", "")), self.pasta_anexos / nome,
                                    limite_bytes=LIMITE_MB * 1024 * 1024)
        except TelegramErro as e:
            log.warning("não consegui baixar o anexo: %s", e)
            self._responder(chat_id, "Não consegui baixar o arquivo. Tente de novo daqui a pouco.")
            return
        legenda = str(msg.get("caption") or "").strip()
        payload = {"arquivo": nome, "tipo": tipo, "nome_original": original}
        if de is None:
            payload["pergunta"] = legenda[:1000]
        else:
            payload.update({"legenda_terceiro": legenda[:2000], "origem": (de or "encaminhada")[:200]})
        self._responder(chat_id, "📎 Recebi. Estou lendo em quarentena, a resposta chega em seguida.")
        self.api.digitando(chat_id)
        self._novo_pedido(NovoPedido(TaskType.ANEXO_LER, payload), chat_id, msg.get("message_id"))

    def _limpar_anexos_velhos(self) -> None:
        """A caixa de entrada não vira arquivo morto: o que passou de 7 dias sai."""
        import time
        limite = time.time() - DIAS_ANEXO * 86400
        try:
            for p in self.pasta_anexos.glob("*"):
                if p.is_file() and p.stat().st_mtime < limite:
                    p.unlink(missing_ok=True)
        except OSError as e:
            log.warning("não consegui limpar anexos velhos: %s", e)

    def _estranho(self, user_id: str, chat_id: str, texto: Optional[str]) -> None:
        partes = (texto or "").split()
        if self.dono.id() is None and len(partes) == 2 and partes[0].lower().startswith("/start"):
            if self.dono.tentar_parear(user_id, partes[1]):
                log.info("pareado com o usuário %s", user_id)
                self._responder(chat_id, "Pareado ✅. A partir de agora só você é atendido. Mande /ajuda.")
                return
        log.warning("mensagem de quem não é o dono (id %s) recusada", user_id)
        self._responder(chat_id, NAO_AUTORIZADO)

    def _consultar(self, c: Consultar) -> str:
        if c.qual == "status":
            return textos.texto_contagem(self.estado.contagem())
        if c.qual == "pedido" and c.request_id:
            try:
                return textos.texto_pedido(self.estado.carregar(c.request_id))
            except EstadoErro:
                return textos.texto_pedido(None)
        recentes = sorted(self.estado.listar(), key=lambda r: r.created_at, reverse=True)[:10]
        if not recentes:
            return "Nenhum pedido ativo."
        return "Pedidos mais recentes:\n" + "\n".join(textos.linha_estado(r) for r in recentes)

    def _novo_pedido(self, d: NovoPedido, chat_id: str, message_id: Optional[int], audio: bool = False,
                     origem: str = "telegram", chave: Optional[str] = None) -> None:
        if chave is None and message_id is not None:
            chave = f"telegram:{chat_id}:{message_id}"
        try:
            req = self.estado.criar(d.task_type, d.payload, origem=origem, quando=self.relogio(),
                                    priority=d.priority, chave_idempotencia=chave)
        except (EstadoErro, ValueError) as e:
            log.error("não consegui criar o pedido: %s", e)
            self._responder(chat_id, f"Não consegui registrar o pedido: {str(e)[:300]}")
            return
        if self.vinculos.tem_origem(req.request_id):
            return  # mesma mensagem entregue de novo: o pedido e a resposta já existem
        # pedido rápido (lista): sem "Recebido REQ...", só a resposta final em seguida
        msg_estado = None if textos.simples(req) else self._responder(chat_id, textos.texto_recebido(req))
        self.vinculos.registrar_origem(req.request_id, chat_id, message_id, msg_estado, self.relogio(), audio=audio)
        if req.status is not Status.RECEIVED:
            log.info("%s já existia (status %s)", req.request_id, req.status)
