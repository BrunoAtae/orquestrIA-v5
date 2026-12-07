"""Script da cota (F2, Tarefa 8). Regra 4: números só por script, nunca de cabeça.

Uso (de dentro de SECRETARIO_ENGINE):
    python -m app.gateway.calcular_cota --entrada parametros_cota.json [--saida numeros_gateway.json]

Entradas (todas parâmetros; forma em `parametros_cota.exemplo.json`): tabela de preços oficial do dia,
contribuição por usuário em reais, dólar do dia, fração que pode ir para IA, número de usuários, tamanho de uma
chamada típica do Haiku e do uso normal dele, e o tamanho de cada tipo de trabalho do Maestro em tokens
(medido no registro do Gateway ou estimado pelo dono; o campo `estimado` diz qual).

Contas (inteiras, em micro-dólares; reais e dólar em Decimal, nunca float):
- orçamento de IA por usuário/mês = contribuição × fração ÷ dólar
- Secretário normal por usuário/mês = custo de 1 chamada × chamadas normais por dia × 30
- cota do Maestro = orçamento − Secretário normal (o Secretário não tem cota, mas o dinheiro é o mesmo)
- trava: por minuto = pico normal × folga; por dia = chamadas normais × folga
- alerta = usuários × Secretário normal × folga do alerta
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from app.gateway.precos import MILHAO, TabelaPrecos, dolares

DIAS_DO_MES = 30


def _decimal(d: dict, chave: str) -> Decimal:
    v = d.get(chave)
    if v is None or isinstance(v, bool):
        raise ValueError(f"parâmetro faltando: {chave}")
    try:
        x = Decimal(str(v))
    except InvalidOperation:
        raise ValueError(f"parâmetro {chave}: precisa ser número") from None
    if x <= 0:
        raise ValueError(f"parâmetro {chave}: precisa ser maior que zero")
    return x


def _inteiro(d: dict, chave: str) -> int:
    v = d.get(chave)
    if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
        raise ValueError(f"parâmetro faltando ou inválido: {chave} (inteiro maior que zero)")
    return v


def calcular(param: dict, precos: TabelaPrecos) -> dict[str, Any]:
    contrib = _decimal(param, "contribuicao_mensal_reais")
    dolar = _decimal(param, "dolar_em_reais")
    fracao = _decimal(param, "fracao_para_ia")
    if fracao > 1:
        raise ValueError("parâmetro fracao_para_ia: entre 0 e 1")
    usuarios = _inteiro(param, "usuarios")
    folga_trava = _inteiro(param, "folga_trava")
    folga_alerta = _decimal(param, "folga_alerta")
    h = param.get("haiku")
    if not isinstance(h, dict):
        raise ValueError("parâmetro faltando: haiku")
    custo_haiku = precos.custo_micro_usd(str(h.get("modelo")), _inteiro(h, "tokens_entrada"), _inteiro(h, "tokens_saida"))
    chamadas_dia = _inteiro(h, "chamadas_normais_por_dia")
    pico = _inteiro(h, "pico_normal_por_minuto")

    orcamento = int((contrib * fracao / dolar * MILHAO).to_integral_value(rounding=ROUND_FLOOR))
    secretario_mes = custo_haiku * chamadas_dia * DIAS_DO_MES
    cota = orcamento - secretario_mes
    if cota <= 0:
        raise ValueError(f"a contribuição não cobre nem o Secretário normal (orçamento US$ {dolares(orcamento)}, "
                         f"Secretário US$ {dolares(secretario_mes)} por usuário/mês)")

    trabalhos_param = param.get("trabalhos_maestro")
    if not isinstance(trabalhos_param, dict) or not trabalhos_param:
        raise ValueError("parâmetro faltando: trabalhos_maestro")
    trabalhos = {}
    for nome, t in trabalhos_param.items():
        chamadas = t.get("chamadas") if isinstance(t, dict) else None
        if not isinstance(chamadas, list) or not chamadas:
            raise ValueError(f"trabalhos_maestro.{nome}: falta a lista 'chamadas'")
        custo = sum(precos.custo_micro_usd(str(c.get("modelo")), _inteiro(c, "tokens_entrada"),
                                           _inteiro(c, "tokens_saida")) for c in chamadas)
        trabalhos[nome] = {"custo_micro_usd": custo, "custo_pct_da_cota": -(-custo * 100 // cota),
                           "cabem_no_mes": cota // custo if custo else None, "estimado": bool(t.get("estimado", True))}

    alerta = int((Decimal(usuarios * secretario_mes) * folga_alerta).to_integral_value(rounding=ROUND_CEILING))
    return {
        "cota": {"mensal_micro_usd": cota},
        "trava": {"por_minuto": pico * folga_trava, "teto_dia": chamadas_dia * folga_trava},
        "alerta": {"limite_micro_usd": max(alerta, 1)},
        "trabalhos": trabalhos,
        "contas": {"orcamento_ia_usuario_micro_usd": orcamento, "secretario_normal_usuario_mes_micro_usd": secretario_mes,
                   "custo_chamada_haiku_micro_usd": custo_haiku},
        "precos": {"fonte": precos.fonte, "conferido_em": precos.conferido_em.isoformat()},
    }


def texto_para_o_dono(r: dict) -> str:
    c = r["contas"]
    linhas = [
        f"Preços: {r['precos']['fonte']} (conferidos em {r['precos']['conferido_em']})",
        f"Orçamento de IA por usuário/mês: US$ {dolares(c['orcamento_ia_usuario_micro_usd'])}",
        f"Secretário (Haiku) normal por usuário/mês: US$ {dolares(c['secretario_normal_usuario_mes_micro_usd'])}",
        f"Cota do Maestro por usuário/mês: US$ {dolares(r['cota']['mensal_micro_usd'])}",
        "",
        f"{'Trabalho do Maestro':<24}{'custo (US$)':>12}{'% da cota':>11}{'cabem/mês':>11}  origem",
    ]
    for nome, t in r["trabalhos"].items():
        linhas.append(f"{nome:<24}{dolares(t['custo_micro_usd']):>12}{t['custo_pct_da_cota']:>10}%"
                      f"{t['cabem_no_mes'] if t['cabem_no_mes'] is not None else '-':>11}  "
                      f"{'estimado' if t['estimado'] else 'medido'}")
    linhas += ["", "Para colar no gateway.toml:", "[trava]", f"por_minuto = {r['trava']['por_minuto']}",
               f"teto_dia = {r['trava']['teto_dia']}", "[alerta]",
               f"limite_micro_usd = {r['alerta']['limite_micro_usd']}", "[cota]",
               f"mensal_micro_usd = {r['cota']['mensal_micro_usd']}"]
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Calcula cota, trava e alerta do Gateway a partir dos preços oficiais.")
    ap.add_argument("--entrada", required=True, help="JSON de parâmetros (forma em parametros_cota.exemplo.json)")
    ap.add_argument("--saida", help="grava o resultado em JSON aqui")
    a = ap.parse_args(argv)
    entrada = Path(a.entrada)
    try:
        param = json.loads(entrada.read_text(encoding="utf-8"))
        caminho = Path(str(param.get("precos", "")))
        precos = TabelaPrecos.de_arquivo(caminho if caminho.is_absolute() else entrada.parent / caminho)
        r = calcular(param, precos)
    except (OSError, ValueError) as e:
        print(f"Não deu para calcular: {e}", file=sys.stderr)
        return 2
    print(texto_para_o_dono(r))
    if a.saida:
        Path(a.saida).write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
