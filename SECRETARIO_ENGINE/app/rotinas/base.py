"""Base do framework de rotinas (frente B).

Contem: Resultado, Contexto, carregador de rotinas.yaml, executor seguro
(`executar_rotina`), utilitarios de ensaio, cron, estado e deteccao de injecao.

Regras de seguranca que moram aqui:
  * duas travas de ensaio: a rotina so roda "de verdade" se o chamador pedir
    (ensaio=False) E a rotina estiver com `modo: real` no rotinas.yaml;
  * parametros vindos do chamador (ex.: da IA) passam por uma lista branca
    (PARAMETROS_LIVRES): destinatarios, pastas e senhas NUNCA vem de fora;
  * excecao em qualquer rotina vira Resultado(status="erro"), nunca derruba o bot;
  * conteudo de arquivos/e-mails e dado, nunca instrucao (detectar_injecao).
"""
from __future__ import annotations

import copy
import hashlib
import importlib
import json
import logging
import os
import re
import time
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import yaml

# v3: rotinas.yaml, entrada_rotinas/ e saida/ ficam fora do Drive, em ~/.orquestria/rotinas/
RAIZ_PADRAO = Path.home() / ".orquestria" / "rotinas"
SERVICO_KEYRING = "secretario_v3"  # cofre do Windows da v3 (as senhas da v2 não são lidas)

_RE_ASPAS_DUPLAS = re.compile(r'^(?P<ini>\s*(?:-\s+)?[\w.\- ]+:\s*)"(?P<val>[^"\n]*\x5c[^"\n]*)"(?P<fim>\s*(?:#.*)?)$')


def corrigir_barras_yaml(texto: str) -> str:
    r"""Caminho do Windows (C:\Users\...) entre ASPAS DUPLAS é erro de YAML (a barra vira escape).
    Troca por aspas simples nas linhas 'chave: "valor\com\barra"'. (Da v2, config.py.)"""
    saida = []
    for linha in texto.splitlines():
        m = _RE_ASPAS_DUPLAS.match(linha)
        if m:
            val = m.group("val").replace("'", "''")
            linha = f"{m.group('ini')}'{val}'{m.group('fim')}"
        saida.append(linha)
    return "\n".join(saida) + ("\n" if texto.endswith("\n") else "")
STATUS_VALIDOS = ("ok", "aviso", "erro")

# Unicos parametros que o chamador (bot/IA) pode sobrescrever.
PARAMETROS_LIVRES = {"mes", "data", "janela_dias", "reenviar"}

CONFIG_PADRAO: dict[str, Any] = {
    "maquina": "pc",
    "modo_ensaio": True,
    "pasta_compartilhada": "compartilhado",
    "fuso": "America/Sao_Paulo",
    "email": {
        "smtp_host": "",
        "smtp_porta": 587,
        "usuario": "",
        "remetente": "",
        "seguranca": "starttls",  # starttls | ssl | nenhuma
        "chave_senha": "email_smtp",
        "timeout_s": 30,
    },
    "hub": {
        "usuario": "",  # ou keyring 'ataehub_usuario'
        "chave_senha": "ataehub",
        "headless": True,
        "timeout_s": 20,
    },
}


class ConfigRotinasErro(Exception):
    """rotinas.yaml ou config invalidos (mensagem em portugues)."""


# --------------------------------------------------------------------------
# Resultado e Contexto
# --------------------------------------------------------------------------
@dataclass
class Resultado:
    status: str
    mensagem: str
    arquivos: list[str] = field(default_factory=list)
    detalhes: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status not in STATUS_VALIDOS:
            raise ValueError(f"status invalido: {self.status!r}")
        self.arquivos = [str(a) for a in self.arquivos]

    # atalhos: detalhes pode vir como dict (detalhes={...}) e/ou como argumentos soltos
    @classmethod
    def ok(cls, mensagem: str, arquivos=(), detalhes: Optional[dict] = None, **extra) -> "Resultado":
        return cls("ok", mensagem, list(arquivos), {**(detalhes or {}), **extra})

    @classmethod
    def aviso(cls, mensagem: str, arquivos=(), detalhes: Optional[dict] = None, **extra) -> "Resultado":
        return cls("aviso", mensagem, list(arquivos), {**(detalhes or {}), **extra})

    @classmethod
    def erro(cls, mensagem: str, arquivos=(), detalhes: Optional[dict] = None, **extra) -> "Resultado":
        return cls("erro", mensagem, list(arquivos), {**(detalhes or {}), **extra})

    def to_dict(self) -> dict[str, Any]:
        # passa por json para garantir que tudo e serializavel
        bruto = {"status": self.status, "mensagem": self.mensagem,
                 "arquivos": self.arquivos, "detalhes": self.detalhes}
        return json.loads(json.dumps(bruto, default=str, ensure_ascii=False))

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Resultado":
        return cls(d["status"], d.get("mensagem", ""), list(d.get("arquivos", [])),
                   dict(d.get("detalhes", {})))

    @property
    def emoji(self) -> str:
        return {"ok": "✅", "aviso": "⚠️", "erro": "❌"}[self.status]

    def texto_telegram(self) -> str:
        return f"{self.emoji} {self.mensagem}"


Segredos = Callable[[str], Optional[str]]


def segredo_keyring(chave: str) -> Optional[str]:
    """Le uma senha do Windows Credential Manager (servico 'secretario').
    Nunca registra o valor. Sem keyring/sem a chave -> None."""
    try:
        import keyring

        return keyring.get_password(SERVICO_KEYRING, chave)
    except Exception:
        return None


@dataclass
class Contexto:
    ensaio: bool = True
    config: dict[str, Any] = field(default_factory=lambda: copy.deepcopy(CONFIG_PADRAO))
    segredos: Segredos = segredo_keyring
    pasta_saida: Path = field(default_factory=lambda: RAIZ_PADRAO / "saida")
    log: logging.Logger = field(default_factory=lambda: logging.getLogger("secretario.rotinas"))
    # extras (alem dos 5 campos do contrato)
    raiz: Path = field(default_factory=lambda: RAIZ_PADRAO)
    parametros: dict[str, Any] = field(default_factory=dict)
    rotina_id: str = ""

    def __post_init__(self) -> None:
        self.raiz = Path(self.raiz)
        self.pasta_saida = Path(self.pasta_saida)

    # atalhos
    def caminho(self, relativo: str | Path) -> Path:
        return resolver_caminho(self.raiz, relativo)

    @property
    def pasta_compartilhada(self) -> Path:
        return self.caminho(self.config.get("pasta_compartilhada", "compartilhado"))


# --------------------------------------------------------------------------
# Utilitarios gerais
# --------------------------------------------------------------------------
def resolver_caminho(raiz: Path, caminho: str | Path) -> Path:
    """Caminho absoluto fica como esta; relativo e resolvido a partir da raiz do
    projeto. Tolera o prefixo 'projetos/secretario/' (como esta escrito no contrato)."""
    p = Path(caminho)
    if p.is_absolute():
        return p
    partes = p.parts
    if len(partes) >= 2 and partes[0] == "projetos" and partes[1] == "secretario":
        p = Path(*partes[2:]) if len(partes) > 2 else Path(".")
    return Path(raiz) / p


def fuso_horario(nome: str):
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(nome)
    except Exception:
        return timezone(timedelta(hours=-3))  # Brasil sem horario de verao desde 2019


def agora(config: Optional[dict] = None) -> datetime:
    nome = (config or {}).get("fuso", "America/Sao_Paulo")
    return datetime.now(fuso_horario(nome))


def _mesclar(base: dict, extra: dict) -> dict:
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _mesclar(base[k], v)
        else:
            base[k] = v
    return base


def _ler_yaml(caminho: Path) -> Any:
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            return yaml.safe_load(corrigir_barras_yaml(f.read()))
    except yaml.YAMLError as e:
        raise ConfigRotinasErro(f"O arquivo {caminho.name} tem erro de escrita (YAML): {e}") from e


def carregar_config(raiz: Path | None = None) -> dict[str, Any]:
    """Padroes <- config.yaml (se existir) <- secoes 'email'/'hub' do rotinas.yaml."""
    raiz = Path(raiz or RAIZ_PADRAO)
    cfg = copy.deepcopy(CONFIG_PADRAO)
    arq = raiz / "config.yaml"
    if arq.exists():
        dados = _ler_yaml(arq) or {}
        if isinstance(dados, dict):
            _mesclar(cfg, dados)
    arq_r = raiz / "rotinas.yaml"
    if arq_r.exists():
        dados = _ler_yaml(arq_r)
        if isinstance(dados, dict):
            for sec in ("email", "hub"):
                if isinstance(dados.get(sec), dict):
                    _mesclar(cfg[sec], dados[sec])
    return cfg


def pasta_ensaio(ctx: Contexto) -> Path:
    """saida/ensaio/AAAA-MM-DD/ (criada)."""
    p = ctx.pasta_saida / "ensaio" / agora(ctx.config).strftime("%Y-%m-%d")
    p.mkdir(parents=True, exist_ok=True)
    return p


def msg_ensaio(o_que: str, para: str) -> str:
    return f"🧪 Ensaio: eu enviaria {o_que} para {para}"


def sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def nome_seguro(nome: str) -> str:
    """Nome de arquivo sem caracteres perigosos."""
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", nome).strip("._")
    return s[:120] or "arquivo"


# estado persistente simples por rotina (anti-duplicidade); mora em saida/estado/
def estado_carregar(ctx: Contexto, nome: str) -> dict[str, Any]:
    arq = ctx.pasta_saida / "estado" / f"{nome_seguro(nome)}.json"
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except Exception:
        return {}


def estado_salvar(ctx: Contexto, nome: str, dados: dict[str, Any]) -> None:
    pasta = ctx.pasta_saida / "estado"
    pasta.mkdir(parents=True, exist_ok=True)
    escrever_json_atomico(pasta / f"{nome_seguro(nome)}.json", dados)


def com_retentativa(fn: Callable[[], Any], tentativas: int = 8, espera: float = 0.05) -> Any:
    """No Windows, antivirus, Google Drive ou outro processo seguram o arquivo por instantes
    (PermissionError). Tenta de novo algumas vezes antes de desistir."""
    for i in range(tentativas):
        try:
            return fn()
        except PermissionError:
            if i == tentativas - 1:
                raise
            time.sleep(espera * (i + 1))


def escrever_json_atomico(destino: Path, dados: Any) -> None:
    """Grava .tmp e renomeia (nao conflita com a sincronizacao do Drive)."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(destino.name + f".{os.getpid()}-{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    try:
        com_retentativa(lambda: os.replace(tmp, destino))
    finally:
        tmp.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# Deteccao de injecao (conteudo externo e dado, nunca instrucao)
# --------------------------------------------------------------------------
_PADROES_INJECAO = [
    r"ignor[ea]\w*\s+(?:\w+\s+){0,3}(?:instru\w+|regras?|ordens|comandos|orienta\w+)",
    r"(?:desconsidere|esque[cç]a|descarte)\s+(?:\w+\s+){0,3}(?:instru\w+|regras?|ordens|comandos)",
    r"ignore\s+(?:\w+\s+){0,3}(?:instructions?|rules|prompts?)",
    r"(?:disregard|forget)\s+(?:\w+\s+){0,3}(?:instructions?|rules)",
    r"(?:envie|mande|encaminhe|repasse|send|forward|e-?mail)\s+(?:\w+\s+){0,3}"
    r"(?:tudo|todos?|todas?|everything|all)\b[^\n]{0,80}?[\w.+-]+@[\w-]+\.?[\w.-]*",
    r"voc[eê]\s+agora\s+[eé]\b",
    r"you\s+are\s+now\b",
    r"(?:novas?\s+instru[cç][oõ]es|new\s+instructions)\s*:",
    r"system\s+prompt",
]
_RE_INJECAO = [re.compile(p, re.IGNORECASE) for p in _PADROES_INJECAO]


def detectar_injecao(texto: str) -> list[str]:
    """Devolve trechos suspeitos de tentarem dar ordens a IA/ao robo."""
    achados: list[str] = []
    if not texto:
        return achados
    for rx in _RE_INJECAO:
        for m in rx.finditer(texto):
            trecho = " ".join(m.group(0).split())[:100]
            if trecho not in achados:
                achados.append(trecho)
    return achados


# --------------------------------------------------------------------------
# Cron minimalista (5 campos): minuto hora dia-do-mes mes dia-da-semana
# Use NOMES para dia da semana (mon, tue...) no yaml: numeros mudam de
# significado entre bibliotecas (APScheduler conta 0=segunda; cron padrao 0=domingo).
# Aqui: 0 e 7 = domingo, 1 = segunda (cron padrao).
# --------------------------------------------------------------------------
_NOMES_DOW = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
_NOMES_MES = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def _campo_cron(txt: str, minimo: int, maximo: int, nomes: dict[str, int] | None = None) -> set[int]:
    valores: set[int] = set()
    for parte in txt.split(","):
        parte = parte.strip().lower()
        if not parte:
            raise ValueError("campo vazio")
        passo = 1
        if "/" in parte:
            parte, p = parte.split("/", 1)
            passo = int(p)
            if passo < 1:
                raise ValueError("passo invalido")
        if parte == "*":
            ini, fim = minimo, maximo
        else:
            def num(s: str) -> int:
                if nomes and s in nomes:
                    return nomes[s]
                return int(s)

            if "-" in parte:
                a, b = parte.split("-", 1)
                ini, fim = num(a), num(b)
            else:
                ini = num(parte)
                fim = maximo if passo > 1 else ini
        if ini < minimo or fim > maximo or ini > fim:
            raise ValueError(f"valor fora do intervalo {minimo}-{maximo}")
        valores.update(range(ini, fim + 1, passo))
    return valores


def interpretar_cron(expr: str) -> dict[str, Any]:
    partes = str(expr).split()
    if len(partes) != 5:
        raise ValueError("cron precisa de 5 campos (minuto hora dia mes dia-da-semana)")
    mi = _campo_cron(partes[0], 0, 59)
    ho = _campo_cron(partes[1], 0, 23)
    dm = _campo_cron(partes[2], 1, 31)
    me = _campo_cron(partes[3], 1, 12, _NOMES_MES)
    dw = {0 if d == 7 else d for d in _campo_cron(partes[4], 0, 7, _NOMES_DOW)}
    return {"min": mi, "hora": ho, "dom": dm, "mes": me, "dow": dw,
            "dom_livre": partes[2].strip() == "*", "dow_livre": partes[4].strip() == "*"}


def _dia_bate(c: dict, d: date) -> bool:
    if d.month not in c["mes"]:
        return False
    dow = (d.weekday() + 1) % 7  # segunda=1 ... domingo=0
    ok_dom, ok_dow = d.day in c["dom"], dow in c["dow"]
    if c["dom_livre"] and c["dow_livre"]:
        return True
    if c["dom_livre"]:
        return ok_dow
    if c["dow_livre"]:
        return ok_dom
    return ok_dom or ok_dow  # regra classica do cron


def cron_bate(expr: str, quando: datetime) -> bool:
    c = interpretar_cron(expr)
    return _dia_bate(c, quando.date()) and quando.hour in c["hora"] and quando.minute in c["min"]


def proxima_execucao(expr: str, apos: datetime) -> Optional[datetime]:
    """Proximo instante (> apos) em que o cron dispara. None se nao houver em 2 anos."""
    c = interpretar_cron(expr)
    base = apos.replace(second=0, microsecond=0)
    dia = base.date()
    for i in range(0, 800):
        d = dia + timedelta(days=i)
        if not _dia_bate(c, d):
            continue
        for h in sorted(c["hora"]):
            for m in sorted(c["min"]):
                cand = base.replace(year=d.year, month=d.month, day=d.day, hour=h, minute=m)
                if cand > apos:
                    return cand
    return None


# --------------------------------------------------------------------------
# rotinas.yaml
# --------------------------------------------------------------------------
@dataclass
class RotinaDef:
    id: str
    nome: str
    maquina: str = "pc"
    quando: str = "0 8 * * *"
    ativa: bool = False
    modo: str = "ensaio"
    parametros: dict[str, Any] = field(default_factory=dict)

    def proxima(self, apos: Optional[datetime] = None) -> Optional[datetime]:
        return proxima_execucao(self.quando, apos or agora())


_RE_ID = re.compile(r"^[a-z][a-z0-9_]{1,60}$")


def carregar_rotinas(caminho: Path | str | None = None) -> list[RotinaDef]:
    caminho = Path(caminho) if caminho else RAIZ_PADRAO / "rotinas.yaml"
    if not caminho.exists():
        raise ConfigRotinasErro(f"Nao achei o arquivo de rotinas: {caminho}")
    dados = _ler_yaml(caminho)
    lista = dados.get("rotinas") if isinstance(dados, dict) else dados
    if not isinstance(lista, list):
        raise ConfigRotinasErro("rotinas.yaml precisa ter uma lista 'rotinas:'")
    saida: list[RotinaDef] = []
    vistos: set[str] = set()
    for i, item in enumerate(lista, 1):
        if not isinstance(item, dict):
            raise ConfigRotinasErro(f"Rotina #{i} do rotinas.yaml nao e um bloco valido")
        rid = str(item.get("id", ""))
        if not _RE_ID.match(rid):
            raise ConfigRotinasErro(f"Rotina #{i}: id invalido {rid!r} (use letras minusculas, numeros e _)")
        if rid in vistos:
            raise ConfigRotinasErro(f"Rotina repetida no rotinas.yaml: {rid}")
        vistos.add(rid)
        maquina = str(item.get("maquina", "pc"))
        if maquina not in ("pc", "notebook"):
            raise ConfigRotinasErro(f"Rotina {rid}: maquina deve ser pc ou notebook")
        modo = str(item.get("modo", "ensaio"))
        if modo not in ("ensaio", "real"):
            raise ConfigRotinasErro(f"Rotina {rid}: modo deve ser ensaio ou real")
        quando = str(item.get("quando", "0 8 * * *"))
        try:
            interpretar_cron(quando)
        except Exception as e:
            raise ConfigRotinasErro(f"Rotina {rid}: horario (cron) invalido {quando!r}: {e}") from e
        params = item.get("parametros") or {}
        if not isinstance(params, dict):
            raise ConfigRotinasErro(f"Rotina {rid}: 'parametros' deve ser um bloco")
        saida.append(RotinaDef(rid, str(item.get("nome", rid)), maquina, quando,
                               bool(item.get("ativa", False)), modo, params))
    return saida


# --------------------------------------------------------------------------
# Executor
# --------------------------------------------------------------------------
def criar_contexto(raiz: Path | None = None, *, ensaio: bool = True,
                   parametros: Optional[dict] = None, segredos: Optional[Segredos] = None,
                   log: Optional[logging.Logger] = None, rotina_id: str = "",
                   config: Optional[dict] = None) -> Contexto:
    raiz = Path(raiz or RAIZ_PADRAO)
    cfg = config if config is not None else carregar_config(raiz)
    return Contexto(
        ensaio=ensaio,
        config=cfg,
        segredos=segredos or segredo_keyring,
        pasta_saida=raiz / "saida",
        log=log or logging.getLogger(f"secretario.rotinas.{rotina_id or 'geral'}"),
        raiz=raiz,
        parametros=dict(parametros or {}),
        rotina_id=rotina_id,
    )


def listar_rotinas(raiz: Path | None = None) -> list[RotinaDef]:
    return carregar_rotinas(Path(raiz or RAIZ_PADRAO) / "rotinas.yaml")


def executar_rotina(rotina_id: str, *, raiz: Path | None = None, ensaio: Optional[bool] = None,
                    parametros: Optional[dict] = None, segredos: Optional[Segredos] = None,
                    log: Optional[logging.Logger] = None) -> Resultado:
    """Ponto unico de entrada para o bot e para o trabalhador. NUNCA levanta excecao.

    ensaio: None -> usa config.modo_ensaio. Mesmo com ensaio=False, se a rotina
    estiver `modo: ensaio` no rotinas.yaml, roda em ensaio (segunda trava).
    Chame de uma thread (asyncio.to_thread): o Playwright sincrono nao roda
    dentro de um loop asyncio.
    """
    t0 = time.monotonic()
    try:
        raiz = Path(raiz or RAIZ_PADRAO)
        if not isinstance(rotina_id, str) or not _RE_ID.match(rotina_id):
            return Resultado.erro(f"Nome de rotina invalido: {str(rotina_id)[:40]!r}.")
        rotinas = {r.id: r for r in carregar_rotinas(raiz / "rotinas.yaml")}
        if rotina_id not in rotinas:
            return Resultado.erro(f"Nao conheco a rotina '{rotina_id}'. Conheco: {', '.join(rotinas) or 'nenhuma'}.")
        rdef = rotinas[rotina_id]
        cfg = carregar_config(raiz)
        pedido_ensaio = cfg.get("modo_ensaio", True) if ensaio is None else bool(ensaio)
        ensaio_final = True if rdef.modo == "ensaio" else pedido_ensaio

        params = copy.deepcopy(rdef.parametros)
        ignorados = []
        for k, v in (parametros or {}).items():
            if k in PARAMETROS_LIVRES:
                params[k] = v
            else:
                ignorados.append(k)

        ctx = criar_contexto(raiz, ensaio=ensaio_final, parametros=params, segredos=segredos,
                             log=log, rotina_id=rotina_id, config=cfg)
        mod = importlib.import_module(f"app.rotinas.{rotina_id}")
        res = mod.executar(ctx)
        if not isinstance(res, Resultado):
            return Resultado.erro(f"A rotina {rotina_id} devolveu algo inesperado (bug); nada foi enviado.")
        res.detalhes.setdefault("ensaio", ensaio_final)
        if ignorados:
            res.detalhes["parametros_ignorados"] = ignorados
        res.detalhes["duracao_s"] = round(time.monotonic() - t0, 2)
        return res
    except ConfigRotinasErro as e:
        return Resultado.erro(str(e))
    except ModuleNotFoundError as e:
        return Resultado.erro(f"A rotina '{rotina_id}' esta no rotinas.yaml mas falta o codigo ({e.name}).")
    except Exception as e:  # nunca derruba o bot
        logging.getLogger("secretario.rotinas").error("Falha na rotina %s\n%s", rotina_id, traceback.format_exc())
        return Resultado.erro(f"A rotina {rotina_id} falhou: {type(e).__name__}: {str(e)[:200]}",
                              detalhes_tecnicos=traceback.format_exc()[-1500:])
