"""Caderno de metas (P-56, Fase 2, 02/12/2026). Fica em `07_SISTEMA_DADOS/metas.json` (escrito só pelo Python).

Dois jeitos de meta:
- **com alvo** (número + unidade, ex.: 12 livros, R$ 5.000): avança somando valores; pode corrigir com valor
  negativo, mas o total nunca fica abaixo de zero;
- **sem alvo** (feita ou não, ex.: "migrar para Ciência de Dados"): só conclui.
Prazo é opcional. Concluir e arquivar só mudam a situação e têm volta (reabrir); nada é apagado.

O progresso é SEMPRE a soma dos avanços guardados (nunca um contador à parte), em Decimal com 2 casas.
Cada criação, avanço e mudança guarda o número do pedido que a fez: refazer o mesmo pedido não repete nada.
Contas e porcentagens saem daqui (script), nunca da IA.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Optional

from app.utils.arquivos import gravar_atomico, ler_json, para_json

ATIVA, CONCLUIDA, ARQUIVADA = "ativa", "concluida", "arquivada"
SITUACOES = (ATIVA, CONCLUIDA, ARQUIVADA)
NOME_SITUACAO = {ATIVA: "ativa", CONCLUIDA: "concluída", ARQUIVADA: "arquivada"}
MAX_TITULO, MAX_UNIDADE, MAX_NOTA = 120, 20, 200
MAX_VALOR = Decimal("1000000000")  # um bilhão: acima disso é engano de digitação
CENTAVO = Decimal("0.01")


class MetaErro(Exception):
    """Pedido que não dá para fazer (frase em português, vai direto para o usuário)."""
    codigo = "meta"


def dec(v) -> Decimal:
    """Número guardado -> Decimal com 2 casas (o JSON guarda float; a conta é sempre em Decimal)."""
    try:
        return Decimal(str(v)).quantize(CENTAVO, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise MetaErro(f"Número inválido: {v!r}.") from None


def num_txt(v: Decimal | float | int) -> str:
    """1500.5 -> '1.500,50'; 12 -> '12'. Do jeito brasileiro."""
    d = dec(v)
    inteiro = d == d.to_integral_value()
    s = f"{abs(d):,.0f}" if inteiro else f"{abs(d):,.2f}"
    s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if d < 0 else "") + s


@dataclass(frozen=True)
class Avanco:
    quando: str
    valor: float
    nota: str
    req: str


@dataclass(frozen=True)
class Meta:
    id: int
    titulo: str
    alvo: Optional[float]
    unidade: str
    prazo: str          # AAAA-MM-DD ou ""
    situacao: str
    criada_em: str
    encerrada_em: str   # quando concluiu ou arquivou ("" se ativa)
    req: str            # pedido que criou
    avancos: tuple[Avanco, ...] = field(default_factory=tuple)
    mudancas: tuple[dict, ...] = field(default_factory=tuple)  # {quando, situacao, req}

    @property
    def progresso(self) -> Decimal:
        return sum((dec(a.valor) for a in self.avancos), Decimal("0.00"))

    @property
    def tem_alvo(self) -> bool:
        return self.alvo is not None

    @property
    def percentual(self) -> Optional[int]:
        """0 a 100 (arredondado para baixo; 100 só quando atingiu). Sem alvo: None."""
        if self.alvo is None:
            return None
        p = int(self.progresso * 100 / dec(self.alvo))
        return max(0, min(100, p))

    @property
    def atingida(self) -> bool:
        return self.alvo is not None and self.progresso >= dec(self.alvo)

    def dias_restantes(self, hoje: date) -> Optional[int]:
        return (date.fromisoformat(self.prazo) - hoje).days if self.prazo else None


def _meta(d: dict) -> Meta:
    return Meta(id=d["id"], titulo=d["titulo"], alvo=d.get("alvo"), unidade=d.get("unidade", ""),
                prazo=d.get("prazo", ""), situacao=d.get("situacao", ATIVA), criada_em=d["criada_em"],
                encerrada_em=d.get("encerrada_em", ""), req=d.get("req", ""),
                avancos=tuple(Avanco(**a) for a in d.get("avancos", [])),
                mudancas=tuple(d.get("mudancas", [])))


def _limpo(texto: str, maximo: int) -> str:
    return " ".join((texto or "").split())[:maximo]


class CadernoMetas:
    def __init__(self, pasta_estado: Path | str):
        self.arquivo = Path(pasta_estado) / "metas.json"
        self._trava = threading.Lock()

    # ------------------------------------------------------------ leitura
    def _ler(self) -> dict:
        if not self.arquivo.exists():
            return {"proximo_id": 1, "metas": []}
        dados = ler_json(self.arquivo)
        dados.setdefault("proximo_id", 1)
        dados.setdefault("metas", [])
        return dados

    def metas(self) -> list[Meta]:
        return [_meta(m) for m in self._ler()["metas"]]

    def meta(self, id_: int) -> Optional[Meta]:
        return next((m for m in self.metas() if m.id == id_), None)

    def criada_pelo_pedido(self, request_id: str) -> Optional[Meta]:
        return next((m for m in self.metas() if m.req == request_id), None)

    def ativas(self) -> list[Meta]:
        """Ativas, as de prazo mais perto primeiro (sem prazo no fim)."""
        return sorted((m for m in self.metas() if m.situacao == ATIVA),
                      key=lambda m: (m.prazo or "9999-99-99", m.id))

    # ------------------------------------------------------------ escrita
    def _gravar(self, dados: dict) -> None:
        gravar_atomico(self.arquivo, para_json(dados))

    @staticmethod
    def _achar(dados: dict, id_: int) -> dict:
        for m in dados["metas"]:
            if m["id"] == id_:
                return m
        raise MetaErro(f"Não achei a meta nº {id_}. Para ver as metas: /metas")

    def criar(self, titulo: str, alvo: Optional[Decimal | float], unidade: str, prazo: str,
              request_id: str, quando: datetime) -> Meta:
        titulo = _limpo(titulo, MAX_TITULO)
        if not titulo:
            raise MetaErro("A meta precisa de um nome.")
        alvo_d = None if alvo is None else dec(alvo)
        if alvo_d is not None and not (Decimal("0") < alvo_d <= MAX_VALOR):
            raise MetaErro("O alvo tem de ser um número maior que zero.")
        if prazo:
            try:
                date.fromisoformat(prazo)
            except ValueError:
                raise MetaErro("Prazo inválido (use dia/mês/ano).") from None
            if prazo < quando.date().isoformat():
                raise MetaErro("O prazo já passou. Escolha uma data de hoje em diante.")
        with self._trava:
            dados = self._ler()
            for m in dados["metas"]:
                if m.get("req") == request_id:  # refazer o mesmo pedido não cria outra
                    return _meta(m)
            nova = {"id": dados["proximo_id"], "titulo": titulo,
                    "alvo": None if alvo_d is None else float(alvo_d),
                    "unidade": _limpo(unidade, MAX_UNIDADE) if alvo_d is not None else "",
                    "prazo": prazo or "", "situacao": ATIVA, "criada_em": quando.isoformat(timespec="seconds"),
                    "encerrada_em": "", "req": request_id, "avancos": [], "mudancas": []}
            dados["metas"].append(nova)
            dados["proximo_id"] += 1
            self._gravar(dados)
            return _meta(nova)

    def avancar(self, id_: int, valor: Decimal | float, nota: str, request_id: str, quando: datetime) -> Meta:
        v = dec(valor)
        if v == 0:
            raise MetaErro("O avanço tem de ser diferente de zero.")
        if abs(v) > MAX_VALOR:
            raise MetaErro("Número grande demais para um avanço.")
        with self._trava:
            dados = self._ler()
            m = self._achar(dados, id_)
            if any(a["req"] == request_id for a in m["avancos"]):  # mesmo pedido de novo: não soma outra vez
                return _meta(m)
            meta = _meta(m)
            if meta.situacao != ATIVA:
                raise MetaErro(f"A meta nº {id_} está {NOME_SITUACAO[meta.situacao]}. Para mexer nela de novo: "
                               f"/meta {id_} reabrir")
            if not meta.tem_alvo:
                raise MetaErro(f"A meta nº {id_} não tem número para somar. Quando terminar: /meta {id_} feita")
            if meta.progresso + v < 0:
                raise MetaErro(f"Não dá para tirar {num_txt(-v)}: a meta só tem {num_txt(meta.progresso)}. "
                               "O total não fica abaixo de zero.")
            m["avancos"].append({"quando": quando.isoformat(timespec="seconds"), "valor": float(v),
                                 "nota": _limpo(nota, MAX_NOTA), "req": request_id})
            self._gravar(dados)
            return _meta(m)

    def mudar(self, id_: int, situacao: str, request_id: str, quando: datetime) -> Meta:
        """Concluir, arquivar ou reabrir (volta a ativa). Nada é apagado."""
        if situacao not in SITUACOES:
            raise MetaErro("Situação desconhecida.")
        with self._trava:
            dados = self._ler()
            m = self._achar(dados, id_)
            if any(x.get("req") == request_id for x in m.get("mudancas", [])):
                return _meta(m)
            atual = m.get("situacao", ATIVA)
            if atual == situacao:
                raise MetaErro(f"A meta nº {id_} já está {NOME_SITUACAO[situacao]}.")
            m["situacao"] = situacao
            m["encerrada_em"] = "" if situacao == ATIVA else quando.isoformat(timespec="seconds")
            m.setdefault("mudancas", []).append({"quando": quando.isoformat(timespec="seconds"),
                                                 "situacao": situacao, "req": request_id})
            self._gravar(dados)
            return _meta(m)


# ---------------------------------------------------------------- leitura de números e datas (português, estrita)
_RE_NUM = re.compile(r"^(?P<sinal>[+-])?\s*(?:R\$\s*)?(?P<num>\d{1,3}(?:\.\d{3})+|\d+)(?:,(?P<cent>\d{1,2}))?"
                     r"(?:\s*(?P<mil>mil))?$", re.I)


def ler_numero(texto: str) -> Decimal:
    """'1.500,50' -> 1500.50; '2 mil' -> 2000; 'R$ 300' -> 300; '+3', '-2'. Ambíguo ('1.5', '1,500') é recusado."""
    t = " ".join((texto or "").split())
    m = _RE_NUM.match(t)
    if not m:
        raise MetaErro(f"Não entendi o número \"{t}\". Exemplos: 3, 1.500, 2.000,50, 2 mil (centavos com vírgula).")
    v = Decimal(m.group("num").replace(".", ""))
    if m.group("cent"):
        v += Decimal(m.group("cent").ljust(2, "0")) / 100
    if m.group("mil"):
        v *= 1000
    if m.group("sinal") == "-":
        v = -v
    return v.quantize(CENTAVO)


_RE_DATA = re.compile(r"^(?:at[ée]\s+)?(?:(?P<d>\d{1,2})/(?P<m>\d{1,2})(?:/(?P<a>\d{2}|\d{4}))?|(?P<ano>\d{4}))$",
                      re.I)


def ler_prazo(texto: str, hoje: date) -> str:
    """'31/12/2026', '31/12' (este ano, ou o próximo se já passou), 'até 2027' (= 31/12/2027) -> AAAA-MM-DD."""
    t = " ".join((texto or "").split())
    m = _RE_DATA.match(t)
    if not m:
        raise MetaErro(f"Não entendi o prazo \"{t}\". Exemplos: até 31/12/2026, até 30/06, até 2027.")
    if m.group("ano"):
        return date(int(m.group("ano")), 12, 31).isoformat()
    ano = m.group("a")
    a = int(ano) + (2000 if ano and len(ano) == 2 else 0) if ano else hoje.year
    try:
        d = date(a, int(m.group("m")), int(m.group("d")))
    except ValueError:
        raise MetaErro(f"A data \"{t}\" não existe.") from None
    if not ano and d < hoje:
        d = date(a + 1, d.month, d.day)
    return d.isoformat()


def parece_prazo(texto: str) -> bool:
    return bool(_RE_DATA.match(" ".join((texto or "").split())))


def linha_meta(m: Meta, hoje: date) -> str:
    """Uma linha para o Telegram: '2. Ler livros: 3/12 livros (25%) · até 31/12 (faltam 29 dias)'."""
    partes = [f"{m.id}. {m.titulo}"]
    if m.tem_alvo:
        uni = f" {m.unidade}" if m.unidade else ""
        partes.append(f": {num_txt(m.progresso)}/{num_txt(m.alvo)}{uni} ({m.percentual}%)")
        if m.atingida and m.situacao == ATIVA:
            partes.append(" 🎯 atingida")
    if m.prazo:
        dr = m.dias_restantes(hoje)
        quando = f"{m.prazo[8:10]}/{m.prazo[5:7]}/{m.prazo[:4]}"
        if m.situacao != ATIVA:
            partes.append(f" · prazo {quando}")
        elif dr < 0:
            partes.append(f" · prazo {quando} (passou há {-dr} dia{'s' if dr < -1 else ''})")
        elif dr == 0:
            partes.append(" · prazo hoje")
        else:
            partes.append(f" · até {quando} (falta{'m' if dr > 1 else ''} {dr} dia{'s' if dr > 1 else ''})")
    if m.situacao != ATIVA:
        partes.append(f" · {NOME_SITUACAO[m.situacao]}")
    return "".join(partes)


__all__ = ["CadernoMetas", "Meta", "Avanco", "MetaErro", "ATIVA", "CONCLUIDA", "ARQUIVADA", "SITUACOES",
           "NOME_SITUACAO", "ler_numero", "ler_prazo", "parece_prazo", "linha_meta", "num_txt", "dec",
           "MAX_TITULO", "MAX_UNIDADE", "MAX_NOTA"]
