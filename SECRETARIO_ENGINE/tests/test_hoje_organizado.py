"""📋 HOJE (pedido da Renata, 30/11/2026): tarefas e compras na mesma tela, por estado, com símbolos fixos."""
from datetime import date

from app.core.contracts import Status


def _pedir(m, frase):
    d = m.roteador.decidir(frase)
    req = m.estado.criar(d.task_type, d.payload, origem="cli", quando=m.relogio())
    for _ in range(6):
        m.orquestrador.ciclo()
    r = m.estado.carregar(req.request_id)
    assert r.status is Status.COMPLETED, (frase, r.error)


def test_hoje_mostra_tarefas_e_compras_separadas_por_estado(motor, relogio):  # relógio: terça 24/11 21:00
    for f in ["anota pagar o boleto", "/lembrete 23h tirar a roupa", "/lembrete 27/11 15h dentista",
              "anota levar o lixo", "fiz o lixo", "comprar leite e banana", "acabou o detergente"]:
        _pedir(motor, f)
    motor.lista.adicionar(["devolver livro"], date(2026, 11, 22), "REQ-X", relogio())
    t = motor.roteador.decidir("📋 Hoje").texto
    assert t.startswith("📋 Seu dia · terça, 24/11")
    assert "⚠️ ATRASADAS · 1\n   ☐ devolver livro  ‹desde 22/11›" in t
    assert "☐ PENDENTES DE HOJE · 1\n   ☐ pagar o boleto" in t
    assert "◷ AGENDADAS · 2\n   ◷ 23:00  tirar a roupa\n   ◷ 27/11 15:00  dentista" in t
    assert "☑️ CONCLUÍDAS HOJE · 1\n   ☑️ levar o lixo" in t
    assert "🛒 COMPRAS · 3 itens" in t and "🥬 banana" in t and "🧀 leite" in t and "🧽 detergente" in t
    # a ordem dos blocos é sempre a mesma
    ordem = ["ATRASADAS", "PENDENTES", "AGENDADAS", "CONCLUÍDAS", "COMPRAS"]
    assert [t.index(x) for x in ordem] == sorted(t.index(x) for x in ordem)


def test_hora_que_passou_fica_marcada(motor, relogio):
    _pedir(motor, "/lembrete 23h tirar a roupa")
    relogio.andar(hours=2, minutes=30)  # 23:30 do mesmo dia
    assert "◷ 23:00  tirar a roupa  ⏰ passou" in motor.roteador.decidir("hoje").texto


def test_dia_vazio_e_so_compras(motor):
    t = motor.roteador.decidir("hoje").texto
    assert "✨ Nenhuma tarefa por enquanto." in t and "COMPRAS" not in t
    _pedir(motor, "comprar pão")
    t = motor.roteador.decidir("hoje").texto
    assert "✨ Nenhuma tarefa por enquanto." in t and "🛒 COMPRAS · 1 item" in t
