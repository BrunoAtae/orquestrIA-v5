"""Aviso no celular (push) pelo Firebase Cloud Messaging (P-56, 03/12/2026).

Quando o Secretário responde no chat (ou um pedido precisa do seu OK), o PC manda um aviso para o celular, mesmo
com o app fechado. Quem manda é sempre o PC (a nuvem nunca chama o PC):

    PC ──> Supabase: lê os "endereços" dos aparelhos do dono (tabela `dispositivos`, nuvem/005_dispositivos.sql)
    PC ──> Google: troca a conta de serviço do Firebase por um passe de 1 h
    PC ──> Firebase (FCM, API HTTP v1): um aviso por aparelho

O aviso NUNCA leva o texto da conversa (aparece na tela de bloqueio): só "O Secretário respondeu" ou
"🔐 Um pedido precisa do seu OK". No máximo 1 aviso por rodada da ponte; um aviso novo substitui o anterior.

Configuração: no `.env` do PC, FIREBASE_CONTA_SERVICO=<caminho do JSON da conta de serviço do Firebase>. O JSON
fica fora do Vault e do Git; o caminho, a chave privada e os passes nunca vão para log, mensagem ou erro.
Sem isso, o aviso fica desligado e o `/nuvem` diz por quê.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("secretario.nuvem")

ENV_CONTA = "FIREBASE_CONTA_SERVICO"
TITULO_RESPOSTA = "O Secretário respondeu"
TITULO_OK = "🔐 Um pedido precisa do seu OK"
CORPO_RESPOSTA = "Toque para abrir a conversa."
CORPO_OK = "Toque para ver o pedido e aprovar ou negar."
ETIQUETA = "orquestria-conversa"  # o aviso novo troca o anterior na bandeja do celular
# Endereços fixos do Google (não confiamos no "token_uri" que vem no JSON).
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
ESCOPO = "https://www.googleapis.com/auth/firebase.messaging"
FCM = "https://fcm.googleapis.com/v1/projects/{projeto}/messages:send"
TEMPO_S = 10
PASSE_S = 3600

# (método, url, cabeçalhos, corpo) -> (status, corpo). Nos testes, entra um Firebase de mentira.
Transporte = Callable[[str, str, dict[str, str], Optional[bytes]], tuple[int, bytes]]


class AvisoErro(Exception):
    """Erro já sem chave, passe ou endereço de aparelho, com uma frase curta."""


def _http(metodo: str, url: str, cabecalhos: dict[str, str], corpo: Optional[bytes]) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cabecalhos)
    try:
        with urllib.request.urlopen(req, timeout=TEMPO_S) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _b64(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class ContaServico:
    projeto: str
    email: str
    chave_pem: str

    def __repr__(self) -> str:  # nunca mostra a chave
        return f"ContaServico(projeto={self.projeto!r})"


def _dentro(arquivo: Path, pasta: Path) -> bool:
    try:
        return arquivo.resolve().is_relative_to(pasta.resolve())
    except OSError:
        return False


def ler_conta(caminho: str) -> ContaServico:
    """O JSON da conta de serviço -> o que o envio usa. Erro com motivo claro (sem mostrar o conteúdo)."""
    caminho = (caminho or "").strip()
    if not caminho:
        raise AvisoErro(f"falta {ENV_CONTA} no .env (o caminho do JSON da conta de serviço do Firebase)")
    p = Path(caminho)
    if not p.is_file():
        raise AvisoErro(f"não achei o arquivo de {ENV_CONTA} (confira o caminho no .env)")
    try:
        texto = p.read_text(encoding="utf-8")
    except (OSError, ValueError):  # ValueError: arquivo que não é texto (UnicodeDecodeError)
        raise AvisoErro(f"o arquivo de {ENV_CONTA} não é um JSON que eu entenda") from None
    return _conta_do_json(texto, f"o arquivo de {ENV_CONTA}")


def ler_conta_de_texto(json_texto: str, origem: str = "a conta do Firebase") -> ContaServico:
    """A mesma validação de `ler_conta`, a partir do texto do JSON (no servidor, vem de variável de ambiente)."""
    return _conta_do_json(json_texto or "", origem)


def _conta_do_json(texto: str, origem: str) -> ContaServico:
    try:
        j = json.loads(texto)
    except ValueError:
        raise AvisoErro(f"{origem} não é um JSON que eu entenda") from None
    if not isinstance(j, dict) or j.get("type") != "service_account":
        raise AvisoErro(f"{origem} não é de conta de serviço (baixe em Contas de serviço > "
                        "Gerar nova chave privada)")
    projeto, email, chave = (str(j.get(k) or "") for k in ("project_id", "client_email", "private_key"))
    if not (projeto and email and "PRIVATE KEY" in chave):
        raise AvisoErro(f"{origem} está incompleto (falta projeto, e-mail ou chave)")
    return ContaServico(projeto, email, chave)


def impressao(m: dict[str, Any]) -> str:
    """Identifica uma fala do Secretário sem depender dos botões (que somem depois do clique)."""
    texto = hashlib.sha256(str(m.get("texto", "")).encode("utf-8")).hexdigest()[:16]
    return f"{m.get('quando', '')}|{m.get('responde_a', '')}|{m.get('pedido', '')}|{texto}"


class Vigia:
    """Olha o bloco `conversa` que acabou de ir para a nuvem e diz se há fala NOVA do Secretário.
    A primeira olhada (motor acabou de ligar) só marca o que já existe: reiniciar o PC não dispara aviso."""

    def __init__(self) -> None:
        self._vistas: Optional[set[str]] = None

    def novidade(self, conversa: dict[str, Any]) -> Optional[str]:
        """None (nada novo), "resposta" ou "ok" (alguma fala nova tem botão de aprovar)."""
        falas = [m for m in conversa.get("mensagens") or [] if isinstance(m, dict) and m.get("de") == "maestro"
                 and m.get("via") in (None, "celular")]  # espelho de outro canal (Telegram): você já viu lá
        atuais = {impressao(m): m for m in falas}
        if self._vistas is None:
            self._vistas = set(atuais)
            return None
        novas = [m for k, m in atuais.items() if k not in self._vistas]
        self._vistas = set(atuais)
        if not novas:
            return None
        if any(str(o.get("texto", "")).startswith("/decidir ") for m in novas for o in m.get("opcoes") or []
               if isinstance(o, dict)):
            return "ok"
        return "resposta"


@dataclass
class SituacaoAviso:
    enviados: int = 0      # avisos que o Firebase aceitou desde que o motor ligou
    aparelhos: Optional[int] = None  # celulares cadastrados na última consulta (None = ainda não consultou)
    ultimo: str = ""       # hora do último aviso aceito
    erro: str = ""         # o último erro ('' = o último deu certo)


class AvisoPush:
    """Manda o aviso. Desligado (sem conta) = `motivo` diz por quê e nada acontece."""

    def __init__(self, conta: Optional[ContaServico], supabase: Any, dono: str, motivo: str = "",
                 transporte: Optional[Transporte] = None, relogio_s: Callable[[], float] = time.time,
                 agora_iso: Optional[Callable[[], str]] = None):
        self.conta, self.supabase, self.dono = conta, supabase, dono
        self.motivo = motivo if conta is None else ""
        self._http = transporte or _http
        self._relogio_s = relogio_s
        self._agora_iso = agora_iso or (lambda: time.strftime("%Y-%m-%dT%H:%M:%S"))
        self._passe = ""
        self._passe_ate = 0.0
        self._proxima_consulta = 0.0
        self.vigia = Vigia()
        self.situacao = SituacaoAviso()

    @property
    def ligado(self) -> bool:
        return self.conta is not None

    @classmethod
    def montar(cls, env: dict[str, str], supabase: Any, dono: str, vault: Optional[Path] = None,
               **kw) -> "AvisoPush":
        try:
            caminho = env.get(ENV_CONTA, "").strip()
            if vault is not None and caminho and _dentro(Path(caminho), Path(vault)):
                raise AvisoErro(f"o arquivo de {ENV_CONTA} está dentro do Vault (Google Drive); segredo não fica "
                                "lá: mova para C:/Users/SeuUsuario/.orquestria e ajuste o caminho no .env")
            conta = ler_conta(caminho)
        except AvisoErro as e:
            return cls(None, supabase, dono, motivo=str(e), **kw)
        return cls(conta, supabase, dono, **kw)

    # ------------------------------------------------------------ Google
    def _assinatura(self) -> str:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        agora = int(self._relogio_s())
        cab = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        corpo = _b64(json.dumps({"iss": self.conta.email, "scope": ESCOPO, "aud": GOOGLE_TOKEN,
                                 "iat": agora, "exp": agora + PASSE_S}).encode())
        try:
            chave = serialization.load_pem_private_key(self.conta.chave_pem.encode("utf-8"), password=None)
            assinatura = chave.sign(f"{cab}.{corpo}".encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
        except (ValueError, TypeError):
            raise AvisoErro(f"a chave do arquivo de {ENV_CONTA} não abriu (baixe uma nova)") from None
        return f"{cab}.{corpo}.{_b64(assinatura)}"

    def _passe_google(self) -> str:
        if self._passe and self._relogio_s() < self._passe_ate:
            return self._passe
        corpo = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                        "assertion": self._assinatura()}).encode("ascii")
        status, resposta = self._chamar("POST", GOOGLE_TOKEN,
                                        {"Content-Type": "application/x-www-form-urlencoded"}, corpo)
        try:
            j = json.loads(resposta.decode("utf-8"))
        except ValueError:
            j = {}
        if status != 200 or not isinstance(j, dict) or not j.get("access_token"):
            motivo = str(j.get("error", "")) if isinstance(j, dict) else ""
            raise AvisoErro(f"o Google recusou a conta de serviço ({status}{': ' + motivo[:60] if motivo else ''})")
        self._passe = str(j["access_token"])
        self._passe_ate = self._relogio_s() + max(60, int(j.get("expires_in", PASSE_S))) - 300
        return self._passe

    def _chamar(self, metodo: str, url: str, cab: dict[str, str], corpo: Optional[bytes]) -> tuple[int, bytes]:
        try:
            return self._http(metodo, url, cab, corpo)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise AvisoErro(f"não consegui chegar no Google/Firebase ({type(e).__name__})") from None

    # ------------------------------------------------------------ Supabase (tabela dispositivos)
    def _tokens(self) -> list[str]:
        q = urllib.parse.urlencode({"select": "token", "dono": f"eq.{self.dono}", "order": "atualizado_em.desc",
                                    "limit": "10"})
        try:
            linhas = self.supabase._pedir("GET", f"/dispositivos?{q}") or []
        except Exception as e:  # noqa: BLE001 - NuvemErro (já sem a chave) ou falha de rede
            texto = str(e)
            if "404" in texto or "PGRST205" in texto or "dispositivos" in texto:
                raise AvisoErro("a tabela dos celulares não existe no Supabase: rode o nuvem/005_dispositivos.sql "
                                "no SQL Editor") from None
            raise AvisoErro(f"não consegui ler os celulares no Supabase ({texto[:120]})") from None
        tokens = [str(x["token"]) for x in linhas if isinstance(x, dict) and x.get("token")]
        self.situacao.aparelhos = len(tokens)
        return tokens

    def _esquecer(self, token: str) -> None:
        q = urllib.parse.urlencode({"dono": f"eq.{self.dono}", "token": f"eq.{token}"})
        try:
            self.supabase._pedir("DELETE", f"/dispositivos?{q}", prefer="return=minimal")
        except Exception:  # noqa: BLE001 - fica para a próxima vez
            log.warning("nuvem: não consegui tirar um aparelho que saiu do aviso")

    # ------------------------------------------------------------ envio
    def _mensagem(self, token: str, tipo: str) -> dict[str, Any]:
        titulo, corpo = (TITULO_OK, CORPO_OK) if tipo == "ok" else (TITULO_RESPOSTA, CORPO_RESPOSTA)
        return {"message": {
            "token": token,
            "notification": {"title": titulo, "body": corpo},
            "data": {"abrir": "conversa"},
            "android": {"priority": "high", "notification": {"tag": ETIQUETA}},
        }}

    def enviar(self, tipo: str) -> int:
        """Um aviso ("resposta" ou "ok") para cada aparelho do dono. Devolve quantos o Firebase aceitou.
        Erro vira AvisoErro (sem chave, passe nem endereço de aparelho)."""
        if self.conta is None:
            return 0
        tokens = self._tokens()
        if not tokens:
            return 0
        url = FCM.format(projeto=urllib.parse.quote(self.conta.projeto, safe=""))
        aceitos, falhas = 0, []
        for token in tokens:
            cab = {"Authorization": f"Bearer {self._passe_google()}", "Content-Type": "application/json; UTF-8"}
            corpo = json.dumps(self._mensagem(token, tipo), ensure_ascii=False).encode("utf-8")
            status, resposta = self._chamar("POST", url, cab, corpo)
            if status == 200:
                aceitos += 1
                continue
            try:
                erro = json.loads(resposta.decode("utf-8")).get("error") or {}
            except (ValueError, AttributeError):
                erro = {}
            codigo = str(erro.get("status", "")) if isinstance(erro, dict) else ""
            detalhes = json.dumps(erro.get("details", []) if isinstance(erro, dict) else [])
            if status == 404 or "UNREGISTERED" in detalhes or codigo == "NOT_FOUND":
                self._esquecer(token)  # o app foi desinstalado ou o endereço venceu
                continue
            if status == 401:
                self._passe = ""  # passe vencido: a próxima rodada pega outro
            falhas.append(f"{status}{' ' + codigo if codigo else ''}")
        if falhas and not aceitos:
            raise AvisoErro(f"o Firebase recusou o aviso ({', '.join(falhas[:3])})")
        return aceitos

    def conversa_publicada(self, conversa: dict[str, Any]) -> None:
        """Chamado pela ponte logo depois de o bloco `conversa` ir para a nuvem. Nunca levanta erro."""
        if self.conta is None:
            return
        try:
            if self.situacao.aparelhos is None and self._relogio_s() >= self._proxima_consulta:
                self._proxima_consulta = self._relogio_s() + 300  # falhou (SQL não rodado?): tenta de 5 em 5 min
                self._tokens()  # uma consulta ao ligar: o /nuvem já mostra quantos celulares estão cadastrados
                self.situacao.erro = ""
            tipo = self.vigia.novidade(conversa)
            if tipo is None:
                return
            aceitos = self.enviar(tipo)
            if aceitos:
                self.situacao.enviados += aceitos
                self.situacao.ultimo = self._agora_iso()
            self.situacao.erro = ""
        except AvisoErro as e:
            self.situacao.erro = str(e)
            log.warning("nuvem: aviso no celular: %s", e)
        except Exception as e:  # noqa: BLE001 - o aviso nunca derruba a ponte
            self.situacao.erro = f"erro inesperado no aviso ({type(e).__name__})"
            log.warning("nuvem: aviso no celular: erro inesperado (%s)", type(e).__name__)

    def linha(self) -> str:
        """A linha do `/nuvem`."""
        if self.conta is None:
            return f"Aviso no celular: desligado ({self.motivo})"
        s = self.situacao
        celulares = "" if s.aparelhos is None else f" · celulares cadastrados: {s.aparelhos}"
        texto = (f"Aviso no celular: ligado{celulares} · enviados: {s.enviados}"
                 f"{' · último às ' + s.ultimo[11:16] if s.ultimo else ''}")
        if s.aparelhos == 0 and not s.erro:
            texto += ("\nNenhum celular cadastrado: abra o app no celular já logado e permita os avisos. Se continuar"
                      " em 0, o .apk foi montado sem o google-services.json (em APP/android/app).")
        if s.erro:
            texto += f"\n⚠️ Último erro do aviso: {s.erro}"
        return texto


__all__ = ["AvisoPush", "AvisoErro", "ContaServico", "Vigia", "ler_conta", "ler_conta_de_texto", "ENV_CONTA",
           "TITULO_RESPOSTA", "TITULO_OK", "CORPO_RESPOSTA", "CORPO_OK"]
