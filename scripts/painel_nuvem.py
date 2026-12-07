"""Painel do PC para usar o servidor do Railway enquanto o app definitivo não fica pronto.

Abre no navegador uma página com três abas:
  - Conversa: fala com o Secretário (o mesmo POST /v1/mensagens do app). Pedido que precisa do seu OK mostra os botões.
  - Aprovações: tudo o que espera o seu OK (planos do Maestro com "~N% da sua cota"), com Aprovar / Recusar,
    e o acompanhamento do que você aprovou (resultado e arquivos entregues).
  - Saúde: o que está ligado no servidor e o botão "Testar o Haiku" (só para o administrador).

A entrada é automática: na primeira vez ele pede servidor, Supabase, chave PÚBLICA, e-mail e senha. A senha vai só
para o Supabase e nunca é guardada; fica guardada a "sessão renovável" em ~/.orquestria/painel_nuvem.json (no seu
usuário do Windows, fora do Vault e do Drive). Nas próximas vezes abre direto. "Sair" apaga a sessão.

Como usar: dois cliques em Painel_Nuvem.bat (ou: python painel_nuvem.py). Só usa o que vem com o Python.
A página só atende este PC (127.0.0.1) e exige uma chave aleatória criada a cada abertura.
"""
from __future__ import annotations

import json
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional

PASTA = Path.home() / ".orquestria"
ARQUIVO = PASTA / "painel_nuvem.json"
HISTORICO = PASTA / "painel_nuvem_conversa.json"
PORTA = 8777
MAX_HISTORICO = 200

# O que a página pode pedir ao servidor (método, caminho). Nada fora daqui passa.
_ID = r"[A-Za-z0-9_-]{1,80}"
_CONSULTA = r"(\?[A-Za-z0-9_=&-]{0,120})?"
PERMITIDOS = [
    ("GET", re.compile(r"^/v1/eu$")),
    ("GET", re.compile(rf"^/v1/pedidos{_CONSULTA}$")),
    ("GET", re.compile(rf"^/v1/pedidos/{_ID}$")),
    ("GET", re.compile(rf"^/v1/pedidos/{_ID}/entregas$")),
    ("GET", re.compile(rf"^/v1/atividades{_CONSULTA}$")),
    ("POST", re.compile(r"^/v1/mensagens$")),
    ("POST", re.compile(rf"^/v1/pedidos/{_ID}/(aprovar|recusar)$")),
    ("GET", re.compile(r"^/v1/admin/saude$")),
    ("POST", re.compile(r"^/v1/admin/testar_ia$")),
]


class Falha(Exception):
    pass


def pedir_web(metodo: str, url: str, cab: dict, corpo: Optional[bytes]) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def limpar_endereco(url: str, sufixos: tuple[str, ...] = ()) -> str:
    limpo = (url or "").strip().rstrip("/")
    for s in sufixos:
        if limpo.endswith(s):
            limpo = limpo[: -len(s)].rstrip("/")
    if limpo and not limpo.startswith("http"):
        limpo = "https://" + limpo
    return limpo


def _json(dados: bytes):
    try:
        return json.loads(dados or b"{}")
    except ValueError:
        return {}


def permitido(metodo: str, caminho: str) -> bool:
    return any(m == metodo and r.match(caminho) for m, r in PERMITIDOS)


class Conta:
    """Configuração + sessão do Supabase. Renova o passe sozinho; a senha nunca é guardada."""

    def __init__(self, arquivo: Path = ARQUIVO, pedir=pedir_web, relogio: Callable[[], float] = time.time):
        self.arquivo, self.pedir, self.relogio = arquivo, pedir, relogio
        self.trava = threading.Lock()
        self.dados: dict = {}
        try:
            self.dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.dados = {}

    # ---- arquivo
    def _gravar(self) -> None:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.arquivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.dados, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.arquivo)

    def publico(self) -> dict:
        d = self.dados
        return {"servidor": d.get("servidor", ""), "supabase": d.get("supabase", ""),
                "chave_publica": d.get("chave_publica", ""), "email": d.get("email", ""),
                "logado": bool(d.get("refresh_token"))}

    # ---- Supabase
    def _token(self, tipo: str, corpo: dict) -> None:
        url = limpar_endereco(self.dados["supabase"], ("/rest/v1", "/auth/v1")) + f"/auth/v1/token?grant_type={tipo}"
        st, resp = self.pedir("POST", url, {"apikey": self.dados["chave_publica"], "Content-Type": "application/json"},
                              json.dumps(corpo).encode())
        d = _json(resp) if isinstance(_json(resp), dict) else {}
        if st == 200 and d.get("access_token") and d.get("refresh_token"):
            self.dados.update(access_token=d["access_token"], refresh_token=d["refresh_token"],
                              expira_em=self.relogio() + int(d.get("expires_in") or 3600))
            self._gravar()
            return
        if tipo == "refresh_token":
            self.sair()
            raise Falha("A sessão venceu. Entre de novo com o seu e-mail e senha.")
        if st in (400, 401) and b"invalid" in resp.lower() and b"api" not in resp.lower():
            raise Falha("E-mail ou senha errados (os mesmos do app).")
        if st in (401, 403):
            raise Falha("O Supabase recusou a chave pública. Confira se colou a chave anon/publishable certa.")
        raise Falha(f"O Supabase respondeu {st}. Confira o endereço do Supabase.")

    def entrar(self, servidor: str, supabase: str, chave_publica: str, email: str, senha: str) -> None:
        if not all(x.strip() for x in (servidor, supabase, chave_publica, email)) or not senha:
            raise Falha("Preencha todos os campos.")
        with self.trava:
            self.dados = {"servidor": limpar_endereco(servidor, ("/vivo", "/v1")),
                          "supabase": limpar_endereco(supabase, ("/rest/v1", "/auth/v1")),
                          "chave_publica": chave_publica.strip(), "email": email.strip()}
            self._token("password", {"email": self.dados["email"], "password": senha})

    def sair(self) -> None:
        for k in ("access_token", "refresh_token", "expira_em"):
            self.dados.pop(k, None)
        if self.dados:
            self._gravar()

    def passe(self, forcar: bool = False) -> str:
        with self.trava:
            if not self.dados.get("refresh_token"):
                raise Falha("Entre primeiro.")
            if forcar or not self.dados.get("access_token") or self.relogio() > float(self.dados.get("expira_em", 0)) - 60:
                self._token("refresh_token", {"refresh_token": self.dados["refresh_token"]})
            return self.dados["access_token"]

    # ---- servidor
    def servidor(self, metodo: str, caminho: str, corpo: Optional[dict] = None,
                 chave_idem: str = "") -> tuple[int, object]:
        if not permitido(metodo, caminho):
            return 403, {"erro": "Caminho não permitido pelo painel.", "codigo": "nao_permitido"}
        for tentativa in (0, 1):
            cab = {"Authorization": f"Bearer {self.passe(forcar=tentativa == 1)}", "Content-Type": "application/json"}
            if chave_idem:
                cab["Idempotency-Key"] = chave_idem[:120]
            dados = json.dumps(corpo).encode() if metodo == "POST" else None
            st, resp = self.pedir(metodo, self.dados["servidor"] + caminho, cab, dados)
            r = _json(resp)
            if st == 401 and tentativa == 0 and isinstance(r, dict) and r.get("codigo") == "login_vencido":
                continue
            return st, r
        return st, r


class Historico:
    def __init__(self, arquivo: Path = HISTORICO):
        self.arquivo = arquivo

    def ler(self) -> list:
        try:
            x = json.loads(self.arquivo.read_text(encoding="utf-8"))
            return x if isinstance(x, list) else []
        except (OSError, ValueError):
            return []

    def gravar(self, itens: list) -> None:
        itens = [i for i in itens if isinstance(i, dict)][-MAX_HISTORICO:]
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self.arquivo.write_text(json.dumps(itens, ensure_ascii=False), encoding="utf-8")


def criar_servidor(conta: Conta, historico: Historico, porta: int = PORTA, chave: Optional[str] = None):
    """Devolve (servidor_http, chave). porta 0 = qualquer livre (testes)."""
    chave = chave or secrets.token_urlsafe(24)
    pagina = PAGINA.replace("__CHAVE__", chave).encode("utf-8")

    class Atende(BaseHTTPRequestHandler):
        def log_message(self, *_a):  # sem barulho no terminal
            pass

        def _responder(self, st: int, corpo, tipo="application/json; charset=utf-8") -> None:
            dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode("utf-8")
            self.send_response(st)
            self.send_header("Content-Type", tipo)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)

        def _local(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")      # contra página de fora apontando para cá

        def _autorizado(self) -> bool:
            return self._local() and secrets.compare_digest(self.headers.get("X-Chave", ""), chave)

        def _corpo(self) -> dict:
            n = min(int(self.headers.get("Content-Length") or 0), 200_000)
            x = _json(self.rfile.read(n)) if n else {}
            return x if isinstance(x, dict) else {}

        def do_GET(self):
            if self.path.split("?")[0] == "/" and self._local():
                return self._responder(200, pagina, "text/html; charset=utf-8")
            if not self._autorizado():
                return self._responder(403, {"erro": "Sem permissão."})
            if self.path == "/local/estado":
                return self._responder(200, conta.publico())
            if self.path == "/local/historico":
                return self._responder(200, historico.ler())
            return self._responder(404, {"erro": "Não existe."})

        def do_POST(self):
            if not self._autorizado():
                return self._responder(403, {"erro": "Sem permissão."})
            corpo = self._corpo()
            try:
                if self.path == "/local/entrar":
                    conta.entrar(str(corpo.get("servidor", "")), str(corpo.get("supabase", "")),
                                 str(corpo.get("chave_publica", "")), str(corpo.get("email", "")),
                                 str(corpo.get("senha", "")))
                    return self._responder(200, conta.publico())
                if self.path == "/local/sair":
                    conta.sair()
                    return self._responder(200, conta.publico())
                if self.path == "/local/historico":
                    historico.gravar(list(corpo.get("itens") or []))
                    return self._responder(200, {"ok": True})
                if self.path == "/local/api":
                    st, r = conta.servidor(str(corpo.get("metodo", "GET")).upper(), str(corpo.get("caminho", "")),
                                           corpo.get("corpo") if isinstance(corpo.get("corpo"), dict) else {},
                                           str(corpo.get("chave_idem") or ""))
                    return self._responder(200, {"status": st, "dados": r})
            except Falha as e:
                return self._responder(200, {"status": 0, "erro": str(e), "precisa_entrar": True})
            except (urllib.error.URLError, OSError) as e:
                return self._responder(200, {"status": 0, "erro": f"Não consegui falar com o servidor "
                                                                  f"({e.__class__.__name__}). Internet ou endereço?"})
            return self._responder(404, {"erro": "Não existe."})

    for p in ([porta] if porta == 0 else [porta, porta + 1, porta + 2, 0]):
        try:
            return ThreadingHTTPServer(("127.0.0.1", p), Atende), chave
        except OSError:
            continue
    raise OSError("nenhuma porta livre")


def principal(argv: list[str]) -> int:
    srv, chave = criar_servidor(Conta(), Historico())
    endereco = f"http://127.0.0.1:{srv.server_address[1]}/#k={chave}"
    print("Painel do OrquestrIA aberto no navegador.")
    print("Se não abrir sozinho, copie e cole no navegador:\n  " + endereco)
    print("Para fechar o painel, feche esta janela (ou Ctrl+C).")
    if "--sem-navegador" not in argv:
        webbrowser.open(endereco)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


PAGINA = r"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OrquestrIA</title>
<style>
:root{--f:#f6f7f9;--c:#fff;--t:#1d2330;--s:#667085;--b:#e3e6eb;--a:#2f5bd3;--ok:#16794a;--no:#b42318;--w:#fff6e5}
@media(prefers-color-scheme:dark){:root{--f:#13161c;--c:#1c2029;--t:#e7e9ee;--s:#98a2b3;--b:#2c3240;--a:#7c9cff;--ok:#3ccf8e;--no:#ff7a70;--w:#3a2f17}}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 system-ui,Segoe UI,sans-serif;background:var(--f);color:var(--t)}
header{display:flex;gap:6px;align-items:center;padding:10px 16px;background:var(--c);border-bottom:1px solid var(--b);position:sticky;top:0}
header b{margin-right:12px}.aba{border:0;background:none;color:var(--s);padding:8px 12px;border-radius:8px;cursor:pointer;font:inherit}
.aba.on{background:var(--f);color:var(--t);font-weight:600}.sel{margin-left:auto;color:var(--s);font-size:13px}
.n{display:inline-block;min-width:18px;padding:0 5px;border-radius:9px;background:var(--no);color:#fff;font-size:12px;text-align:center;margin-left:4px}
main{max-width:860px;margin:0 auto;padding:16px}.card{background:var(--c);border:1px solid var(--b);border-radius:12px;padding:14px;margin-bottom:12px}
#msgs{display:flex;flex-direction:column;gap:8px;padding-bottom:90px}.m{max-width:80%;padding:9px 12px;border-radius:12px;white-space:pre-wrap;word-wrap:break-word}
.eu{align-self:flex-end;background:var(--a);color:#fff}.ele{align-self:flex-start;background:var(--c);border:1px solid var(--b)}
.m small{display:block;color:var(--s);font-size:12px;margin-top:4px}.eu small{color:#dfe6ff}
#barra{position:fixed;left:0;right:0;bottom:0;background:var(--c);border-top:1px solid var(--b);padding:10px}
#barra div{max-width:860px;margin:0 auto;display:flex;gap:8px}textarea,input{flex:1;font:inherit;padding:9px;border:1px solid var(--b);border-radius:8px;background:var(--f);color:var(--t)}
textarea{resize:none;height:44px}button.p{background:var(--a);color:#fff;border:0;border-radius:8px;padding:9px 16px;font:inherit;cursor:pointer}
button.s{background:none;border:1px solid var(--b);color:var(--t);border-radius:8px;padding:7px 12px;font:inherit;cursor:pointer}
button.ok{background:var(--ok);color:#fff;border:0;border-radius:8px;padding:7px 14px;cursor:pointer;font:inherit}
button.no{background:none;color:var(--no);border:1px solid var(--no);border-radius:8px;padding:7px 14px;cursor:pointer;font:inherit}
button:disabled{opacity:.5;cursor:default}.mut{color:var(--s);font-size:13px}.cota{background:var(--w);border-radius:8px;padding:6px 10px;display:inline-block;margin:6px 0}
label{display:block;margin:10px 0 4px;font-size:13px;color:var(--s)}form input{width:100%}.erro{color:var(--no)}.tag{font-size:12px;padding:2px 8px;border-radius:9px;border:1px solid var(--b);color:var(--s)}
ol{margin:6px 0 6px 18px;padding:0}.linha{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.oculto{display:none}a{color:var(--a)}
</style></head><body>
<header><b>OrquestrIA</b>
<button class="aba on" data-aba="conversa">Conversa</button>
<button class="aba" data-aba="aprovacoes">Aprovações<span id="nAprov"></span></button>
<button class="aba" data-aba="saude">Saúde</button>
<span class="sel" id="quem"></span></header>
<main>
<section id="entrar" class="oculto"><div class="card"><h3>Entrar no servidor</h3>
<p class="mut">Só na primeira vez. A senha vai direto para o Supabase e não fica guardada.</p>
<form id="fEntrar"><label>Endereço do servidor (Railway)</label><input name="servidor" placeholder="https://xxxx.up.railway.app">
<label>Endereço do Supabase</label><input name="supabase" placeholder="https://xxxx.supabase.co">
<label>Chave PÚBLICA do Supabase (anon / publishable; nunca a secreta)</label><input name="chave_publica">
<label>Seu e-mail (o do app)</label><input name="email" type="email"><label>Sua senha</label><input name="senha" type="password">
<p id="eEntrar" class="erro"></p><button class="p">Entrar</button></form></div></section>
<section id="conversa" class="oculto"><div id="msgs"></div>
<div id="barra"><div><textarea id="texto" placeholder="Escreva para o Secretário… (Enter envia; Shift+Enter pula linha). Ex.: /maestro monte o checklist de abertura da loja"></textarea>
<button class="p" id="enviar">Enviar</button></div></div></section>
<section id="aprovacoes" class="oculto"><div class="linha"><h3 style="margin:0">Esperando o seu OK</h3><button class="s" id="atualizar">Atualizar</button></div>
<div id="lAprov"><p class="mut">Carregando…</p></div><h3>Acompanhando</h3><div id="lAcomp"><p class="mut">Nada por enquanto.</p></div></section>
<section id="saude" class="oculto"><div class="card" id="cSaude"><p class="mut">Carregando…</p></div>
<div class="card"><div class="linha"><button class="p" id="testar">Testar o Haiku</button><span id="rTeste" class="mut">Faz uma chamada curta de verdade ao Haiku pelo servidor.</span></div></div>
<div class="card linha"><span class="mut">Sair apaga a sessão guardada neste PC.</span><button class="s" id="sair">Sair</button></div></section>
</main>
<script>
const CHAVE='__CHAVE__';  // vem na própria página: F5 numa aba antiga pega a chave nova
const FINAIS=['completed','failed','interrupted'];const NOMES={received:'recebido',classified:'entendido',planned:'planejado',awaiting_approval:'esperando o seu OK',queued:'na fila',running:'trabalhando',verifying:'conferindo',completed:'pronto',failed:'falhou',interrupted:'interrompido'};
let hist=[],acomp=JSON.parse(sessionStorage.getItem('acomp')||'[]'),abaAtual='conversa';
const $=s=>document.querySelector(s);const esc=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function local(caminho,corpo){const r=await fetch(caminho,{method:corpo?'POST':'GET',headers:{'X-Chave':CHAVE,'Content-Type':'application/json'},body:corpo?JSON.stringify(corpo):undefined});return r.json()}
async function api(metodo,caminho,corpo,chave_idem){const r=await local('/local/api',{metodo,caminho,corpo:corpo||{},chave_idem});if(r.erro==='Sem permissão.'){alert('O painel foi aberto de novo. Esta aba ficou velha: aperte F5 (ou feche esta aba e use a nova).');return {status:0,erro:'Aperte F5 nesta aba.'}}if(r.precisa_entrar)mostrarEntrar(r.erro);return r}
function erroDe(r){return r.erro||(r.dados&&r.dados.erro)||('O servidor respondeu '+r.status)}
function mostrar(aba){abaAtual=aba;for(const s of ['entrar','conversa','aprovacoes','saude'])$('#'+s).classList.toggle('oculto',s!==aba);document.querySelectorAll('.aba').forEach(b=>b.classList.toggle('on',b.dataset.aba===aba));if(aba==='aprovacoes')carregarAprov();if(aba==='saude')carregarSaude();if(aba==='conversa')$('#texto').focus()}
function mostrarEntrar(e){mostrar('entrar');$('#eEntrar').textContent=e||''}
document.querySelectorAll('.aba').forEach(b=>b.onclick=()=>mostrar(b.dataset.aba));
// ---------- conversa
function bolha(i){const d=document.createElement('div');d.className='m '+(i.de==='eu'?'eu':'ele');d.id=i.id?'b-'+i.id:'';let h=esc(i.texto);
 if(i.ok)h+=`<div class="linha" style="margin-top:8px"><button class="ok" data-rid="${esc(i.rid)}" data-sim="1">Aprovar</button><button class="no" data-rid="${esc(i.rid)}" data-sim="0">Recusar</button></div>`;
 if(i.entregas&&i.entregas.length)h+='<div style="margin-top:6px">'+i.entregas.map(e=>`📎 <a href="${esc(e.link)}" target="_blank" rel="noopener">${esc(e.nome)}</a>`).join('<br>')+'</div>';
 h+=`<small>${esc(i.hora||'')}</small>`;d.innerHTML=h;return d}
function desenhar(){const m=$('#msgs');m.innerHTML='';hist.forEach(i=>m.appendChild(bolha(i)));window.scrollTo(0,document.body.scrollHeight)}
function hora(){return new Date().toLocaleString('pt-BR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})}
function salvar(){local('/local/historico',{itens:hist})}
$('#msgs').onclick=async ev=>{const b=ev.target.closest('button[data-rid]');if(!b)return;b.parentNode.querySelectorAll('button').forEach(x=>x.disabled=true);await decidir(b.dataset.rid,b.dataset.sim==='1');const i=hist.find(x=>x.rid===b.dataset.rid&&x.ok);if(i){i.ok=false;i.texto+='\n('+(b.dataset.sim==='1'?'aprovado':'recusado')+')'}acompanharConversa(b.dataset.rid);desenhar();salvar()};
async function enviar(){const t=$('#texto').value.trim();if(!t)return;$('#texto').value='';$('#enviar').disabled=true;
 hist.push({de:'eu',texto:t,hora:hora()});const resp={de:'ele',texto:'…',hora:hora(),id:Math.random().toString(36).slice(2)};hist.push(resp);desenhar();
 const r=await api('POST','/v1/mensagens',{texto:t},crypto.randomUUID());$('#enviar').disabled=false;
 if(r.status!==202){resp.texto='Não deu certo: '+erroDe(r);desenhar();salvar();return}
 resp.rid=r.dados.request_id;salvar();acompanharConversa(resp.rid)}
async function acompanharConversa(rid){for(let n=0;n<150;n++){const r=await api('GET','/v1/pedidos/'+rid);const p=r.dados||{};const i=[...hist].reverse().find(x=>x.rid===rid&&x.de==='ele');if(!i)return;
 if(r.status===200&&(FINAIS.includes(p.status)||p.precisa_ok)){i.texto=p.resultado||p.erro||(p.precisa_ok?'Preciso do seu OK: '+(p.motivo_ok||'confirmar'):'Feito.');i.ok=!!p.precisa_ok;i.hora=hora();
  if(p.status==='completed'){const e=await api('GET','/v1/pedidos/'+rid+'/entregas');if(e.status===200)i.entregas=e.dados}desenhar();salvar();contarAprov();return}
 if(r.status!==200&&r.status!==0){i.texto='Não consegui acompanhar: '+erroDe(r);desenhar();salvar();return}
 i.texto='… ('+(NOMES[p.status]||p.status||'esperando')+')';desenhar();await new Promise(ok=>setTimeout(ok,n<20?1500:4000))}}
$('#enviar').onclick=enviar;$('#texto').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();enviar()}};
// ---------- aprovações
async function decidir(rid,sim){const r=await api('POST','/v1/pedidos/'+rid+'/'+(sim?'aprovar':'recusar'),{});if(r.status!==200)alert('Não deu certo: '+erroDe(r));else if(sim&&!acomp.includes(rid)){acomp.unshift(rid);acomp=acomp.slice(0,15);sessionStorage.setItem('acomp',JSON.stringify(acomp))}contarAprov();return r}
async function contarAprov(){const r=await api('GET','/v1/pedidos?status=awaiting_approval&limite=50');if(r.status!==200)return[];const n=r.dados.length;$('#nAprov').innerHTML=n?`<span class="n">${n}</span>`:'';document.title=(n?`(${n}) `:'')+'OrquestrIA';return r.dados}
function plano(p){let h='';if(p.plano){h+=`<p><b>${esc(p.plano.resumo)}</b></p>`;if(p.plano.passos&&p.plano.passos.length)h+='<ol>'+p.plano.passos.map(x=>`<li>${esc(x)}</li>`).join('')+'</ol>'}
 if(p.cota)h+=`<div class="cota">Deve usar ~${esc(p.cota.custo_pct)}% da sua cota${p.cota.cabe?'':' (não cabe)'}</div>`;return h}
async function carregarAprov(){const lista=await contarAprov();const el=$('#lAprov');if(!lista.length){el.innerHTML='<p class="mut">Nada esperando o seu OK.</p>'}else{el.innerHTML='';
 for(const x of lista){const d=await api('GET','/v1/pedidos/'+x.request_id);const p=d.dados||x;const c=document.createElement('div');c.className='card';
  c.innerHTML=`<div class="linha"><span class="tag">${esc(p.tipo)}</span><span class="mut">${esc(p.request_id)} · ${esc(new Date(p.criado_em).toLocaleString('pt-BR'))}</span></div>
  <p>${esc(p.motivo_ok||'Pede o seu OK.')}</p>${plano(p)}<div class="linha"><button class="ok">Aprovar</button><button class="no">Recusar</button></div>`;
  c.querySelector('.ok').onclick=async()=>{c.querySelectorAll('button').forEach(b=>b.disabled=true);await decidir(p.request_id,true);carregarAprov()};
  c.querySelector('.no').onclick=async()=>{if(!confirm('Recusar este pedido?'))return;c.querySelectorAll('button').forEach(b=>b.disabled=true);await decidir(p.request_id,false);carregarAprov()};el.appendChild(c)}}
 carregarAcomp()}
async function carregarAcomp(){const el=$('#lAcomp');if(!acomp.length){el.innerHTML='<p class="mut">Nada por enquanto.</p>';return}el.innerHTML='';
 for(const rid of acomp){const r=await api('GET','/v1/pedidos/'+rid);if(r.status!==200)continue;const p=r.dados;const c=document.createElement('div');c.className='card';
  let h=`<div class="linha"><span class="tag">${esc(p.tipo)}</span><b>${esc(NOMES[p.status]||p.status)}</b><span class="mut">${esc(rid)}</span></div>${plano(p)}`;
  if(p.resultado)h+=`<p style="white-space:pre-wrap">${esc(p.resultado)}</p>`;if(p.erro)h+=`<p class="erro">${esc(p.erro)}</p>`;
  if(p.status==='completed'){const e=await api('GET','/v1/pedidos/'+rid+'/entregas');if(e.status===200&&e.dados.length)h+='<p>'+e.dados.map(x=>`📎 <a href="${esc(x.link)}" target="_blank" rel="noopener">${esc(x.nome)}</a>`).join('<br>')+'</p><p class="mut">Links valem 10 minutos; atualize para gerar de novo.</p>'}
  c.innerHTML=h;el.appendChild(c)}}
$('#atualizar').onclick=carregarAprov;
// ---------- saúde
const SN=v=>v?'✅ ligado':'⬜ desligado';
async function carregarSaude(){const el=$('#cSaude');const r=await api('GET','/v1/admin/saude');
 if(r.status===403){el.innerHTML=await naoAdmin();return}
 if(r.status===404){el.innerHTML='<p class="mut">O servidor ainda não tem a rota de saúde (publique a versão nova no Railway).</p>';return}
 if(r.status!==200){el.innerHTML=`<p class="erro">${esc(erroDe(r))}</p>`;return}const s=r.dados;
 el.innerHTML=`<p><b>${esc(s.frase)}</b></p><p>IA (Gateway): ${SN(s.gateway)}<br>Pela assinatura: ${SN(s.assinatura)}<br>Pela API paga: ${SN(s.api_paga)}<br>Maestro: ${SN(s.maestro)}<br>Memória: ${SN(s.memoria)}<br>Aviso no celular: ${SN(s.aviso_no_celular)}</p>`+
 (s.modelos&&Object.keys(s.modelos).length?'<p class="mut">Modelos: '+Object.entries(s.modelos).map(([k,v])=>esc(k)+' = '+esc(v)).join(' · ')+'</p>':'')}
async function naoAdmin(){const eu=await api('GET','/v1/eu');const id=eu.dados&&eu.dados.usuario_id;
 return `<p><b>O servidor não reconhece esta conta como administrador.</b> Por isso a IA pela sua assinatura (o Haiku) recusa as suas frases.</p>`+
 (id?`<p>O seu ID (User UID) é:</p><p><code style="font-size:15px;user-select:all">${esc(id)}</code> <button class="s" id="copiarId">Copiar</button></p>`:'')+
 `<p class="mut">No Railway, aba Variables, a variável <b>ORQUESTRIA_ADMIN_ID</b> precisa ter exatamente esse texto (sem aspas, sem espaço). Salve; o Railway publica de novo sozinho (uns 2 minutos). Depois volte aqui e aperte Testar o Haiku.</p>`}
document.addEventListener('click',e=>{if(e.target.id==='copiarId'){navigator.clipboard.writeText(e.target.previousElementSibling.textContent);e.target.textContent='Copiado'}});
$('#testar').onclick=async()=>{$('#testar').disabled=true;$('#rTeste').textContent='Testando… (pode levar até 1 minuto)';const r=await api('POST','/v1/admin/testar_ia');$('#testar').disabled=false;
 if(r.status===403){$('#rTeste').textContent='Esta conta não é a de administrador no servidor (veja acima).';carregarSaude();return}
 if(r.status!==200){$('#rTeste').textContent='Não deu certo: '+erroDe(r);return}const t=r.dados;
 $('#rTeste').textContent=t.ok?`✅ O Haiku respondeu "${t.resposta}" em ${t.segundos} s (modelo ${t.modelo}).`:'❌ '+t.frase}
$('#sair').onclick=async()=>{if(!confirm('Sair deste PC?'))return;await local('/local/sair',{});mostrarEntrar('')};
// ---------- entrada automática
$('#fEntrar').onsubmit=async e=>{e.preventDefault();const f=Object.fromEntries(new FormData(e.target));$('#eEntrar').textContent='Entrando…';
 const r=await local('/local/entrar',f);if(r.erro){$('#eEntrar').textContent=r.erro;return}e.target.senha.value='';iniciar()};
async function iniciar(){const s=await local('/local/estado');const f=$('#fEntrar');for(const k of ['servidor','supabase','chave_publica','email'])if(s[k])f[k].value=s[k];
 if(!s.logado){mostrarEntrar('');return}$('#quem').textContent=s.email;hist=await local('/local/historico');desenhar();mostrar('conversa');
 contarAprov();hist.filter(i=>i.rid&&i.de==='ele'&&i.texto.startsWith('…')).forEach(i=>acompanharConversa(i.rid))}
setInterval(()=>{if(abaAtual!=='entrar')contarAprov()},20000);iniciar();
</script></body></html>
"""

if __name__ == "__main__":
    sys.exit(principal(sys.argv))
