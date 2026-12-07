"""Complementos instalados (Fase 6 do ROTEIRO_APP, 02/12/2026): ficha, resumo (hash), nome parecido e o registro.

Um complemento é uma pasta com:
- `complemento.json`: {"nome", "versao", "descricao", "principal" (ex.: "principal.py"), "pede": [lista fechada]};
- o código em Python e, se quiser, texto (.py, .json, .txt, .md). Binário (.pyd, .dll, .exe...) é recusado: código
  nativo foge da trava do Python. Arquivo sem extensão (como `.env`) também é recusado.

Instalar SEMPRE passa pelo ✅ do usuário (P2, `permissions.motivo_do_freio`), mostrando antes: de onde veio, o resumo
sha256 de todos os arquivos, o que ele pede para acessar e os alertas de nome parecido (caso "ClawHavoc": no
OpenClaw, em 2026, complementos falsos com nome quase igual ao verdadeiro foram instalados por engano).
O resumo é recalculado depois do ✅ e a cada execução: se o código mudou, não instala e não roda.

O registro fica em `07_SISTEMA_DADOS/complementos.json` (escrito só pelo Python). O código aprovado é copiado para
`<pasta_privada>/complementos/<nome>/codigo/`; a pasta de trabalho dele é `<pasta_privada>/complementos/<nome>/trabalho/`.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.complementos.caixa import ACESSOS, NUNCA
from app.core import porteiro
from app.core.quarentena import _normal
from app.utils.arquivos import gravar_atomico, ler_json, para_json

MANIFESTO = "complemento.json"
EXTENSOES_OK = {".py", ".json", ".txt", ".md"}
MAX_ARQUIVOS = 50
MAX_BYTES = 1024 * 1024
RE_NOME = re.compile(r"^[a-z][a-z0-9_]{2,39}$")
SEMELHANCA_ALERTA = 0.8
# letras que se confundem de propósito: "c0nta_palavras", "conta_pa1avras", "conta_palavrass"
_CONFUNDIVEIS = str.maketrans({"0": "o", "1": "l", "i": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b",
                               "_": "", "-": "", ".": "", " ": ""})


class ComplementoRecusado(ValueError):
    codigo = "complemento_recusado"


@dataclass(frozen=True)
class Ficha:
    nome: str
    versao: str
    descricao: str
    principal: str
    pede: tuple[str, ...]
    origem: str
    hash: str
    arquivos: tuple[str, ...]
    alertas: tuple[str, ...] = ()

    def texto(self) -> str:
        """O que você lê antes do ✅ (vai no payload: a aprovação fica presa a este conteúdo)."""
        pede = "\n".join(f"  • {p}: {ACESSOS[p]}" for p in self.pede) or "  • nada além de rodar"
        # alertas e o que importa vêm PRIMEIRO: a tela do ✅ corta o fim, e a descrição é escrita pelo complemento
        alertas = "".join(f"⚠️ {a}\n" for a in self.alertas)
        return (f"{alertas}Complemento: {self.nome} {self.versao}\n"
                f"De onde veio: {self.origem}\n"
                f"Resumo (sha256) do código: {self.hash}\n"
                f"Pede para acessar:\n{pede}\n"
                "Sempre: sem internet, sem senhas, sem cofre, sem .env e sem o resto do PC (caixa separada).\n"
                f"Descrição (escrita por quem fez): {self.descricao[:200]}\n"
                f"Arquivos ({len(self.arquivos)}): {', '.join(self.arquivos)[:300]}")


def _arquivos(pasta: Path) -> list[Path]:
    saida = []
    for p in sorted(pasta.rglob("*")):
        if "__pycache__" in p.parts:
            continue
        if p.is_symlink():
            raise ComplementoRecusado(f"atalho (link) dentro do complemento é recusado: {p.name}")
        if p.is_file():
            saida.append(p)
    return saida


def resumo(pasta: Path | str) -> tuple[str, tuple[str, ...]]:
    """sha256 de todos os arquivos (nome relativo + conteúdo), na ordem do nome. Recusa o que não é texto/Python."""
    pasta = Path(pasta)
    arquivos = _arquivos(pasta)
    if not arquivos:
        raise ComplementoRecusado("a pasta do complemento está vazia")
    if len(arquivos) > MAX_ARQUIVOS:
        raise ComplementoRecusado(f"complemento com {len(arquivos)} arquivos (o limite é {MAX_ARQUIVOS})")
    h, total, nomes = hashlib.sha256(), 0, []
    for p in arquivos:
        rel = p.relative_to(pasta).as_posix()
        if p.suffix.lower() not in EXTENSOES_OK:
            raise ComplementoRecusado(f"arquivo {rel} recusado: só entram .py, .json, .txt e .md (nada de binário, "
                                      "nada sem extensão)")
        dados = p.read_bytes()
        total += len(dados)
        if total > MAX_BYTES:
            raise ComplementoRecusado("complemento grande demais (mais de 1 MB)")
        h.update(rel.encode("utf-8") + b"\0" + hashlib.sha256(dados).digest())
        nomes.append(rel)
    return h.hexdigest(), tuple(nomes)


def _chave(nome: str) -> str:
    return _normal(nome).translate(_CONFUNDIVEIS).replace("rn", "m").replace("vv", "w")


def alertas_de_nome(nome: str, instalados: dict[str, str], do_sistema: set[str], hash_novo: str) -> list[str]:
    """Nome igual (troca), nome parecido com um instalado ou com uma função do próprio sistema."""
    saida = []
    if nome in instalados:
        if instalados[nome] != hash_novo:
            saida.append(f"já existe um '{nome}' instalado com OUTRO código: aprovar TROCA o que está lá")
        else:
            saida.append(f"'{nome}' já está instalado com este mesmo código")
    for outro in sorted(set(instalados) | do_sistema):
        if outro == nome:
            if outro in do_sistema:
                saida.append(f"'{nome}' é o nome de uma função do sistema")
            continue
        a, b = _chave(nome), _chave(outro)
        parecido = a == b or difflib.SequenceMatcher(None, a, b).ratio() >= SEMELHANCA_ALERTA
        if parecido:
            onde = "uma função do sistema" if outro in do_sistema else "um complemento já instalado"
            saida.append(f"o nome '{nome}' é muito parecido com '{outro}' ({onde}). Pode ser imitação: confira "
                         "de onde veio antes de aprovar")
    return saida


def ler_ficha(pasta: Path | str, instalados: dict[str, str], do_sistema: set[str]) -> Ficha:
    pasta = Path(pasta).expanduser()
    motivo = porteiro.protegido(str(pasta), None)
    if motivo and not motivo.startswith("código do próprio motor"):  # o exemplo do repositório pode ser lido
        raise ComplementoRecusado(f"não leio complemento dessa pasta: {motivo}")
    if not pasta.is_dir():
        raise ComplementoRecusado(f"não achei a pasta {pasta}")
    arq = pasta / MANIFESTO
    if not arq.is_file():
        raise ComplementoRecusado(f"falta o {MANIFESTO} na pasta do complemento")
    try:
        m = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ComplementoRecusado(f"o {MANIFESTO} está ilegível ({e})") from None
    if not isinstance(m, dict):
        raise ComplementoRecusado(f"o {MANIFESTO} precisa ser um objeto JSON")
    sobra = set(m) - {"nome", "versao", "descricao", "principal", "pede"}
    if sobra:
        raise ComplementoRecusado(f"campo desconhecido no {MANIFESTO}: {sorted(sobra)}")
    nome = str(m.get("nome", ""))
    if not RE_NOME.fullmatch(nome):
        raise ComplementoRecusado("o nome deve ter de 3 a 40 letras minúsculas, números ou _ (começando por letra)")
    principal = str(m.get("principal", "principal.py"))
    if not re.fullmatch(r"[A-Za-z0-9_]+\.py", principal) or not (pasta / principal).is_file():
        raise ComplementoRecusado(f"o arquivo principal '{principal}' não existe (deve ser um .py na raiz)")
    pede = m.get("pede", [])
    if not isinstance(pede, list) or not all(isinstance(p, str) for p in pede):
        raise ComplementoRecusado("'pede' deve ser uma lista de textos")
    proibidos = sorted({NUNCA[p.lower()] for p in pede if p.lower() in NUNCA})
    if proibidos:
        raise ComplementoRecusado(f"ele pede {', '.join(proibidos)}, e isso nunca é dado a complemento, nem com ✅")
    desconhecidos = sorted(set(pede) - set(ACESSOS))
    if desconhecidos:
        raise ComplementoRecusado(f"ele pede {desconhecidos}, que não existe na lista do que um complemento pode "
                                  f"ter ({', '.join(ACESSOS)})")
    h, arquivos = resumo(pasta)
    return Ficha(nome=nome, versao=str(m.get("versao", ""))[:20], descricao=str(m.get("descricao", ""))[:300],
                 principal=principal, pede=tuple(sorted(set(pede))), origem=str(pasta.resolve()), hash=h,
                 arquivos=arquivos, alertas=tuple(alertas_de_nome(nome, instalados, do_sistema, h)))


@dataclass(frozen=True)
class Instalado:
    nome: str
    versao: str
    descricao: str
    principal: str
    pede: tuple[str, ...]
    origem: str
    hash: str
    instalado_em: str
    req: str
    arquivos: tuple[str, ...] = field(default=())


class RegistroComplementos:
    def __init__(self, pasta_estado: Path | str, pasta_complementos: Path | str):
        self.arquivo = Path(pasta_estado) / "complementos.json"
        self.pasta = Path(pasta_complementos)
        self._trava = threading.Lock()

    def _ler(self) -> dict:
        if not self.arquivo.exists():
            return {"instalados": {}}
        dados = ler_json(self.arquivo)
        dados.setdefault("instalados", {})
        return dados

    def instalados(self) -> dict[str, Instalado]:
        return {n: Instalado(**{**d, "pede": tuple(d["pede"]), "arquivos": tuple(d.get("arquivos", ()))})
                for n, d in self._ler()["instalados"].items()}

    def hashes(self) -> dict[str, str]:
        return {n: i.hash for n, i in self.instalados().items()}

    def pasta_codigo(self, nome: str) -> Path:
        return self.pasta / nome / "codigo"

    def pasta_trabalho(self, nome: str) -> Path:
        return self.pasta / nome / "trabalho"

    def instalar(self, ficha: Ficha, request_id: str, quando: datetime) -> Instalado:
        """Copia o código aprovado e grava o registro. O hash é conferido na origem ANTES e na cópia DEPOIS."""
        with self._trava:
            atual, _ = resumo(ficha.origem)
            if atual != ficha.hash:
                raise ComplementoRecusado("o código mudou depois que você viu o resumo: nada foi instalado. "
                                          "Peça a instalação de novo para ver o resumo novo")
            destino = self.pasta_codigo(ficha.nome)
            temporario = destino.with_name("codigo.novo")
            if temporario.exists():
                shutil.rmtree(temporario)
            temporario.mkdir(parents=True)
            for rel in ficha.arquivos:
                alvo = temporario / rel
                alvo.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(ficha.origem) / rel, alvo)
            copiado, _ = resumo(temporario)
            if copiado != ficha.hash:
                shutil.rmtree(temporario)
                raise ComplementoRecusado("a cópia não bateu com o resumo aprovado: nada foi instalado")
            if destino.exists():
                shutil.rmtree(destino)
            temporario.rename(destino)
            self.pasta_trabalho(ficha.nome).mkdir(parents=True, exist_ok=True)
            novo = Instalado(nome=ficha.nome, versao=ficha.versao, descricao=ficha.descricao,
                             principal=ficha.principal, pede=ficha.pede, origem=ficha.origem, hash=ficha.hash,
                             instalado_em=quando.isoformat(timespec="seconds"), req=request_id,
                             arquivos=ficha.arquivos)
            dados = self._ler()
            dados["instalados"][ficha.nome] = asdict(novo)
            gravar_atomico(self.arquivo, para_json(dados))
            return novo

    def conferir(self, nome: str) -> tuple[Optional[Instalado], str]:
        """(instalado, motivo). Motivo vazio = o código na pasta é o mesmo que você aprovou."""
        inst = self.instalados().get(nome)
        if inst is None:
            return None, f"o complemento '{nome}' não está instalado"
        try:
            atual, _ = resumo(self.pasta_codigo(nome))
        except ComplementoRecusado as e:
            return inst, f"o código instalado não passa mais na conferência ({e})"
        if atual != inst.hash:
            return inst, ("o código instalado mudou depois do seu ✅ (o resumo não bate). Não rodo: instale de novo "
                          "para ver o resumo novo")
        return inst, ""


__all__ = ["Ficha", "Instalado", "RegistroComplementos", "ComplementoRecusado", "ler_ficha", "resumo",
           "alertas_de_nome", "MANIFESTO"]
