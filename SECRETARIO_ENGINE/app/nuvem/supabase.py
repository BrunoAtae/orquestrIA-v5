"""Cliente mínimo do Supabase (P-56): só as 3 coisas que a ponte faz, pela API REST.

Dois jeitos de entrar (03/12/2026):
- **Login (o certo):** o PC entra como VOCÊ, com o e-mail e a senha da sua conta (`SUPABASE_EMAIL`, `SUPABASE_SENHA`)
  e a chave PÚBLICA (`SUPABASE_CHAVE_PUBLICA`, a mesma do app). As regras (RLS) valem também para o PC: ele só
  enxerga e muda o que é seu. O "passe" (token) fica só na memória e é renovado sozinho; se o Supabase recusar o
  passe (401), o PC entra de novo uma vez. Regras do banco em `nuvem/004_login_do_pc.sql`.
- **Chave secreta (antigo):** `SUPABASE_SECRET_KEY` ignora o RLS e enxerga os dados de TODAS as contas. Continua
  funcionando só para a passagem, com aviso no `/nuvem`; inseguro quando houver outros usuários.

Senha, chave e passes nunca vão para log, mensagem ou erro. É sempre o PC que chama a nuvem; a nuvem nunca chama o PC.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

TEMPO_S = 10
RENOVAR_ANTES_S = 60     # renova o passe quando faltar menos que isto para vencer
ESPERA_RECUSA_S = 600    # senha recusada, muitas tentativas ou conta errada: espera 10 min antes de tentar de novo
DICA_004 = "rodou o nuvem/004_login_do_pc.sql no Supabase?"


class NuvemErro(Exception):
    """Erro já sem segredo, com uma frase curta."""


# (método, url, cabeçalhos, corpo) -> (status, corpo). Nos testes, entra um falso.
Transporte = Callable[[str, str, dict[str, str], Optional[bytes]], tuple[int, bytes]]


def _http(metodo: str, url: str, cabecalhos: dict[str, str], corpo: Optional[bytes]) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cabecalhos)
    try:
        with urllib.request.urlopen(req, timeout=TEMPO_S) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class Supabase:
    def __init__(self, url: str, chave: str, transporte: Optional[Transporte] = None, *, email: str = "",
                 senha: str = "", dono: str = "", agora: Callable[[], float] = time.time,
                 login: Optional[bool] = None):
        """`login` True = entra com e-mail e senha, e `chave` é a PÚBLICA; False = modo antigo (chave secreta).
        Sem dizer, é login quando há e-mail ou senha. `dono` (o supabase_dono da configuração) é conferido contra
        a conta do login."""
        url = (url or "").strip().rstrip("/")
        if not (url.startswith("https://") and url.endswith(".supabase.co")):
            raise NuvemErro("SUPABASE_URL deve ser https://<projeto>.supabase.co")
        chave = (chave or "").strip()
        self.login = bool(email or senha) if login is None else login
        if self.login:
            if not (chave or email or senha):
                raise NuvemErro("falta no .env: SUPABASE_CHAVE_PUBLICA, SUPABASE_EMAIL e SUPABASE_SENHA")
            if not chave:
                raise NuvemErro("falta a SUPABASE_CHAVE_PUBLICA no .env (a chave pública, a mesma do app)")
            if chave.startswith("sb_secret_"):
                raise NuvemErro("a SUPABASE_CHAVE_PUBLICA no .env é a chave SECRETA: ponha a pública "
                                "(sb_publishable_...)")
            if not email:
                raise NuvemErro("falta o SUPABASE_EMAIL no .env (o e-mail da sua conta no Supabase)")
            if not senha:
                raise NuvemErro("falta a SUPABASE_SENHA no .env (a senha da sua conta no Supabase)")
        elif not chave:
            raise NuvemErro("falta a SUPABASE_SECRET_KEY no .env")
        self.url = url
        self.base = url + "/rest/v1"
        self._chave = chave
        self._email = email.strip()
        self._senha = senha
        self._dono_esperado = (dono or "").strip().lower()
        self._http = transporte or _http
        self._agora = agora
        self._acesso = ""          # passe do login (JWT), só na memória
        self._renovar = ""         # passe para renovar, só na memória
        self._expira = 0.0
        self.uid = ""              # o id da conta que entrou (vazio no modo antigo)
        self._parado_ate = 0.0     # freio depois de uma recusa
        self._parado_motivo = ""
        self._trava = threading.Lock()

    @property
    def inseguro(self) -> bool:
        """True no modo antigo: a chave secreta enxerga os dados de todas as contas."""
        return not self.login

    # ------------------------------------------------------------ segredos fora das mensagens
    def _limpar(self, texto: str) -> str:
        for segredo in (self._chave, self._senha, self._acesso, self._renovar, self._email):
            if segredo:
                texto = texto.replace(segredo, "***")
        return texto

    # ------------------------------------------------------------ login
    def _auth(self, tipo: str, corpo: dict[str, str]) -> None:
        cab = {"apikey": self._chave, "Content-Type": "application/json", "Accept": "application/json"}
        try:
            status, resposta = self._http("POST", f"{self.url}/auth/v1/token?grant_type={tipo}", cab,
                                          json.dumps(corpo).encode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise NuvemErro(f"não consegui chegar no Supabase ({type(e).__name__})") from None
        # o corpo da resposta do login NUNCA entra no erro: pode trazer passe ou eco do que foi enviado
        if status == 429:
            self._frear("o Supabase pediu para esperar (muitas tentativas de entrar)")
        if status in (400, 401, 403, 422):
            if tipo == "password":
                self._frear("o Supabase recusou o e-mail ou a senha do .env (SUPABASE_EMAIL / SUPABASE_SENHA)")
            raise NuvemErro("o passe do login venceu")  # renovação recusada: quem chamou entra de novo
        if status >= 300:
            raise NuvemErro(f"o login no Supabase respondeu {status}")
        try:
            j = json.loads(resposta.decode("utf-8"))
            acesso, renovar, uid = j["access_token"], j["refresh_token"], str(j["user"]["id"]).lower()
            if not (isinstance(acesso, str) and isinstance(renovar, str) and acesso and renovar and uid):
                raise ValueError
            # pelo relógio do PC (expires_in), não pelo do servidor: PC adiantado renovaria a cada chamada
            expira = self._agora() + float(j.get("expires_in") or 3600)
        except Exception:  # noqa: BLE001 - qualquer resposta torta vira uma frase sem conteúdo
            raise NuvemErro("o login no Supabase devolveu uma resposta que não entendi") from None
        if self._dono_esperado and uid != self._dono_esperado:
            self._acesso = self._renovar = ""  # nem guarda o passe: a conta errada não chega a mexer em nada
            self._frear("a conta do SUPABASE_EMAIL não é a do supabase_dono da configuração")
        self._acesso, self._renovar, self._expira, self.uid = acesso, renovar, expira, uid

    def _frear(self, motivo: str) -> None:
        self._parado_ate = self._agora() + ESPERA_RECUSA_S
        self._parado_motivo = motivo
        raise NuvemErro(f"{motivo}; tento de novo em {ESPERA_RECUSA_S // 60} min")

    def _entrar(self) -> None:
        if self._agora() < self._parado_ate:
            raise NuvemErro(f"{self._parado_motivo}; esperando para tentar de novo")
        self._acesso = self._renovar = ""
        self._auth("password", {"email": self._email, "password": self._senha})

    def _passe(self) -> str:
        """O passe válido: entra se não tem, renova perto de vencer, entra de novo se a renovação for recusada."""
        with self._trava:
            if not self._acesso:
                self._entrar()
            elif self._expira - self._agora() < RENOVAR_ANTES_S:
                try:
                    self._auth("refresh_token", {"refresh_token": self._renovar})
                except NuvemErro:
                    if self._agora() < self._parado_ate:
                        raise
                    self._entrar()
            return self._acesso

    # ------------------------------------------------------------ REST
    def _pedir(self, metodo: str, caminho: str, corpo: Any = None, prefer: str = "", _de_novo: bool = True) -> Any:
        passe = self._passe() if self.login else self._chave
        cab = {"apikey": self._chave, "Authorization": f"Bearer {passe}", "Accept": "application/json"}
        dados = None
        if corpo is not None:
            cab["Content-Type"] = "application/json"
            dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        if prefer:
            cab["Prefer"] = prefer
        try:
            status, resposta = self._http(metodo, self.base + caminho, cab, dados)
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise NuvemErro(f"não consegui chegar no Supabase ({type(e).__name__})") from None
        if status == 401 and self.login:
            with self._trava:
                self._acesso = ""  # passe recusado: entra de novo (uma vez só) e repete
            if _de_novo:
                return self._pedir(metodo, caminho, corpo, prefer, _de_novo=False)
            self._frear("o Supabase recusou o passe logo depois de entrar (confira a SUPABASE_CHAVE_PUBLICA e o "
                        "SUPABASE_URL do .env)")
        if status >= 300:
            texto = self._limpar(resposta[:200].decode("utf-8", "replace"))
            dica = f" ({DICA_004})" if self.login and status in (401, 403) else ""
            raise NuvemErro(f"o Supabase respondeu {status}{dica}: {texto}")
        if not resposta:
            return None
        try:
            return json.loads(resposta.decode("utf-8"))
        except ValueError:
            raise NuvemErro("o Supabase devolveu uma resposta que não entendi") from None

    def _conferir_dono(self, dono: str) -> None:
        """No login, o PC só mexe nos dados da conta que entrou (o banco também recusa; isto avisa antes)."""
        if not self.login:
            return
        self._passe()  # garante o login: só então se sabe quem entrou
        if (dono or "").lower() != self.uid:
            raise NuvemErro("pedido para um dono que não é a conta do login: recusado")

    def pendentes(self, dono: str, limite: int = 50) -> list[dict[str, Any]]:
        """Itens da caixa de entrada do dono ainda não processados, do mais velho para o mais novo."""
        self._conferir_dono(dono)
        q = urllib.parse.urlencode({"select": "id,tipo,dados,criado_em", "dono": f"eq.{dono}",
                                    "processado_em": "is.null", "order": "id.asc", "limit": str(limite)})
        return self._pedir("GET", f"/caixa_entrada?{q}") or []

    def marcar(self, dono: str, id_: int, quando_iso: str, resultado: str) -> None:
        """Marca como processado e APAGA o conteúdo (o texto da notificação não fica na nuvem).
        Filtra pelo id E pelo dono; se nada mudou (regra do banco faltando), avisa em vez de passar calado."""
        self._conferir_dono(dono)
        q = urllib.parse.urlencode({"id": f"eq.{int(id_)}", "dono": f"eq.{dono}", "select": "id"})
        r = self._pedir("PATCH", f"/caixa_entrada?{q}",
                        {"processado_em": quando_iso, "resultado": resultado[:200], "dados": {}},
                        prefer="return=representation")
        if not r:
            raise NuvemErro(f"o Supabase não deixou marcar o item {int(id_)} como processado ({DICA_004})")

    def publicar(self, dono: str, chave: str, dados: Any, quando_iso: str) -> None:
        """Grava (ou troca) um bloco do painel que o celular lê. Só para o próprio dono."""
        self._conferir_dono(dono)
        self._pedir("POST", "/painel?on_conflict=dono,chave",
                    [{"dono": dono, "chave": chave, "dados": dados, "atualizado_em": quando_iso}],
                    prefer="resolution=merge-duplicates,return=minimal")


__all__ = ["Supabase", "NuvemErro", "Transporte"]
