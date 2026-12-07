"""Migra a Biblioteca v2 e a memoria do Claude para o Vault da v3.

So copia. Nunca sobrescreve arquivo existente no destino e nunca altera a origem.
Mapa: contrato.md (secao "Mapa da migracao") do pedido 2026-11-24_orquestria-v3-fase1.

Uso, a partir da raiz do projeto:
    .venv/Scripts/python.exe OrquestrIA-v3/scripts/migrar_biblioteca_v2.py --simular
    .venv/Scripts/python.exe OrquestrIA-v3/scripts/migrar_biblioteca_v2.py
    .venv/Scripts/python.exe OrquestrIA-v3/scripts/migrar_biblioteca_v2.py --destino "C:/outro/Vault"
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
import re
import unicodedata
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ORIGEM_BIBLIOTECA = Path("C:/Users/SeuUsuario/Meu Drive/Biblioteca")
ORIGEM_MEMORIA = Path(
    "C:/Users/SeuUsuario/.claude/projects/C--Users-SeuUsuario-Desktop-orquestra-mvp-OrquestrIA-v2/memory"
)
DESTINO_PADRAO = Path("C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3")
PEDIDO = Path(
    "C:/Users/SeuUsuario/Desktop/orquestra-mvp/OrquestrIA-v2/entregas/2026-11-24_orquestria-v3-fase1"
)
CSV_SAIDA = PEDIDO / "dados" / "migracao.csv"

# Estrutura da secao 4 do documento (arquitetura_secretario_executivo.md) mais as pastas que o mapa usa.
PASTAS = [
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
    "05_EXECUCOES/2026",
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
    ".obsidian",
]

TIPO_POR_DESTINO = {
    "01_MEMORIA": "memoria",
    "05_EXECUCOES": "execucao",
    "06_CONHECIMENTO": "conhecimento",
    "09_ARQUIVO": "arquivo",
}


class ErroMigracao(Exception):
    """Condicao que impede a migracao (vira BLOQUEADO)."""


@dataclass
class Item:
    origem: Path
    rel: str  # caminho relativo ao Vault, com /
    raw: bytes
    sha: str
    tamanho: int
    destino: Path = None  # type: ignore[assignment]
    tipo: str | None = None
    id_: str | None = None
    id_existente: str | None = None
    texto: str = ""
    enc: str = "utf-8"
    bom: bool = False
    dados: bytes = b""
    acao: str = ""
    extras: dict = field(default_factory=dict)


def montar_mapa() -> list[tuple[Path, str]]:
    """Lista (origem, destino relativo ao Vault) conforme o mapa do contrato."""
    b = ORIGEM_BIBLIOTECA
    mapa: list[tuple[Path, str]] = []

    for sub in ("comum", "vitale", "brisa"):
        for f in sorted((b / "conhecimento" / sub).iterdir()):
            if f.is_file():
                mapa.append((f, f"06_CONHECIMENTO/EMPRESA/{sub}/{f.name}"))
    mapa.append((b / "conhecimento" / "LEIA-ME.md", "06_CONHECIMENTO/EMPRESA/LEIA-ME-v2.md"))

    for f in sorted((b / "pedidos").glob("*.md")):
        mapa.append((f, f"05_EXECUCOES/2026/{f.name}"))
    mapa.append((b / "registro" / "execucoes.md", "05_EXECUCOES/registro-v2.md"))

    for d in sorted((b / "registro").glob("backup-*")):
        if d.is_dir():
            for f in sorted(d.iterdir()):
                if f.is_file():
                    mapa.append((f, f"09_ARQUIVO/registro-backups-v2/{d.name}/{f.name}"))

    mapa.append((b / "secretario" / "memoria" / "perfil.md", "01_MEMORIA/PERFIL.md"))
    mapa.append((b / "secretario" / "como-eu-falo.md", "01_MEMORIA/COMO_EU_FALO.md"))
    for f in sorted((b / "secretario" / "maquinas").iterdir()):
        if f.is_file():
            mapa.append((f, f"09_ARQUIVO/vigia-v2/{f.name}"))

    mapa.append((b / "00-Início.md", "09_ARQUIVO/00-Inicio-v2.md"))
    for nome in ("app.json", "appearance.json", "core-plugins.json"):
        mapa.append((b / ".obsidian" / nome, f".obsidian/{nome}"))

    for f in sorted(ORIGEM_MEMORIA.glob("*.md")):
        mapa.append((f, f"01_MEMORIA/HISTORICO/claude-memoria-v2/{f.name}"))
    return mapa


def slug(nome: str) -> str:
    """Nome sem extensao, sem acento, em minusculas (usado no id)."""
    base = Path(nome).stem
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", base) if not unicodedata.combining(c)
    )
    return re.sub(r"[^a-z0-9_-]+", "-", sem_acento.lower()).strip("-")


def decodificar(raw: bytes) -> tuple[str, str, bool]:
    """Devolve (texto sem BOM, encoding usado, tinha BOM)."""
    try:
        texto = raw.decode("utf-8")
        enc = "utf-8"
    except UnicodeDecodeError:
        texto = raw.decode("latin-1")
        enc = "latin-1"
    bom = texto.startswith("\ufeff")
    if bom:
        texto = texto[1:]
    return texto, enc, bom


def analisar(texto: str) -> tuple[list[str], int | None, dict[str, str]]:
    """Devolve (linhas, indice da linha '---' de fechamento ou None, valores do frontmatter)."""
    linhas = texto.splitlines(keepends=True)
    if not linhas or linhas[0].rstrip("\r\n") != "---":
        return linhas, None, {}
    for i in range(1, len(linhas)):
        if linhas[i].rstrip("\r\n") == "---":
            valores: dict[str, str] = {}
            for ln in linhas[1:i]:
                m = re.match(r"^([A-Za-z_][\w-]*)\s*:(.*)$", ln.rstrip("\r\n"))
                if m and m.group(1) not in valores:
                    valores[m.group(1)] = m.group(2).strip()
            return linhas, i, valores
    raise ErroMigracao("frontmatter sem fechamento '---'")


def montar(texto: str, campos: list[tuple[str, str]]) -> str:
    """Acrescenta so os campos que faltam. Nao altera campos existentes nem o corpo."""
    linhas, fim, valores = analisar(texto)
    faltam = [(k, v) for k, v in campos if k not in valores]
    if not faltam:
        return texto
    nl = "\r\n" if "\r\n" in texto else "\n"
    novas = [f"{k}: {v}{nl}" for k, v in faltam]
    if fim is None:
        bloco = ["---" + nl, *novas, "---" + nl, nl]
        return "".join(bloco) + texto
    return "".join(linhas[:fim] + novas + linhas[fim:])


def sha256_de(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def _dentro(caminho: Path, pasta: Path) -> bool:
    try:
        caminho.resolve().relative_to(pasta.resolve())
        return True
    except ValueError:
        return False


def planejar(mapa: list[tuple[Path, str]], destino: Path) -> list[Item]:
    itens: list[Item] = []
    vistos: set[str] = set()

    # Passo 1: ler origem, calcular sha256 e analisar frontmatter.
    for origem, rel in mapa:
        if not origem.is_file():
            raise ErroMigracao(f"origem ausente: {origem}")
        if rel in vistos:
            raise ErroMigracao(f"destino duplicado no mapa: {rel}")
        vistos.add(rel)
        raw = origem.read_bytes()
        it = Item(origem=origem, rel=rel, raw=raw, sha=sha256_de(raw), tamanho=len(raw))
        it.destino = destino / rel
        if origem.suffix.lower() == ".md":
            top = rel.split("/")[0]
            if top not in TIPO_POR_DESTINO:
                raise ErroMigracao(f"tipo nao definido para destino {rel}")
            it.tipo = TIPO_POR_DESTINO[top]
            it.texto, it.enc, it.bom = decodificar(raw)
            try:
                _, _, valores = analisar(it.texto)
            except ErroMigracao as e:
                raise ErroMigracao(f"{origem}: {e}") from e
            it.id_existente = valores.get("id") or None
        itens.append(it)

    # Passo 2: ids. Formula do contrato; colisao no mesmo lote desambigua com a pasta-pai.
    mds = [it for it in itens if it.tipo is not None]
    for it in mds:
        if it.id_existente is None:
            it.id_ = f"{it.tipo}-{slug(Path(it.rel).name)}"
        else:
            it.id_ = it.id_existente
    contagem = Counter(it.id_ for it in mds)
    for it in mds:
        if it.id_existente is None and contagem[it.id_] > 1:
            pai = slug(Path(it.rel).parent.name)
            it.id_ = f"{it.tipo}-{pai}-{slug(Path(it.rel).name)}"
            it.extras["desambiguado"] = True
    contagem = Counter(it.id_ for it in mds)
    repetidos = [k for k, v in contagem.items() if v > 1]
    if repetidos:
        raise ErroMigracao(f"ids repetidos mesmo apos desambiguacao: {repetidos}")

    # Passo 3: conteudo a gravar e acao.
    for it in itens:
        if it.tipo is None:
            it.dados = it.raw
        else:
            origem_txt = (
                "biblioteca-v2/" + it.origem.relative_to(ORIGEM_BIBLIOTECA).as_posix()
                if _dentro(it.origem, ORIGEM_BIBLIOTECA)
                else "memoria-claude-v2/" + it.origem.name
            )
            atualizado = datetime.fromtimestamp(it.origem.stat().st_mtime).strftime("%Y-%m-%d")
            campos = [
                ("id", it.id_ or ""),
                ("tipo", it.tipo),
                ("status", "ativo"),
                ("atualizado", atualizado),
                ("origem", f'"{origem_txt}"'),
                ("tags", "[]"),
            ]
            novo = montar(it.texto, campos)
            if it.bom:
                novo = "\ufeff" + novo
            it.dados = novo.encode(it.enc)
        if it.destino.is_dir():
            it.acao = "conflito"
        elif it.destino.exists():
            atual = it.destino.read_bytes()
            it.acao = "igual" if atual in (it.dados, it.raw) else "conflito"
        else:
            it.acao = "copiar"
    return itens


def gravar_seguro(caminho: Path, dados: bytes, sobrescrever: bool = False) -> None:
    """Grava em arquivo temporario e troca com os.replace. Nao sobrescreve se sobrescrever=False."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_name(f".{caminho.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(dados)
            f.flush()
            os.fsync(f.fileno())
        if not sobrescrever and caminho.exists():
            raise ErroMigracao(f"apareceu durante a gravacao, nao sobrescrevo: {caminho}")
        os.replace(tmp, caminho)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def escrever_csv(itens: list[Item]) -> None:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["origem", "destino", "bytes", "sha256_origem", "acao"])
    for it in itens:
        w.writerow([str(it.origem), str(it.destino), it.tamanho, it.sha, it.acao])
    gravar_seguro(CSV_SAIDA, buf.getvalue().encode("utf-8"), sobrescrever=True)


def imprimir_resumo(itens: list[Item], simular: bool) -> None:
    por_pasta: dict[str, Counter] = defaultdict(Counter)
    for it in itens:
        por_pasta[it.rel.split("/")[0]][it.acao] += 1
    rotulo = "a copiar" if simular else "copiado"
    print("")
    print("Resumo por pasta de destino:")
    tot = Counter()
    for top in sorted(por_pasta):
        c = por_pasta[top]
        n_copia = c["copiar"] + c["copiado"]
        tot["copia"] += n_copia
        tot["igual"] += c["igual"]
        tot["conflito"] += c["conflito"]
        print(f"  {top:<20} {rotulo}={n_copia}  igual={c['igual']}  conflito={c['conflito']}")
    print(
        f"TOTAL: {rotulo}={tot['copia']}  igual={tot['igual']}  conflito={tot['conflito']}"
        f"  (origem do mapa: {len(itens)} arquivos, {sum(i.tamanho for i in itens)} bytes)"
    )
    alterados = sum(1 for i in itens if i.tipo is not None and i.dados != i.raw)
    print(f"Arquivos .md com frontmatter acrescido: {alterados}")
    desamb = sum(1 for i in itens if i.extras.get("desambiguado"))
    if desamb:
        print(f"Ids desambiguados por colisao no lote: {desamb}")
    for it in itens:
        if it.acao == "conflito":
            print(f"  CONFLITO: {it.rel}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Migra a Biblioteca v2 para o Vault v3 (so copia).")
    ap.add_argument("--simular", action="store_true", help="so mostra o que faria; nao grava nada")
    ap.add_argument("--destino", default=str(DESTINO_PADRAO), help="raiz do Vault de destino")
    args = ap.parse_args()
    destino = Path(args.destino)

    try:
        for raiz in (ORIGEM_BIBLIOTECA, ORIGEM_MEMORIA):
            if not raiz.is_dir():
                raise ErroMigracao(f"origem ausente: {raiz}")
            if _dentro(destino, raiz):
                raise ErroMigracao("o destino nao pode estar dentro da origem")
        itens = planejar(montar_mapa(), destino)
    except ErroMigracao as e:
        print(f"BLOQUEADO: {e}")
        return 1

    if args.simular:
        faltam = [p for p in PASTAS if not (destino / p).is_dir()]
        print(f"[SIMULACAO] nada sera gravado. Pastas a criar: {len(faltam)} de {len(PASTAS)}")
        for it in itens:
            print(f"  {it.acao:<9} {it.rel}")
        imprimir_resumo(itens, simular=True)
        return 0

    try:
        for p in PASTAS:
            (destino / p).mkdir(parents=True, exist_ok=True)
        for it in itens:
            if it.acao == "copiar":
                gravar_seguro(it.destino, it.dados)
                it.acao = "copiado"
        escrever_csv(itens)
    except (ErroMigracao, OSError) as e:
        print(f"BLOQUEADO: {e}")
        return 1

    imprimir_resumo(itens, simular=False)
    print(f"CSV: {CSV_SAIDA}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
