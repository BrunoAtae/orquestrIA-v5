"""Modo demo: as peças falsas (passe, transporte, login, Google), as travas e os arquivos do docker compose.

O teste de ponta a ponta (o roteiro guiado inteiro, em processo) fica em test_demo_ponta_a_ponta.py.
"""
import base64
import hashlib
import hmac
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.api.login_nuvem import LoginErro
from app.config import ConfigErro, carregar_config
from app.demo import google as gdemo
from app.demo.dados import ORIGEM, exemplos
from app.demo.login import ALEX, PESSOAS, RENATA, LoginDemo
from app.demo.passe import MINIMO_SEGREDO, assinar, passe_servico
from app.demo.servidor import ARQUIVO_CONFIG, conferir_ambiente, esperar_e_semear
from app.demo.transporte import RedeDesligada, TransporteDemo
from app.integrations.google_nuvem import google_do_usuario
from app.integrations.nuvem_comum import IntegracaoErro

RAIZ = Path(__file__).resolve().parents[2]
SEGREDO = "s" * MINIMO_SEGREDO
SP = ZoneInfo("America/Sao_Paulo")


def _b64d(t: str) -> bytes:
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


# ---------------------------------------------------------------- passe (JWT do service_role)
def test_passe_e_um_jwt_hs256_conferivel():
    passe = passe_servico(SEGREDO, agora=1_000_000)
    cabeca, corpo, assinatura = passe.split(".")
    assert json.loads(_b64d(cabeca)) == {"alg": "HS256", "typ": "JWT"}
    decl = json.loads(_b64d(corpo))
    assert decl["role"] == "service_role" and decl["iat"] == 1_000_000 and decl["exp"] > decl["iat"]
    esperado = hmac.new(SEGREDO.encode(), f"{cabeca}.{corpo}".encode(), hashlib.sha256).digest()
    assert _b64d(assinatura) == esperado


def test_passe_recusa_segredo_curto():
    with pytest.raises(ValueError):
        assinar({"role": "service_role"}, "curto")


def test_passe_muda_com_o_segredo():
    assert passe_servico(SEGREDO, agora=1) != passe_servico("t" * MINIMO_SEGREDO, agora=1)


# ---------------------------------------------------------------- transporte: só o PostgREST local
def test_transporte_tira_o_prefixo_do_supabase():
    vistos = []
    t = TransporteDemo("http://postgrest:3000", interno=lambda m, u, c, b: (vistos.append((m, u)), (200, b"[]"))[1])
    assert t("GET", "http://postgrest:3000/rest/v1/pedidos?select=*", {}, None) == (200, b"[]")
    t("POST", "http://postgrest:3000/rest/v1/rpc/novo_request_id", {}, b"{}")
    assert vistos == [("GET", "http://postgrest:3000/pedidos?select=*"),
                      ("POST", "http://postgrest:3000/rpc/novo_request_id")]


@pytest.mark.parametrize("url", [
    "https://exemplo.supabase.co/rest/v1/pedidos",        # outro host
    "http://postgrest:3000/auth/v1/user",                  # Auth do Supabase
    "http://postgrest:3000/storage/v1/object/entregas/x",  # Storage
    "https://www.googleapis.com/calendar/v3/x",            # Google
    "https://api.anthropic.com/v1/messages",               # IA
    "http://postgrest:3000/rest/v1x/pedidos",              # prefixo parecido
    "https://postgrest:3000/rest/v1/pedidos",              # outro esquema
])
def test_transporte_recusa_qualquer_outra_rede(url):
    chamado = []
    t = TransporteDemo("http://postgrest:3000", interno=lambda *a: chamado.append(a))
    with pytest.raises(RedeDesligada):
        t("GET", url, {}, None)
    assert not chamado and len(t.recusados) == 1
    assert isinstance(RedeDesligada("x"), OSError)   # o servidor trata como "fora do ar", não como bug


def test_transporte_recusa_endereco_invalido():
    with pytest.raises(ValueError):
        TransporteDemo("postgrest:3000")


# ---------------------------------------------------------------- login falso
def test_login_demo():
    login = LoginDemo()
    assert login.usuario("demo-alex") == ALEX.usuario_id
    assert login.usuario(" demo-renata ") == RENATA.usuario_id
    with pytest.raises(LoginErro) as e:
        login.usuario("")
    assert e.value.codigo == "sem_login"
    with pytest.raises(LoginErro) as e:
        login.usuario("chave-servico-qualquer")
    assert e.value.codigo == "login_vencido"


def test_pessoas_do_login_sao_as_do_banco():
    sql = (RAIZ / "demo/sql/90_usuarios_demo.sql").read_text(encoding="utf-8")
    for p in PESSOAS:
        assert p.usuario_id in sql
    assert len({p.usuario_id for p in PESSOAS}) == len({p.passe for p in PESSOAS}) == 2


# ---------------------------------------------------------------- travas do ambiente
def test_ambiente_exige_segredo():
    with pytest.raises(ConfigErro, match="ORQUESTRIA_DEMO_JWT"):
        conferir_ambiente({})
    with pytest.raises(ConfigErro):
        conferir_ambiente({"ORQUESTRIA_DEMO_JWT": "curto"})


def test_ambiente_padrao_e_o_postgrest_do_compose():
    assert conferir_ambiente({"ORQUESTRIA_DEMO_JWT": SEGREDO}) == ("http://postgrest:3000", SEGREDO)
    assert conferir_ambiente({"ORQUESTRIA_DEMO_JWT": SEGREDO, "ORQUESTRIA_DEMO_POSTGREST": "http://127.0.0.1:3000/"}
                             )[0] == "http://127.0.0.1:3000"


@pytest.mark.parametrize("url", ["https://abcdefgh.supabase.co", "https://x.supabase.in", "https://supabase.co",
                                 "nao-e-url"])
def test_ambiente_recusa_supabase_de_verdade(url):
    with pytest.raises(ConfigErro):
        conferir_ambiente({"ORQUESTRIA_DEMO_JWT": SEGREDO, "ORQUESTRIA_DEMO_POSTGREST": url})


def test_rodar_demo_sem_segredo_sai_com_2(capsys):
    from app.demo.servidor import rodar_demo
    assert rodar_demo({}) == 2
    assert "ORQUESTRIA_DEMO_JWT" in capsys.readouterr().err


def test_main_conhece_o_comando_demo(monkeypatch):
    import main
    chamado = []
    monkeypatch.setattr("app.demo.servidor.rodar_demo", lambda: chamado.append(1) or 0)
    assert main.main(["demo"]) == 0 and chamado == [1]


def test_esperar_e_semear_tenta_de_novo_ate_o_banco_ligar(monkeypatch):
    from app.core.state_manager import EstadoErro
    tentativas, pausas = [], []

    def semear_falso(armazem, relogio, fuso):
        tentativas.append(1)
        if len(tentativas) < 3:
            raise EstadoErro("banco ainda subindo")
        return ["ok"]

    monkeypatch.setattr("app.demo.servidor.semear", semear_falso)
    assert esperar_e_semear(None, None, SP, tentativas=5, pausa_s=0.5, dormir=pausas.append) == ["ok"]
    assert len(tentativas) == 3 and pausas == [0.5, 0.5]


def test_esperar_e_semear_desiste_com_erro(monkeypatch):
    from app.core.state_manager import EstadoErro

    def sempre_falha(*_a):
        raise EstadoErro("sem banco")

    monkeypatch.setattr("app.demo.servidor.semear", sempre_falha)
    with pytest.raises(EstadoErro):
        esperar_e_semear(None, None, SP, tentativas=2, pausa_s=0, dormir=lambda _s: None)


# ---------------------------------------------------------------- Google falso
def _relogio():
    return datetime(2026, 12, 4, 8, 0, tzinfo=SP)


def test_agenda_demo_tem_eventos_de_hoje_e_cria_sem_duplicar():
    agenda, gmail = gdemo.ConectorDemo(_relogio).google_do_usuario(ALEX.usuario_id, "esp", "America/Sao_Paulo")
    hoje = agenda.eventos(datetime(2026, 12, 4, 0, 0, tzinfo=SP), datetime(2026, 12, 5, 0, 0, tzinfo=SP))
    titulos = [e["summary"] for e in hoje]
    assert titulos[0] == "Reunião de planejamento da semana" and "Academia" in titulos
    ini = datetime(2026, 12, 6, 15, 0, tzinfo=SP)
    a = agenda.criar("ev-demo-1", "Teste", ini, ini + timedelta(hours=1))
    b = agenda.criar("ev-demo-1", "Teste", ini, ini + timedelta(hours=1))
    assert not a.get("_ja_existia") and b.get("_ja_existia")
    assert agenda.evento("ev-demo-1")["summary"] == "Teste"
    with pytest.raises(IntegracaoErro):
        agenda.evento("nao-existe")


def test_gmail_demo_traz_o_golpe_como_dado():
    _, gmail = gdemo.ConectorDemo(_relogio).google_do_usuario(ALEX.usuario_id, "esp")
    caixa = gmail.caixa("newer_than:1d", 20)
    assert any(gdemo.ASSUNTO_GOLPE in (m.get("assunto") or m.get("subject") or "") for m in caixa)
    assert len(gmail.caixa("", 2)) == 2


def test_conector_demo_cada_dono_tem_a_sua_conta_e_nada_de_oauth():
    from app.integrations.oauth_web import OAuthErro
    c = gdemo.ConectorDemo(_relogio)
    assert c.ligado("google") and not c.ligado("telegram")
    a1, _ = c.google_do_usuario(ALEX.usuario_id, "e1")
    a2, _ = c.google_do_usuario(ALEX.usuario_id, "e1")
    b1, _ = c.google_do_usuario(RENATA.usuario_id, "e2")
    assert a1 is a2 and a1 is not b1
    with pytest.raises(OAuthErro):
        c.url_conectar(ALEX.usuario_id, "e1", "google")
    assert c.desconectar(ALEX.usuario_id, "e1", "google") == 0


def test_gancho_do_google_nuvem_usa_a_fabrica_do_conector():
    c = gdemo.ConectorDemo(_relogio)
    agenda, gmail = google_do_usuario(c, ALEX.usuario_id, "e1")
    assert isinstance(agenda, gdemo.AgendaDemo) and isinstance(gmail, gdemo.GmailDemo)


# ---------------------------------------------------------------- dados de exemplo
def test_exemplos_cobrem_p1_e_p2_e_as_duas_pessoas():
    ex = exemplos(date(2026, 12, 4), SP)
    tipos = {e.tipo for e in ex}
    assert {"sec_lembrete_criar", "sec_conta_criar", "sec_compras_adicionar", "test_approval"} <= tipos
    assert {e.pessoa for e in ex} == set(PESSOAS)
    assert len({e.chave for e in ex}) == len(ex)   # cada exemplo tem a sua chave de idempotência
    assert ORIGEM == "demo"   # não é "chat": o freio do P2 sempre pede o OK


# ---------------------------------------------------------------- configuração e arquivos do compose
def test_config_demo_carrega_e_so_liga_modulos_da_nuvem():
    from app.modulos import CATALOGO
    from app.motor import modulos_ligados
    cfg = carregar_config(ARQUIVO_CONFIG)
    nomes = {c.nome for c in modulos_ligados(cfg, CATALOGO)}
    assert nomes and nomes <= {"secretario_nuvem", "integracoes_nuvem"}
    assert cfg.dados["estado_backend"] == "supabase" and not cfg.dados["acesso_ao_pc"]
    # igual à produção: o P2 digitado pela própria pessoa no chat é liberado; o de outra origem (como os exemplos,
    # origem "demo") continua parando no freio. O roteiro e o teste de ponta a ponta conferem esse freio.
    assert cfg.dados["p2_autoaprovado"] == carregar_config(ARQUIVO_CONFIG.with_name("config.nuvem.exemplo.toml")
                                                           ).dados["p2_autoaprovado"]
    assert "maestro" in cfg.dados["modulos_desligados"]


def test_config_demo_entra_na_imagem():
    linhas = (RAIZ / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "!SECRETARIO_ENGINE/config.demo.toml" in linhas
    assert linhas.index("!SECRETARIO_ENGINE/config.demo.toml") > linhas.index("SECRETARIO_ENGINE/**/*.toml")


def test_compose_usa_a_imagem_do_ci_e_so_abre_porta_local():
    compose = (RAIZ / "compose.yaml").read_text(encoding="utf-8")
    ci = (RAIZ / ".github/workflows/testes.yml").read_text(encoding="utf-8")
    assert "image: pgvector/pgvector:pg16" in compose and "pgvector/pgvector:pg16" in ci
    assert '"127.0.0.1:${ORQUESTRIA_DEMO_PORTA:-8080}:8080"' in compose
    import re
    assert not re.search(r"https?://\S*(supabase\.(co|in|net)|railway\.app)", compose)


def test_init_do_banco_aplica_todas_as_migracoes():
    script = (RAIZ / "demo/initdb/10_orquestria.sh").read_text(encoding="utf-8")
    assert "/migracoes/0*.sql" in script and "00_supabase_local.sql" in script and "90_usuarios_demo.sql" in script
    assert sorted((RAIZ / "SECRETARIO_ENGINE/nuvem").glob("0*.sql")), "sem migrações para o demo aplicar"


def test_painel_nunca_injeta_html():
    html = (RAIZ / "SECRETARIO_ENGINE/app/demo/painel.html").read_text(encoding="utf-8")
    for proibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert proibido not in html


_NOMES_PROIBIDOS = {
    "ef2e1642e23e2a132ef96037d4611d53c711a8bd1301aee2d603304f82fc4251",
    "0c37b49fe2f29cee236ccf41fdfd0c2d0a91b4c96cc3c1163915de872b340ea7",
    "9ef100006f200f87ab417abbd87c2eeee16e6f1e491c2337c082411a2cadad6d",
    "deae47650a3a03e1a044391d71a1ae0909318986a68a49229fbdbc8a31d71d53",
}


def test_demo_sem_dado_pessoal_nem_segredo_real():
    arquivos = [RAIZ / "compose.yaml", RAIZ / "demo.sh", RAIZ / "Makefile", RAIZ / "SECRETARIO_ENGINE/config.demo.toml",
                *(RAIZ / "demo").rglob("*.*"), *(RAIZ / "SECRETARIO_ENGINE/app/demo").glob("*.*")]
    for arq in arquivos:
        if arq.suffix in (".pyc",):
            continue
        texto = arq.read_text(encoding="utf-8").lower()
        for termo in ("railway.app", "sk-ant-", "@gmail.com"):
            assert termo not in texto, f"{termo!r} em {arq}"
        # nomes reais que não podem aparecer: conferidos pelo SHA-256 de cada palavra, para o nome não ficar escrito aqui
        for palavra in set(re.findall(r"[a-zà-ú]+", texto)):
            assert hashlib.sha256(palavra.encode("utf-8")).hexdigest() not in _NOMES_PROIBIDOS, f"nome real em {arq}"
