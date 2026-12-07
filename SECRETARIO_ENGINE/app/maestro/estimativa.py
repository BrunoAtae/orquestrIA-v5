"""Estimativa do custo de um plano (F6, Tarefa 3). Regra 4: número por FÓRMULA e PARÂMETROS, nunca de cabeça.

Para cada parte: 1 chamada do executor e 1 do revisor, com folga para 1 devolução. Os tokens saem do tamanho do
briefing e da quantidade de arquivos esperados. Os multiplicadores ficam em `estimativa.json` (provisórios) e devem
ser recalibrados com o consumo real que o Gateway registra. O planejador não entra: ele já rodou (já foi cobrado).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from app.gateway.cota import EstimativaMaestro, ItemEstimativa
from app.maestro.plano import PlanoEquipe

ARQUIVO_PADRAO = Path(__file__).with_name("estimativa.json")


@dataclass(frozen=True)
class ParametrosEstimativa:
    caracteres_por_token: int
    tokens_sistema: int            # instruções fixas de cada chamada
    tokens_saida_por_arquivo: int  # quanto o executor escreve por arquivo esperado
    tokens_saida_revisor: int
    folga_devolucao_pct: int       # 100 = cabe uma devolução inteira de cada parte

    @classmethod
    def de_arquivo(cls, caminho: Path | str = ARQUIVO_PADRAO) -> "ParametrosEstimativa":
        d = json.loads(Path(caminho).read_text(encoding="utf-8"))
        campos = {k: d.get(k) for k in cls.__dataclass_fields__}
        for k, v in campos.items():
            if not isinstance(v, int) or isinstance(v, bool) or v < 0 or (v == 0 and k != "folga_devolucao_pct"):
                raise ValueError(f"estimativa.json: {k} precisa ser inteiro positivo")
        return cls(**campos)


def estimar(plano: PlanoEquipe, p: ParametrosEstimativa) -> EstimativaMaestro:
    itens = []
    for parte in plano.partes:
        if parte.tipo == "pc":
            entrada_exec = p.tokens_sistema + -(-len(parte.briefing) // p.caracteres_por_token)
            itens.append(ItemEstimativa(papel="maestro_executor", tokens_entrada=entrada_exec,
                                        tokens_saida=p.tokens_saida_por_arquivo))
            continue  # quem executa é o PC: sem revisão de texto
        saida_exec = p.tokens_saida_por_arquivo * len(parte.arquivos_esperados)
        entrada_exec = p.tokens_sistema + -(-len(parte.briefing) // p.caracteres_por_token)
        entrada_rev = p.tokens_sistema + entrada_exec + saida_exec
        folga = 100 + p.folga_devolucao_pct
        itens.append(ItemEstimativa(papel="maestro_executor", tokens_entrada=-(-entrada_exec * folga // 100),
                                    tokens_saida=-(-saida_exec * folga // 100)))
        itens.append(ItemEstimativa(papel="maestro_revisor", tokens_entrada=-(-entrada_rev * folga // 100),
                                    tokens_saida=-(-p.tokens_saida_revisor * folga // 100)))
    return EstimativaMaestro(itens=itens)


__all__ = ["ParametrosEstimativa", "estimar", "ARQUIVO_PADRAO"]
