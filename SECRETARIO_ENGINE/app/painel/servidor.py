"""Painel do Maestro (etapa 4, 27/11/2026): página local, SÓ LEITURA, aberta no Edge em modo aplicativo.

Arquitetura combinada (Maestro + GPT, aprovada pelo usuário): o painel observa e informa; quem age é o motor.
- Não aprova, não cria pedido, não escreve no estado (07_SISTEMA_DADOS). Só aceita GET/HEAD.
- Não toca na trava do motor (o diagnóstico toca; aqui, a cada poucos segundos, poderia atrapalhar uma religada):
  "motor vivo" = sinal de vida recente no system_status.json.
- Roda num processo à parte (`main.py painel`): se o painel cair, o motor nem percebe.

Proteções (o painel mostra texto de terceiros, como e-mails e mensagens encaminhadas):
- escuta só em 127.0.0.1 (nunca 0.0.0.0);
- Host tem que ser 127.0.0.1:<porta> ou localhost:<porta> (barra DNS rebinding);
- Origin, se vier, tem que ser a própria página; pedido marcado como de outro site (Sec-Fetch-Site) é recusado;
- /api/ exige a senha de sessão no cabeçalho Authorization (sites de fora não conseguem mandar esse cabeçalho
  sem pré-autorização CORS, que nunca é dada). A senha é nova a cada vez que o painel liga e fica em
  <pasta_privada>/painel/senha;
- a página usa só textContent (nunca innerHTML) e CSP sem script de fora.
Limite honesto: um programa ruim rodando na SUA conta do Windows consegue ler a senha. Isso protege a interface
contra sites e outros usuários, não contra a própria conta comprometida.
"""
from __future__ import annotations

import hmac
import json
import logging
import secrets
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Optional

from app.config import Config
from app.core.contracts import Status
from app.core.permissions import Aprovacoes, rodada
from app.core.state_manager import Estado
from app.telegram import textos
from app.utils.arquivos import ler_json
from app.utils.time import agora

log = logging.getLogger("secretario.painel")

PASTA_PAGINA = Path(__file__).parent / "pagina"
ARQUIVOS = {"/": ("index.html", "text/html; charset=utf-8"),
            "/painel.js": ("painel.js", "text/javascript; charset=utf-8"),
            "/painel.css": ("painel.css", "text/css; charset=utf-8")}
CABECALHOS_SEGUROS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}
LIMITE_RECENTES = 25


# ---------------------------------------------------------------- dados (só leitura)
def _quando(dt: Optional[datetime]) -> str:
    return dt.isoformat(timespec="seconds") if dt else ""


def _cartao(req, aprov: Optional[Aprovacoes] = None) -> dict[str, Any]:
    msg = ""
    if isinstance(req.result, dict):
        msg = str(req.result.get("message") or "")[:600]
    c = {"id": req.request_id, "tipo": textos.nome_tipo(req), "situacao": textos.NOME_STATUS[req.status],
         "status": req.status.value, "resumo": textos.resumo_payload(req, 300), "mensagem": msg,
         "origem": req.from_, "criado": _quando(req.created_at), "atualizado": _quando(req.updated_at)}
    if aprov is not None and req.status is Status.AWAITING_APPROVAL:
        try:
            pedido = aprov.pedido_atual(req.request_id, rodada(req)) or {}
        except (OSError, ValueError):
            pedido = {}
        c["motivo"] = str(pedido.get("motivo") or "")[:400]
        c["expira"] = str(pedido.get("expira_em") or "")
    return c


def _porteiro(cfg: Config, n: int = 10) -> list[dict]:
    """Últimas coisas que o porteiro do modo PC barrou (registro em trabalho/pc/<pedido>.porteiro.jsonl)."""
    pasta = cfg.pasta_trabalho / "pc"
    linhas: list[dict] = []
    try:
        arquivos = sorted(pasta.glob("*.porteiro.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]
    except OSError:
        return []
    for arq in arquivos:
        try:
            for linha in arq.read_text(encoding="utf-8").splitlines():
                d = json.loads(linha)
                if d.get("decisao") == "barrado":
                    linhas.append({"quando": str(d.get("quando", "")), "pedido": arq.name.split(".")[0],
                                   "motivo": str(d.get("motivo") or "")[:200], "alvo": str(d.get("alvo") or "")[:150]})
        except (OSError, ValueError):
            continue
    return sorted(linhas, key=lambda x: x["quando"], reverse=True)[:n]


# ---------------------------------------------------------------- as 6 áreas (PLANTA, etapa 5, 29/11/2026)
# Conversa, Agora, Aprendido, Feito, Esperando você e Saúde. Cada área se protege sozinha: arquivo faltando ou
# torto vira área vazia, nunca derruba o painel.
def _conversa(cfg: Config, n: int = 12) -> list[dict]:
    """Últimas mensagens do chat (painel + espelho do Telegram), de <pasta_privada>/painel/conversa.json."""
    try:
        msgs = ler_json(cfg.pasta_privada / "painel" / "conversa.json").get("mensagens") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [{"de": str(m.get("de") or ""), "texto": str(m.get("texto") or "")[:600],
             "quando": str(m.get("quando") or ""), "via": str(m.get("via") or "painel")}
            for m in msgs[-n:] if isinstance(m, dict)]


def _passos(cfg: Config, n: int = 8) -> list[dict]:
    from app.core.andamento import Andamento
    try:
        return Andamento(cfg.pasta_estado, lambda: agora(cfg.fuso)).recentes(n)
    except (OSError, ValueError):
        return []


def _aprendido(cfg: Config, n: int = 10) -> dict[str, list]:
    from app.core.porta import NOMES, Porta
    from app.memory.aprendido import Aprendido
    try:
        triagem = Porta(cfg.pasta_estado, cfg.pasta_privada, lambda: agora(cfg.fuso)).aprendidos()
    except (OSError, ValueError):
        triagem = {}
    try:
        fatos = Aprendido(cfg.vault).buscar("", n)
    except (OSError, ValueError):
        fatos = []
    return {"triagem": [{"comeco": k, "vai_para": NOMES.get(v, v)} for k, v in sorted(triagem.items())][:n],
            "fatos": [{"data": f["data"], "fato": f["fato"][:300], "pedido": f["request_id"]} for f in reversed(fatos)]}


def _feito(recentes: list) -> list[dict]:
    """Os concluídos e os que falharam, cada um com a prova (como o motor conferiu)."""
    saida = []
    for r in recentes:
        c = _cartao(r)
        ev = r.evidence
        c["prova"] = ev.verification_method if ev else ""
        c["conferido"] = bool(ev and ev.verified)
        if r.error is not None:
            c["erro"] = str(r.error.message)[:300]
        saida.append(c)
    return saida


def _saude(cfg: Config, motor: dict, anomalias: list, porteiro: list) -> dict[str, Any]:
    try:
        from app.modulos import CATALOGO
        from app.motor import modulos_ligados
        ligados = [m.nome for m in modulos_ligados(cfg, CATALOGO)]
    except Exception:  # noqa: BLE001 - config torta aparece aqui como "nenhum módulo", o diagnóstico explica
        ligados = []
    itens = [{"nome": "Motor", "ok": bool(motor["vivo"]),
              "texto": "ligado" if motor["vivo"] else "sem sinal de vida recente"},
             {"nome": "Backup", "ok": bool(motor.get("ultimo_backup")),
              "texto": str(motor.get("ultimo_backup") or "nenhum ainda")},
             {"nome": "Drive", "ok": not anomalias,
              "texto": "sem anomalias" if not anomalias else f"{len(anomalias)} anomalia(s)"}]
    from app.integrations.tomadas import saude_das_tomadas
    itens += saude_das_tomadas(cfg, set(ligados))  # Telegram, Google Agenda, Gmail... (etapa 6)
    return {"ok": all(i["ok"] for i in itens), "itens": itens, "modulos": ligados,
            "acesso_ao_pc": cfg.acesso_ao_pc, "porteiro_barrou": len(porteiro)}


def estado_do_motor(cfg: Config, agora_: Optional[datetime] = None) -> dict[str, Any]:
    """Motor vivo = sinal de vida recente no system_status.json (sem tocar na trava). Usado pelo painel e pela porta."""
    agora_ = agora_ or agora(cfg.fuso)
    try:
        status = ler_json(cfg.pasta_estado / "system_status.json").get("motor") or {}
    except (OSError, ValueError):
        status = {}
    idade = None
    parado = False
    if status.get("batida"):
        try:
            batida = datetime.fromisoformat(status["batida"])
            idade = (agora_ - batida).total_seconds()
            # desligou com calma depois da última batida (`main.py parar`): parado já, sem esperar a batida vencer
            parado = bool(status.get("desligado_em")) and datetime.fromisoformat(status["desligado_em"]) >= batida
        except ValueError:
            idade = None
    return {"vivo": idade is not None and not parado and idade < max(180, 3 * cfg.batida_s),
            "batida_ha_s": None if idade is None else round(idade),
            "ultimo_backup": status.get("ultimo_backup")}


def coletar(cfg: Config) -> dict[str, Any]:
    estado = Estado(cfg.pasta_estado)
    aprov = Aprovacoes(estado.pasta_aprovacoes, cfg.aprovacao_validade_horas)
    agora_ = agora(cfg.fuso)
    todos = estado.listar()
    esperando = [r for r in todos if r.status is Status.AWAITING_APPROVAL]
    andamento = [r for r in todos if r.status in (Status.RECEIVED, Status.QUEUED, Status.RUNNING,
                                                  Status.INTERRUPTED)]
    recentes = sorted([r for r in todos if r.status in (Status.COMPLETED, Status.FAILED)],
                      key=lambda r: r.updated_at, reverse=True)[:LIMITE_RECENTES]
    motor = estado_do_motor(cfg, agora_)
    anomalias = estado.anomalias()
    porteiro = _porteiro(cfg)
    cartoes_andamento = [_cartao(r) for r in sorted(andamento, key=lambda r: r.created_at)]
    return {
        "gerado_em": _quando(agora_),
        "motor": motor,
        "contagem": estado.contagem(),
        "esperando": [_cartao(r, aprov) for r in sorted(esperando, key=lambda r: r.created_at)],
        "andamento": cartoes_andamento,
        "recentes": [_cartao(r) for r in recentes],
        "anomalias": anomalias,
        "porteiro": porteiro,
        # as 6 áreas da planta (as chaves acima ficam para quem já lê o formato antigo)
        "conversa": _conversa(cfg),
        "agora": {"pedidos": cartoes_andamento, "passos": _passos(cfg)},
        "aprendido": _aprendido(cfg),
        "feito": _feito(recentes),
        "saude": _saude(cfg, motor, anomalias, porteiro),
    }


# ---------------------------------------------------------------- senha de sessão
def arquivo_senha(cfg: Config) -> Path:
    return cfg.pasta_privada / "painel" / "senha"


def nova_senha(cfg: Config, arq: Optional[Path] = None) -> str:
    """Senha nova a cada vez que o servidor liga. `arq`: outro arquivo (a porta do motor tem a dela)."""
    senha = secrets.token_urlsafe(32)
    arq = arq or arquivo_senha(cfg)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(senha, encoding="ascii")
    tmp.replace(arq)
    return senha


# ---------------------------------------------------------------- HTTP
def criar_servidor(cfg: Config, porta: Optional[int] = None, senha: Optional[str] = None,
                   coletor=coletar) -> ThreadingHTTPServer:
    porta = cfg.painel_porta if porta is None else porta
    senha = senha or nova_senha(cfg)

    class Painel(BaseHTTPRequestHandler):
        server_version = "PainelMaestro"
        sys_version = ""

        def log_message(self, fmt, *args):  # sem log de cada pedido (o endereço leva a senha no #)
            log.debug("painel: " + fmt, *args)

        def _hosts(self) -> set[str]:
            p = self.server.server_address[1]
            return {f"127.0.0.1:{p}", f"localhost:{p}"}

        def _enviar(self, codigo: int, corpo: bytes, tipo: str, extra: Optional[dict] = None) -> None:
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            for k, v in {**CABECALHOS_SEGUROS, **(extra or {})}.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)

        def _recusar(self, codigo: int, motivo: str) -> None:
            self._enviar(codigo, json.dumps({"erro": motivo}, ensure_ascii=False).encode("utf-8"),
                         "application/json; charset=utf-8")

        def _procedencia_ok(self) -> Optional[str]:
            if (self.headers.get("Host") or "").lower() not in self._hosts():
                return "endereço não é este computador"
            origem = self.headers.get("Origin")
            if origem is not None and origem.lower() not in {f"http://{h}" for h in self._hosts()}:
                return "pedido vindo de outro site"
            if (self.headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
                return "pedido vindo de outro site"
            return None

        def do_GET(self):  # noqa: N802
            motivo = self._procedencia_ok()
            if motivo:
                return self._recusar(403, motivo)
            caminho = self.path.split("?", 1)[0].split("#", 1)[0]
            if caminho in ARQUIVOS:
                nome, tipo = ARQUIVOS[caminho]
                return self._enviar(200, (PASTA_PAGINA / nome).read_bytes(), tipo)
            if caminho == "/api/estado":
                dado = self.headers.get("Authorization") or ""
                if not (dado.startswith("Bearer ") and hmac.compare_digest(dado[7:].encode(), senha.encode())):
                    return self._recusar(401, "sem a senha do painel")
                try:
                    corpo = json.dumps(coletor(cfg), ensure_ascii=False, default=str).encode("utf-8")
                except Exception as e:  # noqa: BLE001
                    log.exception("painel: falha ao ler o estado")
                    return self._recusar(500, f"não consegui ler o estado ({type(e).__name__})")
                return self._enviar(200, corpo, "application/json; charset=utf-8")
            return self._recusar(404, "não existe")

        do_HEAD = do_GET  # noqa: N815

        def _so_leitura(self):
            self._recusar(405, "o painel só mostra; para agir, use o Telegram")

        do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _so_leitura  # noqa: N815

    srv = ThreadingHTTPServer(("127.0.0.1", porta), Painel)
    srv.daemon_threads = True
    return srv


def servir(cfg: Config, porta: Optional[int] = None) -> int:
    try:
        srv = criar_servidor(cfg, porta)
    except OSError as e:
        print(f"O painel não ligou: a porta {porta or cfg.painel_porta} está em uso ({e}).")
        return 3
    print(f"Painel do Maestro em http://127.0.0.1:{srv.server_address[1]}/ (só leitura). Ctrl+C para parar.")
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0
