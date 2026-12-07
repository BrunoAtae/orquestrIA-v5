"""Cria uma instalação nova do Secretário (PLANTA, seção 14, 29/11/2026): Biblioteca limpa + pasta privada + config.

Uso (com o Python do motor):
    C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe scripts/nova_instalacao.py --pessoa "Nome" [--nome casa]
        [--vault CAMINHO] [--privada CAMINHO] [--cofre NOME] [--porta 8766] [--resumo 07:00]

O que faz (e só isso):
1. Copia `modelo_biblioteca/` para a Biblioteca nova, trocando {{PESSOA}} e {{DATA}}, e cria as pastas obrigatórias.
2. Cria a pasta privada e o `config.toml` dela: sem acesso ao PC, P2 sempre pede ✅, cofre e porta próprios.
3. Confere: a configuração carrega, os módulos ligados não mexem no PC e a Biblioteca passa no validador.
Não grava senha, não liga nada e não mexe na primeira instalação. Recusa pasta que já exista com conteúdo.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "SECRETARIO_ENGINE"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import PADRAO, ConfigErro, carregar_config  # noqa: E402
from validar_vault import PASTAS_OBRIGATORIAS, validar  # noqa: E402

MODELO = RAIZ / "modelo_biblioteca"


def _toml(texto: str) -> str:
    return "'" + texto.replace("'", "") + "'"  # aspas simples: barra invertida do Windows não vira escape


def _vazia_ou_nova(p: Path) -> bool:
    return not p.exists() or (p.is_dir() and not any(p.iterdir()))


def criar(pessoa: str, nome: str, vault: Path, privada: Path, cofre: str, porta: int, resumo: str,
          hoje: date | None = None) -> Path:
    """Cria tudo e devolve o caminho do config.toml. Erro = nada pela metade fica escondido (mensagem clara)."""
    pessoa = pessoa.strip()
    if not pessoa:
        raise ValueError("Falta o nome da pessoa (--pessoa).")
    principal = carregar_config(RAIZ / "SECRETARIO_ENGINE" / "config.toml")
    if vault.resolve() == principal.vault.resolve() or privada.resolve() == principal.pasta_privada.resolve():
        raise ValueError("A Biblioteca e a pasta privada precisam ser diferentes das da primeira instalação.")
    if cofre == principal.cofre:
        raise ValueError(f"O cofre '{cofre}' é o da primeira instalação. Use outro nome.")
    for p in (vault, privada):
        if not _vazia_ou_nova(p):
            raise ValueError(f"{p} já existe e não está vazia. Nada foi criado.")
    data = (hoje or date.today()).isoformat()

    for arq in sorted(MODELO.rglob("*.md")):
        destino = vault / arq.relative_to(MODELO)
        destino.parent.mkdir(parents=True, exist_ok=True)
        texto = arq.read_text(encoding="utf-8").replace("{{PESSOA}}", pessoa).replace("{{DATA}}", data)
        destino.write_text(texto, encoding="utf-8")
    for pasta in PASTAS_OBRIGATORIAS:
        (vault / pasta).mkdir(parents=True, exist_ok=True)

    privada.mkdir(parents=True, exist_ok=True)
    config = privada / "config.toml"
    config.write_text(f"""# Secretário de {pessoa} (segunda instalação, criada em {data} por scripts/nova_instalacao.py).
# Nunca senha aqui. Chaves válidas e padrões: PADRAO em SECRETARIO_ENGINE/app/config.py.
vault = {_toml(str(vault))}
pasta_privada = {_toml(str(privada))}
cofre = {_toml(cofre)}
painel_porta = {porta}
acesso_ao_pc = false        # nenhum módulo que mexe no PC sobe (decisão do usuário, 29/11/2026)
p2_autoaprovado = false     # P2 (enviar e-mail, executar plano do /maestro) sempre pede o ✅ de {pessoa}
rotinas_agendadas = false   # as rotinas são da primeira instalação
resumo_manha_hora = {_toml(resumo)}
enderecos_proprios = []     # e-mails de {pessoa}: mandar para eles não pede ✅
""", encoding="utf-8")

    cfg = carregar_config(config)  # erro aqui = config torto, avisa já
    from app.modulos import CATALOGO
    from app.motor import modulos_ligados
    if any(c.mexe_no_pc for c in modulos_ligados(cfg, CATALOGO)):
        raise ConfigErro("um módulo que mexe no PC ficou ligado; confira o config.")
    erros, _, _ = validar(vault)
    if erros:
        raise ValueError(f"A Biblioteca nova não passou no validador: {erros[0]}")
    return config


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Cria uma instalação nova do Secretário (Biblioteca limpa, sem PC).")
    ap.add_argument("--pessoa", required=True, help="nome de quem vai usar (aparece nas respostas)")
    ap.add_argument("--nome", default="casa", help="apelido da instalação, sem espaço (padrão: casa)")
    ap.add_argument("--vault", default=None, help="padrão: <Meu Drive>/Biblioteca_<nome>, ao lado da primeira")
    ap.add_argument("--privada", default=None, help="padrão: ~/.orquestria-<nome>")
    ap.add_argument("--cofre", default=None, help="padrão: secretario_<nome>")
    ap.add_argument("--porta", type=int, default=PADRAO["painel_porta"] + 1)
    ap.add_argument("--resumo", default="07:00", help="hora do resumo da manhã (HH:MM) ou vazio")
    a = ap.parse_args(argv)
    nome = a.nome.strip().lower()
    if not nome.isidentifier():
        print("O --nome deve ser uma palavra simples, sem espaço nem acento (ex.: casa).")
        return 2
    principal = Path(PADRAO["vault"])
    vault = Path(a.vault) if a.vault else principal.parent / f"Biblioteca_{nome}"
    privada = Path(a.privada) if a.privada else Path.home() / f".orquestria-{nome}"
    cofre = a.cofre or f"secretario_{nome}"
    try:
        config = criar(a.pessoa, nome, vault, privada, cofre, a.porta, a.resumo)
    except (ValueError, ConfigErro) as e:
        print(f"Não criei: {e}")
        return 1
    tarefa = "Secretario" + nome.capitalize()
    py = Path.home() / ".orquestria" / "venv" / "Scripts" / "python.exe"
    print(f"""Pronto: instalação "{nome}" de {a.pessoa}, sem acesso ao PC.
  Biblioteca:    {vault}
  Pasta privada: {privada}
  Configuração:  {config}

Próximos passos (cada um uma vez, nesta ordem):
1. Crie um bot novo no @BotFather (Telegram) e grave o token:
   {py} scripts/configurar_telegram.py --config "{config}"
2. Conecte o Google de {a.pessoa} (ela faz o login na janela que abrir):
   {py} scripts/conectar_google.py --config "{config}"
3. Ligue uma vez numa janela visível, para o primeiro contato: aparece "/start <código>";
   {a.pessoa} manda isso ao bot novo. Depois feche com Ctrl+C.
   cd SECRETARIO_ENGINE; {py} main.py --config "{config}" rodar
4. Ligar sozinho ao entrar no Windows, e o ícone na bandeja:
   powershell -ExecutionPolicy Bypass -File scripts\\inicio_automatico.ps1 -Instalar -Nome {tarefa} -Config "{config}"
   powershell -ExecutionPolicy Bypass -File scripts\\bandeja.ps1 -Instalar -Nome {tarefa} -Config "{config}"
""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
