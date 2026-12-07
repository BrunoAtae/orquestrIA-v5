"""MODO DEMO: os dados de exemplo, que entram PELO MOTOR (nada é escrito direto nas tabelas do Secretário).

Cada item é um pedido de verdade, com a origem `demo` e chave de idempotência fixa: passa pela permissão do tipo,
roda, é conferido (prova) e aparece na Central de Atividades. Religar o demo não duplica nada (mesma chave = mesmo
pedido). As datas são relativas ao dia em que o banco do demo nasceu.

Além dos anotados (P1, rodam sozinhos), fica UM pedido P2 (`test_approval`) parado em "aguardando aprovação": como não
foi digitado pela pessoa (origem `demo`), o freio do P2 pede o OK dela, que pode aprovar ou recusar pelo painel ou
pela API. Aprovado, ele grava uma linha num arquivo de trabalho e a prova lê essa linha de volta.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Callable

from app.core.contracts import TaskRequest, TaskType
from app.demo.login import ALEX, PESSOAS, RENATA, PessoaDemo

ORIGEM = "demo"
TEXTO_P2 = "Exemplo de ação restrita (P2): só roda depois do seu OK"


@dataclass(frozen=True)
class Exemplo:
    chave: str
    pessoa: PessoaDemo
    tipo: TaskType
    payload: dict[str, Any]


def exemplos(hoje: date, fuso) -> list[Exemplo]:
    def as_(dias: int, h: int, m: int = 0) -> str:
        return datetime.combine(hoje + timedelta(days=dias), time(h, m), tzinfo=fuso).isoformat()

    def dia(dias: int) -> str:
        return (hoje + timedelta(days=dias)).isoformat()
    aniversario = hoje + timedelta(days=12)
    return [
        Exemplo("lembrete-plantas", ALEX, TaskType.SEC_LEMBRETE_CRIAR,
                {"texto": "regar as plantas", "quando": as_(1, 9)}),
        Exemplo("lembrete-carro", ALEX, TaskType.SEC_LEMBRETE_CRIAR,
                {"texto": "levar o carro na revisão", "quando": as_(3, 10)}),
        Exemplo("conta-luz", ALEX, TaskType.SEC_CONTA_CRIAR,
                {"descricao": "conta de luz", "centavos": 18740, "vencimento": dia(5)}),
        Exemplo("conta-internet", ALEX, TaskType.SEC_CONTA_CRIAR,
                {"descricao": "internet", "centavos": 9990, "vencimento": dia(10)}),
        Exemplo("compras", ALEX, TaskType.SEC_COMPRAS_ADICIONAR, {"itens": ["arroz", "café", "pão", "sabão em pó"]}),
        Exemplo("nota-fim-de-semana", ALEX, TaskType.SEC_NOTA_ANOTAR,
                {"assunto": "ideias para o fim de semana", "texto": "trilha no parque; cinema; feira de domingo"}),
        Exemplo("aniversario-renata", ALEX, TaskType.SEC_ANIVERSARIO_CRIAR,
                {"nome": "Renata", "dia": aniversario.day, "mes": aniversario.month}),
        Exemplo("p2-exemplo", ALEX, TaskType.TEST_APPROVAL, {"texto": TEXTO_P2}),
        # a segunda pessoa: o que é dela nunca aparece para a primeira (e vice-versa)
        Exemplo("compras-renata", RENATA, TaskType.SEC_COMPRAS_ADICIONAR, {"itens": ["leite", "frutas"]}),
        Exemplo("lembrete-renata", RENATA, TaskType.SEC_LEMBRETE_CRIAR,
                {"texto": "pagar o aluguel", "quando": as_(2, 8)}),
    ]


def espaco_pessoal(cliente, usuario_id: str) -> str:
    """O espaço pessoal da pessoa. No banco do demo, o gatilho do 010_corpo.sql já criou; senão (testes), cria."""
    membros = cliente.selecionar("membros", {"usuario": usuario_id, "papel": "dono"})
    ids = [m["espaco"] for m in membros]
    pessoais = cliente.selecionar("espacos", {"id": ("in", ids), "tipo": "pessoal"}, limite=1) if ids else []
    if pessoais:
        return pessoais[0]["id"]
    novo = str(uuid.uuid4())   # o id vem daqui (o banco também geraria; o Supabase falso dos testes, não)
    cliente.inserir("espacos", {"id": novo, "tipo": "pessoal", "nome": "Pessoal", "criado_por": usuario_id})
    cliente.inserir("membros", {"espaco": novo, "usuario": usuario_id, "papel": "dono"})
    return novo


def semear(armazem, relogio: Callable[[], datetime], fuso) -> list[TaskRequest]:
    """Cria (ou acha, se já existem) os pedidos de exemplo. Devolve os pedidos, na ordem da lista."""
    cliente = armazem.cliente
    agora = relogio()
    espacos = {p.usuario_id: espaco_pessoal(cliente, p.usuario_id) for p in PESSOAS}
    for p in PESSOAS:   # a conta Google de exemplo aparece em /v1/integracoes como conectada
        cliente.inserir("conexoes", {"dono": p.usuario_id, "espaco": espacos[p.usuario_id], "provedor": "google",
                                     "conta_exibicao": f"{p.nome} (conta de exemplo do demo)",
                                     "escopos": ["agenda", "gmail.leitura"]}, conflito_ignorar=True)
    criados = []
    for ex in exemplos(agora.astimezone(fuso).date(), fuso):
        criados.append(armazem.estado.criar(
            ex.tipo, ex.payload, ORIGEM, agora, chave_idempotencia=f"demo:{ex.chave}",
            dono=ex.pessoa.usuario_id, espaco=espacos[ex.pessoa.usuario_id]))
    return criados


__all__ = ["semear", "exemplos", "espaco_pessoal", "ORIGEM", "TEXTO_P2", "Exemplo"]
