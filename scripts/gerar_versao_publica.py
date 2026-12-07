"""Gera a versão pública com os nomes reais mascarados (PLANTA, etapa 7, 29/11/2026).

    python scripts/gerar_versao_publica.py                  # gera em ../OrquestrIA-v3-publico e confere
    python scripts/gerar_versao_publica.py --testar         # idem e roda os testes do motor na cópia
    python scripts/gerar_versao_publica.py --so-conferir    # só procura nome real numa versão já gerada

Como funciona:
1. Copia só o que o Git enxerga (rastreado ou novo, nunca o que o .gitignore barra: .env, config.toml,
   .claude/agents/ com os dados reais das empresas, logs).
2. Troca cada nome real pelo apelido do MAPA (arquivo privado, FORA do Git; padrão ~/.orquestria/mascara.toml),
   no texto e nos nomes de arquivo, mantendo maiúsculas e minúsculas (Acme → Empresa A, ACME → EMPRESA A).
   O nome mais longo troca primeiro ("Grupo Acme" antes de "Acme").
3. Confere a cópia inteira (texto, nomes de arquivo e arquivos binários) ignorando acento e caixa: se sobrou
   QUALQUER nome real, lista onde e termina com erro (código 1). Nada é dado como pronto sem essa conferência.

Formato do mapa:
    [trocar]
    "Acme" = "Empresa A"
    "Fulano" = "Cliente1"
    [conferir]           # nomes que não podem aparecer, mesmo sem troca definida (opcional)
    nomes = ["Beltrano"]

Segurança: o mapa não pode ficar dentro do repositório (ele é a chave da máscara) e a saída também não (para
não ir parar no Git por engano). A pasta de saída só é apagada para gerar de novo se foi este script que a criou
(marca `.versao_publica`).
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MAPA_PADRAO = Path.home() / ".orquestria" / "mascara.toml"
SAIDA_PADRAO = RAIZ.parent / f"{RAIZ.name}-publico"
MARCA = ".versao_publica"


class Erro(Exception):
    pass


# ---------------------------------------------------------------- mapa
def ler_mapa(arq: Path) -> tuple[dict[str, str], list[str]]:
    arq = Path(arq).resolve()
    if not arq.exists():
        raise Erro(f"Não achei o mapa de nomes em {arq}. Crie-o (fora do repositório) com a seção [trocar].")
    if _dentro(arq, RAIZ):
        raise Erro("O mapa de nomes está dentro do repositório. Ele é privado: mova para fora (ex.: ~/.orquestria).")
    try:
        d = tomllib.loads(arq.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise Erro(f"O mapa {arq.name} tem erro de escrita: {e}") from e
    trocar = d.get("trocar") or {}
    if not isinstance(trocar, dict) or not trocar:
        raise Erro("O mapa precisa da seção [trocar] com pelo menos um nome.")
    for k, v in trocar.items():
        if not isinstance(v, str) or not k.strip() or len(k.strip()) < 3:
            raise Erro(f"Troca inválida no mapa: {k!r} = {v!r} (nome com 3+ letras e apelido em texto).")
        if _norm(k) in _norm(v):
            raise Erro(f"O apelido de {k!r} contém o próprio nome real.")
    extras = (d.get("conferir") or {}).get("nomes") or []
    return {k.strip(): v for k, v in trocar.items()}, [str(n) for n in extras]


def _dentro(p: Path, pasta: Path) -> bool:
    try:
        Path(p).resolve().relative_to(Path(pasta).resolve())
        return True
    except ValueError:
        return False


def _norm(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).casefold()


def _com_caixa(modelo: str, apelido: str, colado: bool) -> str:
    """Acme → Empresa A, ACME → EMPRESA A, acme → empresa a; colado em código (relatorio_acme) → sem espaço."""
    if modelo.isupper() and len(modelo) > 1:
        apelido = apelido.upper()
    elif modelo.islower():
        apelido = apelido.lower()
    return apelido.replace(" ", "_") if colado else apelido


def mascarar(texto: str, trocar: dict[str, str]) -> str:
    for nome in sorted(trocar, key=len, reverse=True):
        def sub(m, a=trocar[nome]):
            antes = m.string[m.start() - 1] if m.start() else " "
            depois = m.string[m.end()] if m.end() < len(m.string) else " "
            colado = (antes == "_" or depois == "_") or (antes.isalnum() and depois.isalnum())
            return _com_caixa(m.group(0), a, colado)
        texto = re.sub(re.escape(nome), sub, texto, flags=re.IGNORECASE)
    return texto


def _nome_arquivo(rel: str, trocar: dict[str, str]) -> str:
    """Nome de arquivo: troca sem espaço (relatorio_fulano.py → relatorio_cliente1.py)."""
    partes = rel.split("/")
    for nome in sorted(trocar, key=len, reverse=True):
        partes = [re.sub(re.escape(nome), lambda m, a=trocar[nome]: _com_caixa(m.group(0), a, True), p,
                         flags=re.IGNORECASE) for p in partes]
    return "/".join(partes)


# ---------------------------------------------------------------- arquivos
def arquivos_do_git(raiz: Path = RAIZ) -> list[str]:
    r = subprocess.run(["git", "-C", str(raiz), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                       capture_output=True, check=True)
    nomes = sorted({n for n in r.stdout.decode("utf-8").split("\0") if n})
    return [n for n in nomes if (raiz / n).is_file()]


def gerar(saida: Path, trocar: dict[str, str], raiz: Path = RAIZ, arquivos: list[str] | None = None) -> int:
    saida = Path(saida).resolve()
    if _dentro(saida, raiz):
        raise Erro("A saída não pode ficar dentro do repositório (iria para o Git por engano).")
    if saida.exists() and any(saida.iterdir()):
        if not (saida / MARCA).exists():
            raise Erro(f"A pasta {saida} já tem coisas que não fui eu que gerei. Escolha outra com --saida.")
        shutil.rmtree(saida)
    saida.mkdir(parents=True, exist_ok=True)
    (saida / MARCA).write_text("gerada por scripts/gerar_versao_publica.py; pode apagar e gerar de novo\n",
                               encoding="utf-8")
    n = 0
    for rel in (arquivos if arquivos is not None else arquivos_do_git(raiz)):
        dest = saida / _nome_arquivo(rel, trocar)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dado = (raiz / rel).read_bytes()
        try:
            texto = dado.decode("utf-8")
        except UnicodeDecodeError:
            dest.write_bytes(dado)  # binário: copia; a conferência acusa se tiver nome real dentro
        else:
            dest.write_bytes(mascarar(texto, trocar).encode("utf-8"))
        n += 1
    return n


def conferir(saida: Path, nomes: list[str]) -> list[str]:
    """Onde sobrou nome real: 'arquivo:linha: trecho', 'nome do arquivo: ...' ou 'binário: ...'."""
    alvos = [(n, _norm(n)) for n in nomes if n.strip()]
    achados = []
    for arq in sorted(Path(saida).rglob("*")):
        if not arq.is_file() or arq.name == MARCA:
            continue
        rel = arq.relative_to(saida).as_posix()
        for nome, nn in alvos:
            if nn in _norm(rel):
                achados.append(f"nome do arquivo: {rel} (tem «{nome}»)")
        dado = arq.read_bytes()
        try:
            texto = dado.decode("utf-8")
        except UnicodeDecodeError:
            baixo = dado.lower()
            for nome, nn in alvos:
                if nome.lower().encode("utf-8") in baixo:
                    achados.append(f"binário: {rel} (tem «{nome}»)")
            continue
        for i, linha in enumerate(texto.splitlines(), 1):
            ln = _norm(linha)
            for nome, nn in alvos:
                if nn in ln:
                    achados.append(f"{rel}:{i}: «{nome}» em: {linha.strip()[:120]}")
    return achados


def testar(saida: Path) -> int:
    motor = Path(saida) / "SECRETARIO_ENGINE"
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-x"], cwd=motor)
    return r.returncode


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Gera a versão pública com os nomes reais mascarados.")
    ap.add_argument("--mapa", type=Path, default=MAPA_PADRAO, help="mapa privado de nomes (fora do Git)")
    ap.add_argument("--saida", type=Path, default=SAIDA_PADRAO, help="pasta da versão pública")
    ap.add_argument("--so-conferir", action="store_true", help="só confere uma versão já gerada")
    ap.add_argument("--testar", action="store_true", help="roda os testes do motor na cópia")
    a = ap.parse_args(argv)
    try:
        trocar, extras = ler_mapa(a.mapa)
        if not a.so_conferir:
            n = gerar(a.saida, trocar)
            print(f"Copiei {n} arquivo(s) para {a.saida.resolve()}, com {len(trocar)} nome(s) mascarado(s).")
    except Erro as e:
        print(f"ERRO: {e}")
        return 2
    achados = conferir(a.saida, list(trocar) + extras)
    if achados:
        print(f"ATENÇÃO: sobrou nome real em {len(achados)} lugar(es). NÃO publique esta versão:")
        for x in achados[:50]:
            print("  - " + x)
        return 1
    print("Conferido: nenhum nome real do mapa sobrou (texto, nomes de arquivo e binários).")
    if a.testar:
        cod = testar(a.saida)
        print("Testes do motor na cópia: " + ("todos passaram." if cod == 0 else f"FALHARAM (código {cod})."))
        return 0 if cod == 0 else 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
