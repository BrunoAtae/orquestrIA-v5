"""Linha de comando do motor do Secretário v3.

  python main.py rodar [--ate-ocioso]        liga o motor (recupera o que ficou pela metade)
  python main.py criar --tipo test_echo --payload '{"texto": "oi"}' [--prioridade high] [--chave X]
  python main.py status [REQ-...]            mostra um pedido ou a contagem geral
  python main.py aprovar REQ-... | negar REQ-...
  python main.py anomalias                   arquivos estranhos na pasta de estado (Drive)
  python main.py supervisor                  liga o motor e o religa se cair (usado no início automático)
  python main.py parar                       desliga o motor (e o supervisor) com calma
  python main.py diagnostico                 saúde do sistema (motor, Telegram, Claude, Google)
  python main.py backup                      backup do Vault agora
  python main.py nuvem                       servidor na nuvem (Railway): API + motor com estado no Supabase
  python main.py demo                        MODO DEMO: o mesmo servidor, local e sem contas (docs/DEMO.md)

Opção geral: --config caminho/config.toml (padrão: config.toml ao lado deste arquivo).
Saída: 0 ok; 1 erro; 2 configuração inválida; 3 já existe outra cópia rodando.
Origem: secretario/__main__.py da v2.
"""
from __future__ import annotations

import argparse
import json
import sys

from app.config import ConfigErro, carregar_config
from app.core.permissions import PermissaoErro, hash_conteudo
from app.core.state_manager import EstadoErro
from app.lifecycle import CODIGO_CONFIG, CODIGO_JA_RODANDO, JaEmExecucao
from app.motor import arquivar_agora, montar, rodar


def _args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="main.py", description="Motor do Secretário v3")
    p.add_argument("--config", default=None)
    sub = p.add_subparsers(dest="comando", required=True)
    r = sub.add_parser("rodar")
    r.add_argument("--ate-ocioso", action="store_true")
    c = sub.add_parser("criar")
    c.add_argument("--tipo", required=True)
    c.add_argument("--payload", default="{}")
    c.add_argument("--prioridade", default="normal", choices=["low", "normal", "high"])
    c.add_argument("--chave", default=None)
    c.add_argument("--origem", default="cli")
    s = sub.add_parser("status")
    s.add_argument("request_id", nargs="?")
    for nome in ("aprovar", "negar"):
        a = sub.add_parser(nome)
        a.add_argument("request_id")
    sub.add_parser("anomalias")
    sub.add_parser("arquivar")
    sub.add_parser("supervisor")   # liga o motor e o religa se cair (início automático usa este)
    sub.add_parser("parar")        # pede ao motor (e ao supervisor) para desligar
    sub.add_parser("diagnostico")  # saúde: motor, Telegram, Claude, Google, backup
    sub.add_parser("backup")       # backup do Vault agora
    sub.add_parser("caminhos")     # Biblioteca, pasta privada e porta do painel (JSON), para os scripts do Windows
    pn = sub.add_parser("painel")  # painel local só de leitura (etapa 4); abra pelo scripts/painel.ps1
    pn.add_argument("--porta", type=int, default=None)
    sub.add_parser("nuvem")        # F3: servidor na nuvem (Railway): API v1 + laço do motor, estado no Supabase
    sub.add_parser("demo")         # modo demo: o servidor da nuvem com banco local e login/Google/IA falsos
    pa = sub.add_parser("porta")   # porta do motor para os apps (P-56): FastAPI local; lê e, para mover, cria pedido
    pa.add_argument("--porta", type=int, default=None)
    return p.parse_args(argv)


def _nuvem(a: argparse.Namespace) -> int:
    """F3: no Railway. Config: --config, ou ORQUESTRIA_CONFIG_NUVEM, ou o config.nuvem.exemplo.toml daqui."""
    import logging
    import os
    from pathlib import Path
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    arquivo = a.config or os.environ.get("ORQUESTRIA_CONFIG_NUVEM") or \
        str(Path(__file__).resolve().parent / "config.nuvem.exemplo.toml")
    try:
        cfg = carregar_config(arquivo)
    except ConfigErro as e:
        print(f"Configuração inválida: {e}", file=sys.stderr)
        return CODIGO_CONFIG
    from app.servidor_nuvem import rodar_nuvem
    return rodar_nuvem(cfg)


def _demo(_a: argparse.Namespace) -> int:
    """Modo demo (docker compose): a configuração é sempre o config.demo.toml; --config não vale aqui."""
    import logging
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from app.demo.servidor import rodar_demo
    return rodar_demo()


def main(argv: list[str] | None = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    a = _args(argv)
    if a.comando == "nuvem":
        return _nuvem(a)
    if a.comando == "demo":
        return _demo(a)
    try:
        cfg = carregar_config(a.config)
        from app.modulos import CATALOGO
        from app.motor import modulos_ligados
        modulos_ligados(cfg, CATALOGO)  # nome errado em modulos_desligados = configuração inválida, já aqui
    except ConfigErro as e:
        print(f"Configuração inválida: {e}", file=sys.stderr)
        return CODIGO_CONFIG
    try:
        if a.comando == "rodar":
            return rodar(cfg, ate_ocioso=a.ate_ocioso)
        if a.comando == "supervisor":
            from app.supervisor import supervisionar
            return supervisionar(cfg, config_arquivo=a.config)
        if a.comando == "caminhos":
            from app.modulos import CATALOGO
            from app.motor import modulos_ligados
            print(json.dumps({"vault": str(cfg.vault), "pasta_privada": str(cfg.pasta_privada),
                              "status": str(cfg.pasta_estado / "system_status.json"),
                              "logs": str(cfg.pasta_logs), "painel_porta": cfg.dados["painel_porta"],
                              "cofre": cfg.cofre, "modulos": [c.nome for c in modulos_ligados(cfg, CATALOGO)]},
                             ensure_ascii=False))
            return 0
        if a.comando == "parar":
            from app.supervisor import arquivo_parar
            arquivo_parar(cfg).parent.mkdir(parents=True, exist_ok=True)
            arquivo_parar(cfg).write_text("parar", encoding="utf-8")
            print("Pedido de parada gravado. O motor desliga no próximo ciclo (alguns segundos).")
            return 0
        if a.comando == "diagnostico":
            from app.diagnostico import diagnosticar, texto_diagnostico
            d = diagnosticar(cfg)
            print(texto_diagnostico(d))
            return 0 if d["ok"] else 1
        if a.comando == "painel":
            from app.painel.servidor import servir
            return servir(cfg, a.porta)
        if a.comando == "porta":
            from app.api.porta import servir as servir_porta
            return servir_porta(cfg, a.porta)
        m = montar(cfg)
        if a.comando == "backup":
            from app.motor import _do_status, fazer_backup_agora
            fazer_backup_agora(m)
            info = _do_status(m, "backup") or {}
            print(json.dumps(info, ensure_ascii=False))
            return 1 if "erro" in info else 0
        if a.comando == "criar":
            req = m.estado.criar(a.tipo, json.loads(a.payload), origem=a.origem, quando=m.relogio(),
                                 priority=a.prioridade, chave_idempotencia=a.chave)
            print(req.request_id)
        elif a.comando == "status":
            if a.request_id:
                print(m.estado.carregar(a.request_id).to_json())
            else:
                print(json.dumps(m.estado.contagem(), ensure_ascii=False))
        elif a.comando in ("aprovar", "negar"):
            req = m.estado.carregar(a.request_id)
            d = m.aprovacoes.decidir(req, a.comando == "aprovar", por="cli", agora=m.relogio(),
                                     hash_visto=hash_conteudo(req))
            if d.ja_existia:
                print(f"Já estava decidido ({'aprovado' if d.aprovado else 'negado'} em {d.em:%d/%m/%Y %H:%M}). "
                      "Nada mudou.")
            else:
                print(f"{'Aprovado' if d.aprovado else 'Negado'}: {req.request_id}. O motor segue no próximo ciclo.")
        elif a.comando == "anomalias":
            achados = m.estado.anomalias()
            print("\n".join(achados) if achados else "Nenhuma anomalia.")
        elif a.comando == "arquivar":
            movidos = arquivar_agora(m)
            print(f"Arquivados agora: {len(movidos)}. Total no arquivo: {m.estado.contagem_arquivo()}.")
        return 0
    except JaEmExecucao as e:
        print(str(e), file=sys.stderr)
        return CODIGO_JA_RODANDO
    except (EstadoErro, PermissaoErro, ValueError) as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
