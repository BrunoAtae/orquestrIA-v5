"""Leitor de notificação de banco (P-56, Fase 3, finanças pessoais, 02/12/2026). Sem IA: regra fixa.

O celular (o .apk, quando existir) manda a notificação de um app de banco; daqui sai só o que importa:
sentido (saída/entrada), tipo (compra, pix...), valor em centavos, loja ou pessoa, banco e categoria.
O texto cru NUNCA é guardado. Sequências de 4 dígitos ou mais (final de cartão, conta) saem da loja.

Ignorado de propósito (devolve None): app que não é de banco; fatura, limite, código, token, senha;
compra negada ou recusada; Pix ou pagamento agendado (ainda não aconteceu); texto sem valor em R$.

LIMITE HONESTO: os formatos abaixo são os jeitos comuns de os bancos escreverem ("Compra de R$ X aprovada em
LOJA", "Você recebeu um Pix de R$ X de FULANO"), escritos SEM notificações reais do usuário. Quando chegarem
exemplos reais, eles viram testes e as regras se ajustam. Notificação também falha (celular desligado, app
fechado): conferir uma vez por mês com o extrato (pendência do P-56).
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

# app (pacote do Android) -> nome do banco. Lista fechada: o resto é descartado.
BANCOS: dict[str, str] = {
    "com.nu.production": "Nubank",
    "com.itau": "Itaú",
    "com.itau.iti": "iti",
    "com.bradesco": "Bradesco",
    "br.com.bb.android": "Banco do Brasil",
    "br.com.gabba.Caixa": "Caixa",
    "com.santander.app": "Santander",
    "br.com.intermedium": "Inter",
    "com.c6bank.app": "C6 Bank",
    "com.picpay": "PicPay",
    "com.mercadopago.wallet": "Mercado Pago",
    "br.com.original.bank": "Original",
    "com.btg.pactual.banking": "BTG",
    "br.com.sicredi.app": "Sicredi",
    "br.com.sicoob.app": "Sicoob",
}

SAIDA, ENTRADA = "saida", "entrada"

_RE_VALOR = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})\b")
_IGNORAR = re.compile(r"\b(fatura|limite|c[oó]digo|token|senha|negad[ao]|recusad[ao]|n[aã]o aprovad[ao]|"
                      r"agendad[ao]|programad[ao]|cancelad[ao]|boleto gerado|vence\b|vencimento)", re.I)
# (tipo, sentido, regra). A primeira que casar vale.
_TIPOS: tuple[tuple[str, str, re.Pattern], ...] = (
    ("estorno", ENTRADA, re.compile(r"\b(estorno|estornad[ao]|reembolso|devolu[cç][aã]o)", re.I)),
    ("pix", ENTRADA, re.compile(r"\b(recebeu|recebid[ao]).{0,30}\bpix\b|\bpix\b.{0,30}\b(recebid[ao]|recebeu)", re.I)),
    ("pix", SAIDA, re.compile(r"\bpix\b.{0,30}\b(enviad[ao]|realizad[ao]|feito|pago)|\b(enviou|fez|pagou)\b.{0,30}\bpix\b",
                              re.I)),
    ("transferencia", ENTRADA, re.compile(r"\b(recebeu|recebid[ao]).{0,40}\b(transfer|ted|doc)\b|"
                                          r"\b(transfer[eê]ncia|ted|doc)\b.{0,30}\brecebid[ao]", re.I)),
    ("transferencia", SAIDA, re.compile(r"\b(transfer[eê]ncia|ted|doc)\b.{0,30}\b(enviad[ao]|realizad[ao])", re.I)),
    ("deposito", ENTRADA, re.compile(r"\b(dep[oó]sito|cr[eé]dito em conta|sal[aá]rio)", re.I)),
    ("saque", SAIDA, re.compile(r"\bsaque\b", re.I)),
    ("compra", SAIDA, re.compile(r"\bcompra\b", re.I)),
    ("pagamento", SAIDA, re.compile(r"\b(pagamento|pagou|d[eé]bito autom[aá]tico)", re.I)),
)
# Onde a loja (ou a pessoa) termina.
_FIM = (r"(?=\s+(?:no|com o|para o|pelo)\s+cart|\s+cart[aã]o|\s+em\s+\d{1,2}/\d{1,2}|\s+[àa]s?\s+\d{1,2}[:h]|"
        r"\s+(?:foi|est[aá]|aprovad[ao])\b|\s+via\b|[.;!]|,|\s+-\s|$)")
_RE_LOJA = re.compile(r"^\s*(?:\S+\s+){0,2}?(?:em|no|na)\s+(.+?)" + _FIM, re.I)
_RE_PESSOA = re.compile(r"^\s*(?:\S+\s+){0,2}?(?:para|pra|de|do|da)\s+(.+?)" + _FIM, re.I)
_RE_LOJA_ANTES = re.compile(r"\b(?:em|no|na)\s+(.+?)\s*:?\s*R\$", re.I)
_RE_DIGITOS = re.compile(r"\d[\d.\-/ ]{2,}\d")


@dataclass(frozen=True)
class Lancamento:
    sentido: str          # saida | entrada
    tipo: str             # compra, pix, transferencia, estorno, deposito, saque, pagamento
    centavos: int
    loja: str             # loja ou pessoa; '' = não deu para saber
    banco: str
    categoria: str


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()


def centavos_de(texto: str) -> Optional[int]:
    """'R$ 1.234,56' -> 123456. Só o primeiro valor do texto."""
    m = _RE_VALOR.search(texto)
    if not m:
        return None
    return int(m.group(1).replace(".", "")) * 100 + int(m.group(2))


def limpar_loja(loja: str) -> str:
    """Tira números longos (cartão, conta), espaços sobrando e pontuação nas pontas; até 60 letras."""
    loja = _RE_DIGITOS.sub(" ", loja)
    loja = " ".join(loja.split()).strip(" .,:;-*")
    return loja[:60]


# Categoria por regra fixa (palavra no nome da loja, sem acento). A primeira que casar vale.
CATEGORIAS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Alimentação", ("ifood", "rappi", "restaurante", "lanchonete", "padaria", "pizzaria", "burger", "mcdonald",
                     "bk ", "habib", "subway", "cafe", "acai", "sorvete", "churrasc", "bar ", "boteco", "pastel")),
    ("Mercado", ("mercado", "supermerc", "atacad", "assai", "carrefour", "pao de acucar", "extra ", "dia ",
                 "hortifruti", "sacolao", "acougue", "oxxo", "minuto pa")),
    ("Transporte", ("uber", "99 ", "99app", "99pop", "cabify", "metro", "sptrans", "bilhete", "estaciona",
                    "pedagio", "sem parar", "veloe", "conectcar")),
    ("Combustível", ("posto", "shell", "ipiranga", "petrobras", "br mania", "ale combust", "combust")),
    ("Saúde", ("farmacia", "drogaria", "drogasil", "raia", "pague menos", "panvel", "hospital", "clinica",
               "laborat", "dentist", "otica")),
    ("Assinaturas", ("netflix", "spotify", "amazon prime", "prime video", "disney", "hbo", "max ", "globoplay",
                     "youtube", "apple.com", "google", "deezer", "claude", "anthropic", "openai", "chatgpt")),
    ("Compras", ("amazon", "mercadolivre", "mercado livre", "shopee", "magalu", "magazine", "americanas",
                 "aliexpress", "shein", "casas bahia", "renner", "riachuelo", "c&a", "centauro", "decathlon")),
    ("Casa", ("enel", "sabesp", "comgas", "vivo", "claro", "tim ", "oi ", "net ", "aluguel", "condominio",
              "leroy", "telhanorte")),
    ("Lazer", ("cinema", "cinemark", "ingresso", "steam", "playstation", "xbox", "nintendo", "riot", "show",
               "teatro")),
)


def categoria_de(loja: str, sentido: str, tipo: str) -> str:
    if sentido == ENTRADA:
        return "Entradas"
    alvo = f" {_sem_acento(loja)} "
    for nome, palavras in CATEGORIAS:
        if any(p in alvo for p in palavras):
            return nome
    if tipo in ("pix", "transferencia"):
        return "Pix e transferências"
    if tipo == "saque":
        return "Saque"
    return "Outros"


def ler_notificacao(pacote: str, titulo: str, texto: str) -> Optional[Lancamento]:
    """Notificação de banco -> Lancamento. None = não é de banco, não é lançamento ou não entendi."""
    banco = BANCOS.get((pacote or "").strip())
    if banco is None:
        return None
    junto = " ".join(f"{titulo or ''}. {texto or ''}".split())
    if _IGNORAR.search(junto):
        return None
    valor = _RE_VALOR.search(junto)
    if valor is None:
        return None
    centavos = int(valor.group(1).replace(".", "")) * 100 + int(valor.group(2))
    if centavos <= 0:
        return None
    for tipo, sentido, regra in _TIPOS:
        if regra.search(junto):
            break
    else:
        return None
    depois = junto[valor.end():]
    loja = ""
    if tipo in ("pix", "transferencia", "deposito"):
        m = _RE_PESSOA.search(depois)
        loja = m.group(1) if m else ""
    else:
        m = _RE_LOJA.search(depois)
        if m:
            loja = m.group(1)
        else:  # "Compra aprovada em LOJA: R$ 10,00"
            m = _RE_LOJA_ANTES.search(junto[:valor.end()]) or _RE_PESSOA.search(depois)  # "pagou R$ 15 para Ana"
            loja = m.group(1) if m else ""
    loja = limpar_loja(loja)
    return Lancamento(sentido=sentido, tipo=tipo, centavos=centavos, loja=loja, banco=banco,
                      categoria=categoria_de(loja, sentido, tipo))


class NotificacaoBanco(BaseModel):
    """O que o celular manda (pela porta ou pela caixa de entrada do Supabase): a notificação como chegou.
    O texto é lido no PC e NÃO é guardado."""
    model_config = ConfigDict(extra="forbid")
    pacote: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9_.]+$")
    titulo: str = Field(default="", max_length=200)
    texto: str = Field(default="", max_length=1000)
    postado_em: int = Field(gt=1_500_000_000_000, lt=4_000_000_000_000)  # milissegundos, hora em que o banco avisou


def marca_notificacao(n: NotificacaoBanco) -> str:
    """Identifica a notificação sem guardar o texto: a mesma chegando de novo não vira outro gasto."""
    bruto = "\x1f".join((n.pacote, n.titulo, n.texto, str(n.postado_em)))
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:24]


def payload_do_lancamento(n: NotificacaoBanco, fuso) -> Optional[dict]:
    """Notificação -> payload do pedido `financas_lancar` (com a marca e a hora do aviso). None = descartar."""
    lido = ler_notificacao(n.pacote, n.titulo, n.texto)
    if lido is None:
        return None
    quando = datetime.fromtimestamp(n.postado_em / 1000, tz=fuso)
    return {"sentido": lido.sentido, "tipo": lido.tipo, "centavos": lido.centavos, "loja": lido.loja,
            "banco": lido.banco, "categoria": lido.categoria, "origem": "notificacao", "marca": marca_notificacao(n),
            "quando": quando.isoformat(timespec="seconds")}


def reais(centavos: int) -> str:
    """123456 -> 'R$ 1.234,56'."""
    sinal = "-" if centavos < 0 else ""
    c = abs(centavos)
    inteiro = f"{c // 100:,}".replace(",", ".")
    return f"{sinal}R$ {inteiro},{c % 100:02d}"


__all__ = ["BANCOS", "SAIDA", "ENTRADA", "Lancamento", "ler_notificacao", "categoria_de", "centavos_de",
           "limpar_loja", "reais", "NotificacaoBanco", "marca_notificacao", "payload_do_lancamento"]
