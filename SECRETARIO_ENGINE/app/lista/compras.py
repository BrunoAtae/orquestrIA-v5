"""Lista de compras (pedido da Renata, 30/11/2026): separada da lista de tarefas e mostrada por seção do mercado.

- Arquivo: `07_SISTEMA_DADOS/compras.json`, a mesma peça da lista do dia (`ListaDia`), sem data nem atraso.
- `secao(item)`: em que seção do mercado o item fica, por palavra conhecida (sem IA). Não conhecido = "Outros".
- `e_produto(item)`: o item COMEÇA com um produto conhecido ("2 litros de leite" sim; "ligar pro gás" não).
  É o que separa "anota pão e leite" (compras) de "anota pagar boleto" (tarefa) sem perguntar.
- `texto_compras`: a lista bonita para o Telegram, com emoji por seção e o que já foi para o carrinho hoje.
"""
from __future__ import annotations

from datetime import date

from app.lista.lista_dia import ListaDia, normalizar

# (emoji, nome da seção, palavras sem acento). A ordem é a do mercado e a da lista.
SECOES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("🥬", "Hortifrúti", (
        "alface", "rucula", "agriao", "couve", "espinafre", "repolho", "brocolis", "couve flor", "tomate", "cebola",
        "alho", "batata", "batata doce", "cenoura", "beterraba", "abobrinha", "abobora", "berinjela", "pepino",
        "pimentao", "chuchu", "mandioca", "aipim", "inhame", "quiabo", "vagem", "milho verde", "cheiro verde",
        "salsinha", "cebolinha", "coentro", "manjericao", "hortela", "gengibre", "limao", "laranja", "banana",
        "maca", "mamao", "melancia", "melao", "abacaxi", "manga", "uva", "morango", "pera", "kiwi", "abacate",
        "maracuja", "goiaba", "tangerina", "mexerica", "ponkan", "fruta", "frutas", "verdura", "verduras", "legumes",
        "salada", "cogumelo", "champignon")),
    ("🥩", "Carnes e peixes", (
        "carne", "carne moida", "patinho", "acem", "alcatra", "picanha", "contrafile", "costela", "musculo",
        "frango", "peito de frango", "coxa", "sobrecoxa", "asa", "file de frango", "linguica", "salsicha", "bacon",
        "porco", "lombo", "bisteca", "pernil", "peixe", "tilapia", "salmao", "sardinha fresca", "camarao", "file",
        "hamburguer", "almondega", "bife")),
    ("🧀", "Frios e laticínios", (
        "leite", "queijo", "mussarela", "muçarela", "parmesao", "requeijao", "iogurte", "manteiga", "margarina",
        "creme de leite", "nata", "presunto", "peito de peru", "mortadela", "salame", "ovo", "ovos", "coalhada",
        "ricota", "cream cheese", "danone", "petit suisse")),
    ("🥖", "Padaria", (
        "pao", "pao frances", "pao de forma", "pao de queijo", "bisnaguinha", "torrada", "bolo", "rosca", "croissant",
        "sonho", "baguete")),
    ("🍚", "Mercearia", (
        "arroz", "feijao", "macarrao", "massa", "lasanha", "farinha", "farinha de trigo", "farofa", "fuba",
        "acucar", "adocante", "sal", "oleo", "azeite", "vinagre", "cafe", "cha", "achocolatado", "nescau", "toddy",
        "leite condensado", "leite em po", "aveia", "granola", "cereal", "sucrilhos", "biscoito", "bolacha",
        "molho", "molho de tomate", "extrato de tomate", "ketchup", "maionese", "mostarda", "tempero", "caldo",
        "pimenta", "oregano", "canela", "fermento", "gelatina", "pipoca", "milho", "ervilha", "atum", "sardinha",
        "azeitona", "palmito", "chocolate", "bala", "doce", "geleia", "mel", "amendoim", "castanha", "pao de mel",
        "lentilha", "grao de bico", "tapioca", "polvilho", "maizena", "creme de amendoim", "salgadinho", "shoyu",
        "molho ingles", "paprica", "colorau", "cominho", "louro", "sazon", "caldo knorr", "miojo", "cuscuz",
        "leite de coco", "coco ralado", "batata palha", "torrada", "cha mate")),
    ("🥤", "Bebidas", (
        "agua", "agua com gas", "refrigerante", "coca", "guarana", "suco", "cerveja", "vinho", "energetico",
        "isotonico", "agua de coco", "cha gelado")),
    ("🧊", "Congelados", (
        "sorvete", "pizza", "gelo", "nuggets", "batata congelada", "polpa", "lasanha congelada", "pao de queijo congelado",
        "acai")),
    ("🧽", "Limpeza", (
        "detergente", "sabao", "sabao em po", "sabao liquido", "amaciante", "agua sanitaria", "candida", "alvejante",
        "desinfetante", "multiuso", "limpa vidro", "esponja", "bombril", "palha de aco", "pano", "pano de chao",
        "saco de lixo", "papel toalha", "guardanapo", "alcool", "lustra moveis", "vassoura", "rodo", "balde",
        "inseticida", "pregador", "filtro de cafe", "papel aluminio", "filme plastico", "luva", "veja", "ype")),
    ("🧴", "Higiene e farmácia", (
        "papel higienico", "sabonete", "shampoo", "xampu", "condicionador", "creme de cabelo", "pasta de dente",
        "creme dental", "escova de dente", "fio dental", "desodorante", "absorvente", "fralda", "lenco umedecido",
        "algodao", "cotonete", "hidratante", "protetor solar", "aparelho de barbear", "lamina", "remedio",
        "dipirona", "paracetamol", "curativo", "band aid", "soro", "vitamina", "enxaguante", "perfume")),
    ("🐾", "Pets", ("racao", "areia de gato", "petisco", "sache", "tapete higienico")),
)
OUTROS = ("📦", "Outros")

_QUANTIDADE = {"um", "uma", "dois", "duas", "tres", "meio", "meia", "de", "do", "da", "kg", "quilo", "quilos", "g",
               "gramas", "l", "litro", "litros", "ml", "pacote", "pacotes", "pct", "caixa", "caixas", "cx", "lata",
               "latas", "garrafa", "garrafas", "duzia", "duzias", "unidade", "unidades", "un", "maco", "macos", "pote",
               "potes", "saco", "sacos", "bandeja", "bandejas", "vidro", "vidros", "rolo", "rolos", "fardo", "fardos",
               "o", "a", "os", "as", "mais", "uns", "umas", "pouco", "pouca"}
# saco/rolo/vidro como quantidade só no começo ("2 sacos de arroz"); "saco de lixo" é produto (vem inteiro antes)


def _palavras(texto: str) -> list[str]:
    return [w for w in normalizar(texto).replace("-", " ").split() if w]


def _singular(w: str) -> list[str]:
    saida = [w]
    if w.endswith("oes") or w.endswith("aes"):
        saida.append(w[:-3] + "ao")
    if w.endswith("es") and len(w) > 4:
        saida.append(w[:-2])
    if w.endswith("s") and len(w) > 3:
        saida.append(w[:-1])
    return saida


_TODAS = sorted(((tuple(normalizar(p).split()), i) for i, (_e, _n, ps) in enumerate(SECOES) for p in ps),
                key=lambda x: -len(x[0]))  # "leite condensado" antes de "leite"


def _casa(palavras: list[str], inicio: int, chave: tuple[str, ...]) -> bool:
    if inicio + len(chave) > len(palavras):
        return False
    return all(c in _singular(palavras[inicio + k]) for k, c in enumerate(chave))


def _sem_quantidade(palavras: list[str]) -> list[str]:
    i = 0
    while i < len(palavras) and (palavras[i] in _QUANTIDADE or any(ch.isdigit() for ch in palavras[i])):
        # "saco de lixo": se a partir daqui já é um produto, para de cortar
        if any(_casa(palavras, i, chave) for chave, _ in _TODAS):
            break
        i += 1
    return palavras[i:]


def _secao_no_comeco(texto: str) -> int | None:
    palavras = _sem_quantidade(_palavras(texto))
    for chave, i in _TODAS:
        if _casa(palavras, 0, chave):
            return i
    return None


def e_produto(texto: str) -> bool:
    """O item começa com um produto conhecido (depois da quantidade)."""
    return _secao_no_comeco(texto) is not None


def secao(texto: str) -> tuple[str, str]:
    """(emoji, nome) da seção. Procura no começo; senão, em qualquer lugar; senão, Outros."""
    i = _secao_no_comeco(texto)
    if i is None:
        palavras = _palavras(texto)
        i = next((s for chave, s in _TODAS for k in range(len(palavras)) if _casa(palavras, k, chave)), None)
    return (SECOES[i][0], SECOES[i][1]) if i is not None else OUTROS


def texto_compras(lista: ListaDia, hoje: date) -> str:
    """A lista de compras como a Renata vê no Telegram: por seção do mercado, e o que já foi comprado hoje."""
    abertos = lista.abertos()
    comprados = lista.feitos_no_dia(hoje)
    if not abertos and not comprados:
        return ("🛒 A lista de compras está vazia.\n"
                "Para pôr: \"comprar leite e pão\" ou \"acabou o café\".")
    ordem = {nome: k for k, (_e, nome, _p) in enumerate(SECOES)}
    grupos: dict[tuple[str, str], list[str]] = {}
    for i in abertos:
        grupos.setdefault(secao(i.texto), []).append(i.texto)
    n = len(abertos)
    linhas = [f"🛒 Lista de compras · {n} {'item' if n == 1 else 'itens'}"]
    for (emoji, nome), textos in sorted(grupos.items(), key=lambda g: ordem.get(g[0][1], 99)):
        linhas.append("")
        linhas.append(f"{emoji} {nome}")
        linhas.extend(f"   ▫️ {t}" for t in sorted(textos, key=normalizar))
    if comprados:
        linhas.append("")
        linhas.append("🧺 No carrinho hoje")
        linhas.extend(f"   ✅ {i.texto}" for i in comprados)
    if abertos:
        linhas.append("")
        linhas.append("Comprou? Me diga \"comprei leite e pão\" (ou \"comprei tudo\").")
    return "\n".join(linhas)


__all__ = ["SECOES", "secao", "e_produto", "texto_compras"]
