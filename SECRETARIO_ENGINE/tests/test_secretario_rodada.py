"""F5, Tarefa 7: rodada de avisos no servidor (Supabase de mentira, push de mentira)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.registros import RegistrosSupabase
from app.nuvem.postgrest import ClientePostgrest
from app.secretario.rodada_avisos import RodadaAvisos, rodar_avisos
from tests.armazens import A, B, E, E2
from tests.fakes.postgrest_falso import PostgrestFalso

SP = ZoneInfo("America/Sao_Paulo")


def sp(dia, h, m=0):
    return datetime(2026, 12, dia, h, m, tzinfo=SP)


class Push:
    def __init__(self, falha=None, aparelhos=1):
        self.enviados, self.falha, self.aparelhos = [], falha, aparelhos

    def avisar(self, dono, titulo, texto, dados=None):
        if self.falha:
            raise self.falha
        self.enviados.append((dono, titulo))
        return self.aparelhos


@pytest.fixture
def base():
    falso = PostgrestFalso()
    cliente = ClientePostgrest("https://x.supabase.co", "chave", transporte=falso)
    return falso, cliente, RegistrosSupabase(cliente)


def lembrete(falso, dono=A, espaco=E, quando=sp(5, 9), texto="dentista", tipo="lembrete", rep=None, id_=None):
    linha = {"id": id_ or len(falso.tabela("lembretes")) + 1, "dono": dono, "espaco": espaco, "request_id": "R",
             "ordem": len(falso.tabela("lembretes")), "texto": texto, "tipo": tipo, "quando": quando.isoformat(),
             "repeticao": rep, "ativo": True}
    falso.tabela("lembretes").append(linha)
    return linha


def conta(falso, venc="2026-12-10", dono=A, espaco=E):
    falso.tabela("contas").append({"id": 1, "dono": dono, "espaco": espaco, "request_id": "C", "ordem": 0,
                                   "descricao": "luz", "centavos": 15000, "vencimento": venc, "paga": False})


def test_rodada_envia_e_grava_uma_vez(base):
    falso, cliente, reg = base
    lembrete(falso)
    push = Push()
    assert rodar_avisos(cliente, push, reg, sp(5, 9, 1)) == 1
    assert push.enviados == [(A, "⏰ dentista")]
    assert rodar_avisos(cliente, push, reg, sp(5, 9, 2)) == 0          # não repete
    env = falso.tabela("avisos_enviados")
    assert len(env) == 1 and env[0]["situacao"] == "enviado" and env[0]["dono"] == A
    op = falso.tabela("registro_operacao")[-1]
    assert op["situacao"] == "ok" and op["resumo"] == "⏰ dentista" and op["op_id"].startswith("AVISO-lembrete-")
    assert falso.tabela("lembretes")[0]["ativo"] is False              # uma vez só: depois de avisar, desliga


def test_dois_servidores_nao_duplicam(base):
    falso, cliente, reg = base
    lembrete(falso)
    p1, p2 = Push(), Push()
    rodar_avisos(cliente, p1, reg, sp(5, 9, 1))
    rodar_avisos(ClientePostgrest("https://x.supabase.co", "chave", transporte=falso), p2, reg, sp(5, 9, 1))
    assert len(p1.enviados) + len(p2.enviados) == 1


def test_grava_antes_de_mandar(base):
    falso, cliente, reg = base
    lembrete(falso)
    falso.tabela("avisos_enviados").append({"id": 9, "dono": A, "espaco": E, "item_tipo": "lembrete", "item_id": 1,
                                            "marco": "hora", "alvo": "2026-12-05", "situacao": "enviado",
                                            "enviado_em": sp(4, 1).isoformat()})   # outro servidor já mandou
    push = Push()
    rodar_avisos(cliente, push, reg, sp(5, 9, 1))
    assert push.enviados == []


def test_push_falhou_aparece_na_central(base):
    falso, cliente, reg = base
    lembrete(falso)
    push = Push(falha=RuntimeError("firebase fora"))
    assert rodar_avisos(cliente, push, reg, sp(5, 9, 1)) == 0
    op = falso.tabela("registro_operacao")[-1]
    assert op["situacao"] == "falhou" and "dentista" in op["resumo"]
    assert rodar_avisos(cliente, Push(), reg, sp(5, 9, 2)) == 0        # não tenta de novo (evita duplicado)


def test_sem_celular_cadastrado_anota_falhou(base):
    falso, cliente, reg = base
    lembrete(falso)
    rodar_avisos(cliente, Push(aparelhos=0), reg, sp(5, 9, 1))
    assert falso.tabela("registro_operacao")[-1]["situacao"] == "falhou"
    rodar_avisos(cliente, None, reg, sp(5, 9, 1))   # aviso no celular desligado: não quebra


def test_recorrente_reagenda(base):
    falso, cliente, reg = base
    lembrete(falso, quando=sp(7, 7), texto="academia", rep={"hora": "07:00", "dias": [0, 2]})   # 07/12 = segunda
    push = Push()
    rodar_avisos(cliente, push, reg, sp(7, 7, 0))
    l = falso.tabela("lembretes")[0]
    assert l["ativo"] is True and datetime.fromisoformat(l["quando"]) == sp(9, 7)              # quarta
    rodar_avisos(cliente, push, reg, sp(9, 7, 0))
    assert len(push.enviados) == 2


def test_remedio_e_perdido(base):
    falso, cliente, reg = base
    lembrete(falso, quando=sp(5, 23), texto="dipirona", tipo="remedio")
    push = Push()
    rodar_avisos(cliente, push, reg, sp(5, 22, 45))
    assert push.enviados == [(A, "💊 Em 15 min: dipirona")]
    # servidor caiu e só voltou 7 h depois: o "agora" é gravado como perdido e não é mandado
    rodar_avisos(cliente, push, reg, sp(6, 6, 1))
    assert len(push.enviados) == 1
    assert {x["marco"]: x["situacao"] for x in falso.tabela("avisos_enviados")} == {"15min": "enviado",
                                                                                      "agora": "perdido"}
    assert falso.tabela("lembretes")[0]["ativo"] is False


def test_usuario_a_nao_recebe_aviso_de_b(base):
    falso, cliente, reg = base
    lembrete(falso, dono=B, espaco=E2, texto="coisa de B")
    conta(falso, dono=B, espaco=E2)
    push = Push()
    rodar_avisos(cliente, push, reg, sp(9, 12))
    assert {d for d, _t in push.enviados} == {B}
    assert all(x["dono"] == B and x["espaco"] == E2 for x in falso.tabela("avisos_enviados"))


def test_conta_respeita_silencio_e_preferencia(base):
    falso, cliente, reg = base
    conta(falso)
    push = Push()
    rodar_avisos(cliente, push, reg, sp(9, 2))
    assert push.enviados == []
    rodar_avisos(cliente, push, reg, sp(9, 6))
    assert push.enviados == [(A, "💡 Conta luz vence amanhã (10/12)")]
    falso.tabela("preferencias_avisos").append({"dono": A, "fuso": "America/Sao_Paulo", "silencio_inicio": "22:00",
                                                "silencio_fim": "06:00", "desligados": ["conta"]})
    rodar_avisos(cliente, push, reg, sp(10, 12))
    assert len(push.enviados) == 1


def test_aniversario(base):
    falso, cliente, reg = base
    falso.tabela("aniversarios").append({"id": 3, "dono": A, "espaco": E, "request_id": "N", "ordem": 0,
                                         "nome": "mãe", "dia": 20, "mes": 12, "ano": None})
    push = Push()
    rodar_avisos(cliente, push, reg, sp(13, 9))
    assert push.enviados == [(A, "🎂 Aniversário de mãe esta semana (20/12)")]


def test_erro_na_rodada_nao_derruba(base):
    falso, cliente, reg = base
    lembrete(falso, dono=A)
    lembrete(falso, dono=B, espaco=E2, texto="de B")
    falso.tabela("preferencias_avisos").append({"dono": A, "fuso": "Fuso/Inexistente", "silencio_inicio": "22:00",
                                                "silencio_fim": "06:00", "desligados": []})
    push = Push()
    rodar_avisos(cliente, push, reg, sp(5, 9, 1))   # fuso torto de A usa o padrão; B segue normal
    assert {d for d, _t in push.enviados} == {A, B}
    falso.fora_do_ar = True
    assert rodar_avisos(cliente, push, reg, sp(5, 9, 2)) == 0   # banco fora: 0, sem levantar


def test_rodada_espera_30s_entre_voltas(base):
    falso, cliente, reg = base
    relogio = [sp(5, 9, 1)]
    seg = [0.0]
    r = RodadaAvisos(cliente, lambda: None, reg, lambda: relogio[0], monotonic=lambda: seg[0])
    lembrete(falso)
    r()
    lembrete(falso, quando=sp(5, 9, 1), texto="outro")
    r()                                  # menos de 30 s: não roda
    assert len(falso.tabela("avisos_enviados")) == 1
    seg[0] = 31.0
    r()
    assert len(falso.tabela("avisos_enviados")) == 2
