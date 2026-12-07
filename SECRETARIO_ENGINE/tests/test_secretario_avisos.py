"""F5, Tarefa 2: motor de avisos puro (marcos, silêncio, sem repetir). Relógio fixo, sem banco."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.secretario.avisos import (FURAM_SILENCIO, JANELA_ATRASO, ItemAvisavel, Preferencias, avisos_devidos,
                                   em_silencio)

SP = ZoneInfo("America/Sao_Paulo")
MANAUS = ZoneInfo("America/Manaus")
P = Preferencias(fuso=SP, silencio_inicio=time(22, 0), silencio_fim=time(6, 0))


def sp(dia, mes, h, m=0, ano=2026):
    return datetime(ano, mes, dia, h, m, tzinfo=SP)


def d(dia, mes, ano=2026):
    return date(ano, mes, dia)


def conta(venc, id_=1, titulo="luz"):
    return ItemAvisavel("conta", id_, titulo, venc)


def remedio(quando, id_=2, titulo="dipirona"):
    return ItemAvisavel("remedio", id_, titulo, quando)


def lembrete(quando, id_=3, titulo="ligar pro contador"):
    return ItemAvisavel("lembrete", id_, titulo, quando)


def aniversario(quando, id_=4, titulo="mãe"):
    return ItemAvisavel("aniversario", id_, titulo, quando)


def marcos(itens, agora, prefs=P, ja=frozenset()):
    return [a.marco for a in avisos_devidos(itens, agora, prefs, set(ja))]


def test_constantes():
    assert FURAM_SILENCIO == frozenset({"lembrete", "remedio"})
    assert JANELA_ATRASO == timedelta(hours=6)


def test_conta_tres_marcos():
    item = [conta(venc=d(10, 12))]
    assert marcos(item, sp(2, 12, 12)) == []                      # faltam 8 dias: cedo
    for dia in range(3, 9):                                        # faltam 7..2
        assert marcos(item, sp(dia, 12, 12)) == ["semana"], dia
    assert marcos(item, sp(9, 12, 12)) == ["amanha"]
    assert marcos(item, sp(10, 12, 12)) == ["hoje"]
    assert marcos(item, sp(11, 12, 12)) == []                      # já venceu: não é aviso de antecedência
    # 1 aviso por marco: o "semana" mandado no dia 3 não volta no dia 5
    av = avisos_devidos(item, sp(3, 12, 12), P, set())[0]
    assert marcos(item, sp(5, 12, 12), ja={(av.item_tipo, av.item_id, av.marco, av.alvo)}) == []
    assert av.alvo == d(10, 12) and "vence esta semana (10/12)" in av.texto


def test_antecedencia_espera_fim_do_silencio():
    assert avisos_devidos([conta(venc=d(10, 12))], agora=sp(9, 12, 2, 0), prefs=P, ja_enviados=set()) == []
    assert [a.marco for a in avisos_devidos([conta(venc=d(10, 12))], agora=sp(9, 12, 6, 0), prefs=P,
                                            ja_enviados=set())] == ["amanha"]
    assert avisos_devidos([conta(venc=d(10, 12))], agora=sp(9, 12, 22, 30), prefs=P, ja_enviados=set()) == []


def test_remedio_fura_silencio():
    av = avisos_devidos([remedio(quando=sp(5, 12, 23, 0))], agora=sp(5, 12, 22, 45), prefs=P, ja_enviados=set())
    assert [a.marco for a in av] == ["15min"]
    assert av[0].texto == "💊 Em 15 min: dipirona"
    assert marcos([remedio(quando=sp(5, 12, 23, 0))], sp(5, 12, 22, 44)) == []
    agora = avisos_devidos([remedio(quando=sp(5, 12, 23, 0))], sp(5, 12, 23, 0), P,
                           {("remedio", 2, "15min", d(5, 12))})
    assert [(a.marco, a.texto) for a in agora] == [("agora", "💊 Agora: dipirona")]


def test_remedio_15min_atrasado_vira_perdido_quando_ja_e_hora():
    av = avisos_devidos([remedio(quando=sp(5, 12, 23, 0))], sp(5, 12, 23, 5), P, set())
    assert [(a.marco, a.perdido) for a in av] == [("15min", True), ("agora", False)]


def test_lembrete_fura_silencio_e_texto():
    av = avisos_devidos([lembrete(quando=sp(5, 12, 23, 30))], sp(5, 12, 23, 30), P, set())
    assert [(a.marco, a.texto, a.alvo) for a in av] == [("hora", "⏰ ligar pro contador", d(5, 12))]


def test_nao_repete():
    item = [lembrete(quando=sp(5, 12, 9))]
    assert marcos(item, sp(5, 12, 9, 1), ja={("lembrete", 3, "hora", d(5, 12))}) == []
    assert marcos([conta(venc=d(10, 12))], sp(9, 12, 12), ja={("conta", 1, "amanha", d(10, 12))}) == []


def test_aniversario_mes_semana_hoje():
    item = [aniversario(quando=d(20, 12))]
    assert marcos(item, sp(30, 11, 12)) == []                       # mês anterior
    assert marcos(item, sp(1, 12, 9)) == ["mes"]                    # dia 1º do mês
    assert marcos(item, sp(5, 12, 9)) == ["mes"]                    # cadastrou depois do dia 1º: ainda avisa
    assert marcos(item, sp(13, 12, 9)) == ["semana"]                # faltam 7
    assert marcos(item, sp(19, 12, 9)) == ["semana"]                # falta 1
    av = avisos_devidos(item, sp(20, 12, 9), P, set())
    assert [(a.marco, a.texto) for a in av] == [("hoje", "🎂 Hoje é aniversário de mãe")]
    assert "este mês (20/12)" in avisos_devidos(item, sp(1, 12, 9), P, set())[0].texto


def test_silencio_vira_meia_noite():
    assert em_silencio(sp(5, 12, 0, 30), P) and not em_silencio(sp(5, 12, 6, 0), P)
    assert em_silencio(sp(5, 12, 22, 0), P) and not em_silencio(sp(5, 12, 21, 59), P)
    tarde = Preferencias(fuso=SP, silencio_inicio=time(13, 0), silencio_fim=time(14, 0))
    assert em_silencio(sp(5, 12, 13, 30), tarde) and not em_silencio(sp(5, 12, 23, 0), tarde)
    sem = Preferencias(fuso=SP, silencio_inicio=time(0, 0), silencio_fim=time(0, 0))
    assert not em_silencio(sp(5, 12, 3, 0), sem)


def test_fuso_do_usuario_respeitado():
    pm = Preferencias(fuso=MANAUS, silencio_inicio=time(22, 0), silencio_fim=time(6, 0))
    item = [lembrete(quando=datetime(2026, 12, 5, 9, 0, tzinfo=MANAUS))]
    assert marcos(item, sp(5, 12, 9, 59), pm) == []
    assert marcos(item, sp(5, 12, 10, 0), pm) == ["hora"]            # 09:00 em Manaus = 10:00 em São Paulo
    # silêncio no fuso do usuário: 06:30 em SP = 05:30 em Manaus (ainda silêncio lá)
    assert marcos([conta(venc=d(6, 12))], sp(5, 12, 6, 30), pm) == []
    assert marcos([conta(venc=d(6, 12))], sp(5, 12, 7, 0), pm) == ["amanha"]


def test_volta_depois_de_queda_ate_6h():
    item = [lembrete(quando=sp(5, 12, 8, 0))]
    av = avisos_devidos(item, sp(5, 12, 13, 59), P, set())
    assert [(a.marco, a.perdido) for a in av] == [("hora", False)]
    av = avisos_devidos(item, sp(5, 12, 14, 1), P, set())
    assert [(a.marco, a.perdido) for a in av] == [("hora", True)]


def test_tipo_desligado_nao_avisa():
    sem_conta = Preferencias(fuso=SP, silencio_inicio=time(22, 0), silencio_fim=time(6, 0),
                             desligados=frozenset({"conta"}))
    assert marcos([conta(venc=d(10, 12))], sp(9, 12, 12), sem_conta) == []
    assert marcos([lembrete(quando=sp(9, 12, 12))], sp(9, 12, 12), sem_conta) == ["hora"]


def test_varios_itens_em_ordem():
    itens = [conta(venc=d(10, 12)), lembrete(quando=sp(9, 12, 11)), aniversario(quando=d(9, 12))]
    assert sorted(marcos(itens, sp(9, 12, 12))) == ["amanha", "hoje", "hora"]
