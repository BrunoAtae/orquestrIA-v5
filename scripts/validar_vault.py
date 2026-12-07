#!/usr/bin/env python3
# Valida o Vault do OrquestrIA v3 (entregável E3 da Fase 1).
# Só biblioteca padrão. Uso:
#   validar_vault.py [CAMINHO_DO_VAULT] [--json ARQUIVO]
# Código de saída: 0 sem ERRO; 1 com ERRO.

import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path

VAULT_PADRAO = "C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3"

# Pastas fixas da seção 4 do documento (as dinâmicas [projeto] e [ano] não entram).
PASTAS_OBRIGATORIAS = [
    "00_SISTEMA",
    "01_MEMORIA",
    "01_MEMORIA/HISTORICO",
    "02_PROJETOS",
    "03_TAREFAS",
    "03_TAREFAS/CONCLUIDAS",
    "04_OPERACOES",
    "04_OPERACOES/EMAILS",
    "04_OPERACOES/AGENDA",
    "04_OPERACOES/LEMBRETES",
    "04_OPERACOES/CHECKLISTS",
    "05_EXECUCOES",
    "06_CONHECIMENTO",
    "06_CONHECIMENTO/EMPRESA",
    "06_CONHECIMENTO/TECNOLOGIA",
    "06_CONHECIMENTO/REFERENCIAS",
    "07_SISTEMA_DADOS",
    "07_SISTEMA_DADOS/requests",
    "07_SISTEMA_DADOS/queue",
    "07_SISTEMA_DADOS/queue/pending",
    "07_SISTEMA_DADOS/queue/running",
    "07_SISTEMA_DADOS/queue/failed",
    "07_SISTEMA_DADOS/approvals",
    "07_SISTEMA_DADOS/locks",
    "08_TEMPLATES",
    "09_ARQUIVO",
]

CAMPOS_OBRIGATORIOS = ["id", "tipo", "status", "atualizado", "origem", "tags"]
TIPOS_VALIDOS = {"sistema", "indice", "memoria", "projeto", "tarefa", "decisao",
                 "execucao", "conhecimento", "template", "arquivo"}
STATUS_VALIDOS = {"ativo", "rascunho", "arquivado"}
PASTA_DADOS = "07_SISTEMA_DADOS"

IGNORAR_PREFIXOS_LINK = ("http://", "https://", "mailto:")
RE_ESQUEMA = re.compile(r"[A-Za-z][A-Za-z0-9+.\-]*:")
RE_CHAVE = re.compile(r"^([A-Za-z_][\w-]*)\s*:(.*)$")
RE_DATA = re.compile(r"\d{4}-\d{2}-\d{2}")
RE_LINK = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
RE_WIKILINK = re.compile(r"\[\[([^\[\]]+)\]\]")
RE_TITULO = re.compile(r'^(\S+)\s+["\'(].*$')

MAX_ERROS_TELA = 8
MAX_AVISOS_TELA = 2
TAM_LINHA_TELA = 160


def novo_achado(regra, arquivo, mensagem, linha=None):
    return {"regra": regra, "arquivo": arquivo, "linha": linha, "mensagem": mensagem}


def _sem_aspas(texto):
    t = texto.strip()
    if len(t) >= 2 and t[0] in "\"'" and t[-1] == t[0]:
        return t[1:-1]
    return t


def _valor(bruto):
    """Converte o valor de um campo: lista [a, b], texto entre aspas ou texto simples."""
    t = bruto.strip()
    if t.startswith("["):
        fim = t.find("]")
        if fim == -1:
            return t
        return [_sem_aspas(x) for x in t[1:fim].split(",") if x.strip()]
    if t[:1] in ("'", '"'):
        fim = t.find(t[0], 1)
        return t[1:fim] if fim > 0 else t[1:]
    return re.sub(r"\s+#.*$", "", t).strip()  # remove comentário "# ..."


def ler_frontmatter(linhas):
    """Devolve (campos, indice_da_linha_de_fechamento). campos é None se não houver bloco fechado."""
    if not linhas or linhas[0].strip() != "---":
        return None, 0
    fim = next((i for i in range(1, len(linhas)) if linhas[i].strip() == "---"), None)
    if fim is None:
        return None, 0
    campos = {}
    lista_atual = None
    for linha in linhas[1:fim]:
        if not linha.strip() or linha.lstrip().startswith("#"):
            continue
        # item de lista em bloco ("- valor") logo abaixo de uma chave sem valor
        if linha.lstrip().startswith("- ") and lista_atual is not None:
            if campos[lista_atual] is None:
                campos[lista_atual] = []
            campos[lista_atual].append(_sem_aspas(linha.lstrip()[2:]))
            continue
        m = RE_CHAVE.match(linha)
        if not m:
            continue
        chave, bruto = m.group(1), m.group(2)
        if bruto.strip() == "" or bruto.strip().startswith("#"):
            campos[chave] = None
            lista_atual = chave
        else:
            campos[chave] = _valor(bruto)
            lista_atual = None
    return campos, fim


def _data_valida(texto):
    if not RE_DATA.fullmatch(texto):
        return False
    try:
        dt.datetime.strptime(texto, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def checar_campos(campos, rel, erros, ids):
    """Confere os 6 campos e os valores de tipo, status, atualizado e id. Devolve True se os 6 existem."""
    presentes = True
    for campo in CAMPOS_OBRIGATORIOS:
        if campo not in campos:
            presentes = False
            erros.append(novo_achado("frontmatter", rel, f"campo '{campo}' ausente"))
        elif campos[campo] is None or campos[campo] == "":
            erros.append(novo_achado("frontmatter", rel, f"campo '{campo}' sem valor"))

    tags = campos.get("tags")
    if tags is not None and not isinstance(tags, list):
        erros.append(novo_achado("frontmatter", rel, "tags deve ser lista, ex.: []"))

    for campo in ("id", "tipo", "status", "atualizado"):
        if isinstance(campos.get(campo), list):
            erros.append(novo_achado("frontmatter", rel, f"'{campo}' deve ser texto, não lista"))

    tipo = campos.get("tipo")
    if isinstance(tipo, str) and tipo and tipo not in TIPOS_VALIDOS:
        erros.append(novo_achado("frontmatter", rel, f"tipo '{tipo}' fora da lista do contrato"))

    status = campos.get("status")
    if isinstance(status, str) and status and status not in STATUS_VALIDOS:
        erros.append(novo_achado("frontmatter", rel, f"status '{status}' fora da lista do contrato"))

    atualizado = campos.get("atualizado")
    if isinstance(atualizado, str) and atualizado and not _data_valida(atualizado):
        erros.append(novo_achado("frontmatter", rel, f"atualizado '{atualizado}' fora do formato AAAA-MM-DD"))

    id_ = campos.get("id")
    if isinstance(id_, str) and id_:
        if id_ in ids:
            erros.append(novo_achado("id", rel, f"id '{id_}' repetido (também em {ids[id_]})"))
        else:
            ids[id_] = rel
    return presentes


def _alvo_link(bruto):
    """Caminho de um link Markdown relativo; None para http, mailto, âncora pura ou outro esquema."""
    alvo = bruto.strip()
    if alvo.startswith("<") and alvo.endswith(">"):
        alvo = alvo[1:-1]
    m = RE_TITULO.match(alvo)  # tira o título: [x](arq.md "titulo")
    if m:
        alvo = m.group(1)
    if not alvo or alvo.startswith("#"):
        return None
    if alvo.lower().startswith(IGNORAR_PREFIXOS_LINK) or RE_ESQUEMA.match(alvo):
        return None
    alvo = urllib.parse.unquote(alvo.split("#", 1)[0])
    return alvo or None


def _alvo_wiki(bruto):
    """Nome do wikilink como o Obsidian resolve: sem |alias, sem #seção, sem .md."""
    t = bruto.split("|", 1)[0].split("#", 1)[0].strip().replace("\\", "/").strip("/")
    if t.lower().endswith(".md"):
        t = t[:-3]
    return t


def _resolve_wiki(alvo, sem_ext, nomes):
    a = alvo.lower()
    if "/" in a:
        return a in sem_ext or any(r.endswith("/" + a) for r in sem_ext)
    return a in nomes


def _existe(caminho):
    try:
        return caminho.exists()
    except OSError:
        return False


def _stats_zeradas():
    return {"pastas_ok": 0, "pastas_total": len(PASTAS_OBRIGATORIAS), "md": 0,
            "md_com_6_campos": 0, "links": 0, "wikilinks": 0, "json": 0}


def validar(vault):
    """Roda todas as checagens. Devolve (erros, avisos, estatisticas)."""
    erros, avisos, stats = [], [], _stats_zeradas()

    if not vault.is_dir():
        erros.append(novo_achado("vault", str(vault), "pasta do Vault não existe"))
        return erros, avisos, stats

    # 1. Pastas obrigatórias
    for pasta in PASTAS_OBRIGATORIAS:
        if (vault / pasta).is_dir():
            stats["pastas_ok"] += 1
        else:
            erros.append(novo_achado("pasta", pasta, "pasta obrigatória ausente (seção 4)"))

    # Arquivos .md; pastas ocultas (.obsidian, .trash, .git) ficam de fora
    arquivos = []
    for raiz, dirs, nomes in os.walk(vault):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for nome in nomes:
            if nome.lower().endswith(".md"):
                arquivos.append(Path(raiz) / nome)
    arquivos.sort()
    rel_de = {p: p.relative_to(vault).as_posix() for p in arquivos}

    # Índice para resolver wikilinks: caminho sem .md (minúsculo) e só o nome
    sem_ext = {rel_de[p][:-3].lower() for p in arquivos}
    nomes = {r.rsplit("/", 1)[-1] for r in sem_ext}

    ids = {}
    for p in arquivos:
        rel = rel_de[p]
        stats["md"] += 1
        try:
            linhas = p.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeDecodeError) as e:
            erros.append(novo_achado("leitura", rel, f"não lê como UTF-8: {e}"))
            continue

        # 2. Frontmatter
        campos, fim = ler_frontmatter(linhas)
        inicio_corpo = 0
        if campos is None:
            erros.append(novo_achado("frontmatter", rel, "sem frontmatter YAML fechado (--- no topo)", 1))
        else:
            inicio_corpo = fim + 1
            if checar_campos(campos, rel, erros, ids):
                stats["md_com_6_campos"] += 1

        # 3. Links Markdown relativos e wikilinks (fora de blocos de código)
        dentro_cerca = False
        for n in range(inicio_corpo, len(linhas)):
            linha = linhas[n]
            if linha.lstrip().startswith(("```", "~~~")):
                dentro_cerca = not dentro_cerca
                continue
            if dentro_cerca:
                continue
            for m in RE_LINK.finditer(linha):
                alvo = _alvo_link(m.group(1))
                if alvo is None:
                    continue
                stats["links"] += 1
                base = vault if alvo.startswith("/") else p.parent
                if not _existe(base / alvo.lstrip("/")):
                    erros.append(novo_achado("link", rel, f"link quebrado: {alvo}", n + 1))
            for m in RE_WIKILINK.finditer(linha):
                alvo = _alvo_wiki(m.group(1))
                if not alvo:
                    continue  # ex.: [[#secao]] aponta só para a própria nota
                stats["wikilinks"] += 1
                if not _resolve_wiki(alvo, sem_ext, nomes):
                    avisos.append(novo_achado("wikilink", rel, f"[[{alvo}]] não resolve para nenhum .md", n + 1))

    # 4. JSON de estado em 07_SISTEMA_DADOS
    pasta_dados = vault / PASTA_DADOS
    if pasta_dados.is_dir():
        for p in sorted(pasta_dados.rglob("*.json")):
            stats["json"] += 1
            rel = p.relative_to(vault).as_posix()
            try:
                json.loads(p.read_text(encoding="utf-8-sig"))
            except (OSError, UnicodeDecodeError, ValueError) as e:
                erros.append(novo_achado("json", rel, f"JSON inválido: {e}"))

    return erros, avisos, stats


def _formatar(achado):
    loc = f"{achado['arquivo']}:{achado['linha']}" if achado["linha"] else achado["arquivo"]
    texto = f"[{achado['regra']}] {loc} - {achado['mensagem']}"
    return texto if len(texto) <= TAM_LINHA_TELA else texto[:TAM_LINHA_TELA - 3] + "..."


def emitir(vault, stats, erros, avisos):
    """Resumo de até 15 linhas."""
    resultado = "FALHOU" if erros else "OK"
    linhas = [
        f"Vault: {vault}",
        f"Pastas {stats['pastas_ok']}/{stats['pastas_total']} | .md {stats['md']} "
        f"(6 campos ok: {stats['md_com_6_campos']}) | links {stats['links']} | "
        f"wikilinks {stats['wikilinks']} | JSON {stats['json']}",
        f"ERROS {len(erros)} | AVISOS {len(avisos)} | RESULTADO {resultado}",
    ]
    for e in erros[:MAX_ERROS_TELA]:
        linhas.append("  ERRO " + _formatar(e))
    if len(erros) > MAX_ERROS_TELA:
        linhas.append(f"  ... mais {len(erros) - MAX_ERROS_TELA} erro(s); use --json")
    for a in avisos[:MAX_AVISOS_TELA]:
        linhas.append("  AVISO " + _formatar(a))
    if len(avisos) > MAX_AVISOS_TELA:
        linhas.append(f"  ... mais {len(avisos) - MAX_AVISOS_TELA} aviso(s); use --json")
    print("\n".join(linhas[:15]))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

    ap = argparse.ArgumentParser(description="Valida o Vault do OrquestrIA v3.")
    ap.add_argument("vault", nargs="?", default=VAULT_PADRAO, help="caminho do Vault")
    ap.add_argument("--json", dest="arq_json", help="grava a lista completa de erros e avisos neste arquivo")
    args = ap.parse_args()

    vault = Path(args.vault)
    erros, avisos, stats = validar(vault)
    emitir(vault, stats, erros, avisos)

    if args.arq_json:
        dados = {
            "vault": str(vault),
            "resumo": dict(stats, erros=len(erros), avisos=len(avisos)),
            "erros": erros,
            "avisos": avisos,
        }
        try:
            Path(args.arq_json).write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as e:
            print(f"Não consegui gravar {args.arq_json}: {e}", file=sys.stderr)
            return 1

    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
