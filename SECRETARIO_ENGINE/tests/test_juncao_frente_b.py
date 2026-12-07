"""Junção da Frente B (F2, F6, F8) no servidor da nuvem (F1, F3, F5).

Nenhuma IA real: o Gateway usa a TomadaFalsa. Supabase e login de mentira; API, motor, aprovação e Central de verdade.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.core.contracts import Status, TaskType
from app.core.registros import RegistrosMemoria, RegistrosSupabase
from app.gateway import LivroMemoria, LivroSobreRegistros
from app.gateway.cota import CotaMaestro
from app.gateway.gateway import Gateway
from app.gateway.tomadas import TomadaFalsa
from app.gateway.trava import TravaAbuso
from app.juncao_nuvem import arquivo_do_gateway, montar_gateway_nuvem, montar_memoria_nuvem
from app.maestro.entregas import EntregasMemoria
from app.maestro.tarefas import dono_do
from app.nuvem.postgrest import ClientePostgrest
from app.secretario.conversa import pedido_ao_maestro
from app.servidor_nuvem import a_cada, montar_nuvem
from tests.fakes.postgrest_falso import PostgrestFalso
from tests.nuvem_api import ENV, HA, HB, A, B, E, LoginFalso, Relogio, cfg_nuvem, semear_espacos
from tests.test_gateway_montar import PRECOS, preparar
from tests.test_maestro_equipe_fluxo import MODELOS, PRECOS as TABELA, Roteiro, parte

UTC = timezone.utc


# ------------------------------------------------------------------ F1 ↔ F2: custo com papel e somas
def test_registros_memoria_somam_por_dono_papel_e_data():
    reg = RegistrosMemoria()
    reg.custo("REQ-1", A, E, "api", "haiku", 10, 2, 100, papel="secretario")
    reg.custo("REQ-2", A, E, "api", "opus", 10, 2, 900, papel="maestro_planejador")
    reg.custo("REQ-3", B, E, "api", "opus", 10, 2, 50, papel="maestro_planejador")
    ontem = datetime.now(UTC) - timedelta(days=1)
    assert reg.consumo_micro_usd(A, ontem, {"maestro_planejador"}) == 900
    assert reg.consumo_micro_usd(None, ontem, {"maestro_planejador"}) == 950
    assert reg.consumo_micro_usd(A, ontem) == 1000
    assert reg.chamadas(A, ontem, {"secretario"}) == 1
    assert reg.chamadas(A, datetime.now(UTC) + timedelta(minutes=1), {"secretario"}) == 0


def test_registros_supabase_gravam_papel_e_somam_no_banco():
    falso = PostgrestFalso()
    reg = RegistrosSupabase(ClientePostgrest(ENV["SUPABASE_URL"], ENV["SUPABASE_CHAVE_SERVICO"], falso))
    reg.custo("REQ-1", A, E, "api", "haiku", 10, 2, 100, papel="secretario")
    reg.custo("REQ-2", A, E, "api", "opus", 10, 2, 900, papel="maestro_executor")
    assert {x["papel"] for x in falso.tabela("registro_custo")} == {"secretario", "maestro_executor"}
    desde = datetime.now(UTC) - timedelta(hours=1)
    assert reg.consumo_micro_usd(A, desde, {"maestro_executor", "maestro_revisor"}) == 900
    assert reg.chamadas(A, desde, {"secretario"}) == 1
    assert reg.consumo_micro_usd(B, desde) == 0


def test_livro_sobre_registros_agora_monta_e_passa_o_papel():
    reg = RegistrosMemoria()
    livro = LivroSobreRegistros(reg)   # antes da junção: NotImplementedError (faltavam as somas)
    livro.custo("REQ-1", A, E, "api", "haiku", 1, 1, 7, papel="secretario")
    assert reg.custos[0]["papel"] == "secretario" and reg.custos[0]["op_id"] == "REQ-1"


# ------------------------------------------------------------------ Gateway pelas variáveis do Railway
def _env_gateway(tmp_path):
    (tmp_path / "base").mkdir()
    toml = preparar(tmp_path / "base").read_text(encoding="utf-8")
    return {**ENV, "ORQUESTRIA_GATEWAY_TOML": toml, "ORQUESTRIA_PRECOS_JSON": json.dumps(PRECOS)}


def test_gateway_vem_do_conteudo_das_variaveis(tmp_path, relogio):
    env = _env_gateway(tmp_path)
    gw = montar_gateway_nuvem(env, RegistrosMemoria(), relogio, print, pasta=tmp_path / "tmp")
    assert gw is not None and gw.modelos_por_papel["secretario"] == "haiku"
    assert [t.nome for t in gw.tomadas] == ["api_anthropic"]   # sem Claude Code no Railway, nem para o admin
    assert (tmp_path / "tmp" / "gateway" / "precos.json").exists()


def test_sem_variaveis_o_gateway_fica_desligado(tmp_path, relogio):
    assert montar_gateway_nuvem(ENV, RegistrosMemoria(), relogio, print, pasta=tmp_path) is None


def test_gateway_sem_precos_ou_toml_quebrado_e_erro_claro(tmp_path):
    env = _env_gateway(tmp_path)
    with pytest.raises(ValueError, match="ORQUESTRIA_PRECOS_JSON"):
        arquivo_do_gateway({**env, "ORQUESTRIA_PRECOS_JSON": ""}, tmp_path / "vazio")
    with pytest.raises(ValueError, match="TOML"):
        arquivo_do_gateway({"ORQUESTRIA_GATEWAY_TOML": "isto [nao é"}, tmp_path / "x")


def test_precos_nunca_saem_da_pasta(tmp_path):
    toml = 'precos = "../../etc/precos.json"\n'
    arquivo = arquivo_do_gateway({"ORQUESTRIA_GATEWAY_TOML": toml, "ORQUESTRIA_PRECOS_JSON": "{}"}, tmp_path / "g")
    assert 'precos = "precos.json"' in arquivo.read_text(encoding="utf-8")
    assert (tmp_path / "g" / "precos.json").exists()


def test_servidor_com_gateway_quebrado_nao_sobe(tmp_path):
    from app.config import ConfigErro
    env = {**ENV, "ORQUESTRIA_GATEWAY_TOML": "precos = \"precos.json\"\n", "ORQUESTRIA_PRECOS_JSON": "{}"}
    with pytest.raises(ConfigErro, match="Gateway"):
        montar_nuvem(cfg_nuvem(tmp_path), env=env, transporte=PostgrestFalso(), login=LoginFalso())


# ------------------------------------------------------------------ memória (F8)
def test_memoria_desligada_por_padrao(relogio):
    assert montar_memoria_nuvem(ENV, RegistrosMemoria(), relogio) is None


def test_memoria_ligada_da_contexto_so_do_dono(relogio):
    from app.memory.rag.banco import BancoMemoria
    from app.memory.rag.embedder import EmbedderFalso
    mem = montar_memoria_nuvem({**ENV, "ORQUESTRIA_MEMORIA": "ligada"}, RegistrosMemoria(), relogio,
                               banco=BancoMemoria(), embedder=EmbedderFalso())
    mem.indice.guardar(A, E, "nota", "1", "Fornecedor", "O fornecedor de queijo é a Laticínios Serra.")
    assert "Laticínios Serra" in mem.contexto(A, E, "qual o fornecedor de queijo?")
    assert mem.contexto(B, E, "qual o fornecedor de queijo?") == ""


def test_a_cada_segura_a_rodada():
    t, feitos = [0.0], []
    f = a_cada(60, lambda: feitos.append(1), relogio=lambda: t[0])
    f()
    t[0] = 30
    f()
    t[0] = 61
    f()
    assert len(feitos) == 2


# ------------------------------------------------------------------ peças pequenas
def test_pedido_ao_maestro():
    assert pedido_ao_maestro("/maestro monte o checklist") == "monte o checklist"
    assert pedido_ao_maestro("Maestro, faça o relatório") == "faça o relatório"
    assert pedido_ao_maestro("me lembra do maestro amanhã") is None


def test_filho_herda_dono_so_quando_o_pai_tem():
    class Ctx:
        dono, espaco = A, E

    class Req:
        context = Ctx()
    assert dono_do(Req()) == {"dono": A, "espaco": E}
    Req.context = type("C", (), {"dono": None, "espaco": None})()
    assert dono_do(Req()) == {}


# ------------------------------------------------------------------ prova ponta a ponta: Maestro pelo app
def _gateway(relogio, roteiro):
    livro = LivroMemoria(relogio)
    return Gateway([TomadaFalsa([roteiro], tokens=(10, 10))], TABELA, livro, TravaAbuso(livro, relogio, 100, 1000),
                   None, CotaMaestro(livro, TABELA, relogio, lambda d: 10**9), None, MODELOS, relogio)


def test_sem_gateway_o_maestro_nao_sobe(tmp_path):
    cfg = cfg_nuvem(tmp_path, modulos_desligados=[c for c in cfg_nuvem(tmp_path).modulos_desligados
                                                  if c != "maestro"])
    motor, app, _laco = montar_nuvem(cfg, env=ENV, transporte=PostgrestFalso(), login=LoginFalso())
    assert "maestro" not in {m.nome for m in motor.modulos}


def test_prova_maestro_pelo_app(tmp_path):
    from fastapi.testclient import TestClient
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    plano = {"resumo": "Checklist de abertura da loja", "partes": [parte(0), parte(1, depende=[0])]}
    roteiro = Roteiro(plano)
    cfg = cfg_nuvem(tmp_path, modulos_desligados=[c for c in cfg_nuvem(tmp_path).modulos_desligados
                                                  if c != "maestro"])
    motor, app, laco = montar_nuvem(cfg, env=ENV, transporte=falso, login=LoginFalso(), relogio=rel,
                                    gateway=_gateway(rel, roteiro))
    maestro = next(m for m in motor.modulos if m.nome == "maestro")
    maestro.equipe.entregas = EntregasMemoria()          # o Storage do Supabase, de mentira
    assert maestro.equipe.criar_trabalho_pc is not None  # a parte "no seu PC" vai para as mãos locais
    cli = TestClient(app)

    def girar(n=8):
        for _ in range(n):
            laco.volta()

    assert cli.post("/v1/mensagens", json={"texto": "/maestro monte o checklist de abertura"},
                    headers=HA).status_code == 202
    girar()
    pedidos = {p["tipo"]: p for p in cli.get("/v1/pedidos", headers=HA).json()}
    assert pedidos["maestro_planejar"]["status"] == Status.COMPLETED.value
    execucao = pedidos["maestro_executar"]
    assert execucao["precisa_ok"] is True                # executar SEMPRE pede o OK
    det = cli.get(f"/v1/pedidos/{execucao['request_id']}", headers=HA).json()
    assert det["plano"]["resumo"] == "Checklist de abertura da loja" and len(det["plano"]["passos"]) == 2
    assert det["cota"]["cabe"] is True and isinstance(det["cota"]["custo_pct"], int)
    assert cli.get(f"/v1/pedidos/{execucao['request_id']}", headers=HB).status_code == 404  # B não vê

    assert cli.post(f"/v1/pedidos/{execucao['request_id']}/aprovar", json={}, headers=HA).status_code == 200
    girar(12)
    feito = cli.get(f"/v1/pedidos/{execucao['request_id']}", headers=HA).json()
    assert feito["status"] == Status.COMPLETED.value, feito
    assert roteiro.papeis.count("maestro_revisor") == 2   # cada parte revisada por outro papel
    entregas = cli.get(f"/v1/pedidos/{execucao['request_id']}/entregas", headers=HA).json()
    assert sorted(e["nome"] for e in entregas) == ["p0.md", "p1.md"] and all(e["link"] for e in entregas)
    assert cli.get(f"/v1/pedidos/{execucao['request_id']}/entregas", headers=HB).status_code == 404
    ativ = cli.get("/v1/atividades", headers=HA).json()
    assert any(x["tipo"] == "maestro" and x["situacao"] == "ok" for x in ativ)


def test_maestro_desligado_responde_na_conversa(tmp_path):
    from fastapi.testclient import TestClient
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    motor, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=falso, login=LoginFalso(), relogio=rel)
    cli = TestClient(app)
    rid = cli.post("/v1/mensagens", json={"texto": "/maestro monte algo"}, headers=HA).json()["request_id"]
    for _ in range(4):
        laco.volta()
    assert "Maestro ainda não está ligado" in cli.get(f"/v1/pedidos/{rid}", headers=HA).json()["resultado"]
    assert not [p for p in cli.get("/v1/pedidos", headers=HA).json() if p["tipo"].startswith("maestro")]
    assert TaskType.MAESTRO_PLANEJAR  # (o tipo existe; só não sobe sem Gateway)


# ------------------------------------------------------------------ assinatura (Claude Code) no Railway
def test_assinatura_so_liga_com_token_admin_e_programa():
    from app.juncao_nuvem import cli_da_assinatura
    achou = lambda nome: "/usr/local/bin/claude"  # noqa: E731
    assert cli_da_assinatura(ENV, achou) is None                                    # sem token
    tok = {**ENV, "CLAUDE_CODE_OAUTH_TOKEN": "token-falso-de-teste"}
    assert cli_da_assinatura({**tok, "ORQUESTRIA_ADMIN_ID": ""}, achou) is None     # sem admin
    assert cli_da_assinatura(tok, lambda nome: None) is None                        # sem o programa
    cli = cli_da_assinatura(tok, achou)
    assert cli is not None and cli.exe == "/usr/local/bin/claude"


def test_com_token_a_assinatura_atende_so_o_admin(tmp_path, relogio, monkeypatch):
    import shutil
    from app.gateway.contrato import GatewayErro, PedidoIA
    monkeypatch.setattr(shutil, "which", lambda nome: "/usr/local/bin/claude")
    env = {**_env_gateway(tmp_path), "CLAUDE_CODE_OAUTH_TOKEN": "token-falso-de-teste"}
    gw = montar_gateway_nuvem(env, RegistrosMemoria(), relogio, print, pasta=tmp_path / "tmp")
    assert [t.nome for t in gw.tomadas] == ["claude_code", "api_anthropic"]
    assert gw._tomada_para(A).nome == "claude_code"                  # A é o admin (ORQUESTRIA_ADMIN_ID)
    with pytest.raises(GatewayErro) as e:                               # B: API desligada → sem IA
        gw.chamar(PedidoIA.model_validate({"papel": "secretario", "dono": B, "espaco": E, "op_id": "REQ-1",
                                           "texto": "oi"}))
    assert e.value.codigo == "sem_ia"


def test_imagem_leva_a_estimativa_do_maestro_e_o_claude():
    from pathlib import Path
    raiz = Path(__file__).resolve().parents[2]
    ignorar = (raiz / ".dockerignore").read_text(encoding="utf-8").splitlines()
    # o .dockerignore tira todo .json; a estimativa do Maestro tem de voltar, senão o servidor cai na partida
    assert "!SECRETARIO_ENGINE/app/maestro/estimativa.json" in ignorar
    assert ignorar.index("!SECRETARIO_ENGINE/app/maestro/estimativa.json") > ignorar.index("SECRETARIO_ENGINE/**/*.json")
    for dockerfile in (raiz / "Dockerfile", raiz / "SECRETARIO_ENGINE" / "Dockerfile"):
        texto = dockerfile.read_text(encoding="utf-8")
        assert "/usr/local/bin/claude" in texto and "CLAUDE_CODE_OAUTH_TOKEN" in texto


# ------------------------------------------------------------------ F2 ↔ F5: o Secretário fala com o Gateway DE VERDADE
# Antes: o Secretário chamava gateway.pedir(...), que o Gateway real não tinha. Na nuvem, toda frase difícil caía em
# "não consegui entender agora" e toda foto falhava (AttributeError engolido). Os testes usavam um Gateway falso.
def _gateway_secretario(relogio, resposta, admin=None, tomada=None):
    livro = LivroMemoria(relogio)
    tomada = tomada or TomadaFalsa([resposta], tokens=(10, 10))
    return Gateway([tomada], TABELA, livro, TravaAbuso(livro, relogio, 100, 1000), None,
                   CotaMaestro(livro, TABELA, relogio, lambda d: 10**9), admin, MODELOS, relogio), tomada, livro


def test_haiku_pelo_gateway_real_entende_frase_dificil(relogio):
    from app.secretario.interpretar_ia import interpretar
    resposta = json.dumps({"tipo": "sec_compras_adicionar", "payload": {"itens": ["leite"]}})
    gw, tomada, livro = _gateway_secretario(relogio, resposta)
    i = interpretar("ah, e põe aí aquele leite", A, E, relogio(), gw, op_id="REQ-9")
    assert i is not None and i.tipo is TaskType.SEC_COMPRAS_ADICIONAR and i.payload == {"itens": ["leite"]}
    pedido, modelo = tomada.pedidos[0]
    assert pedido.papel == "secretario" and modelo == MODELOS["secretario"] and pedido.op_id == "REQ-9"
    assert pedido.dono == A and pedido.espaco == E and "JSON" in (pedido.sistema or "")


def test_foto_pelo_gateway_real_manda_a_imagem(relogio):
    from datetime import date
    from app.secretario.fotos import ler_foto
    resposta = json.dumps({"itens": [{"remedio": "Dipirona", "texto_literal": "1 cp às 08:00",
                                      "horarios_escritos": ["08:00"]}]})
    gw, tomada, _ = _gateway_secretario(relogio, resposta)
    t = ler_foto(b"\x89PNG\r\n\x1a\nfoto", "image/png", "receita", A, E, gw, date(2026, 12, 4))
    assert "Dipirona" in t.mensagem
    pedido, _modelo = tomada.pedidos[0]
    assert len(pedido.imagens) == 1 and pedido.imagens[0].tipo_mime == "image/png"


def test_pedir_sem_ia_vira_erro_do_secretario(relogio):
    from app.gateway.contrato import GatewayErro
    gw, _, _ = _gateway_secretario(relogio, "x")
    gw.tomadas = []                                    # nenhuma tomada disponível
    with pytest.raises(GatewayErro) as e:
        gw.pedir(papel="secretario", dono=A, espaco=E, sistema="s", texto="oi")
    assert "não está liberada" in str(e.value)


# ------------------------------------------------------------------ saúde do servidor (só o admin)
def _servidor(tmp_path, gateway=None):
    from fastapi.testclient import TestClient
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    _motor, app, _laco = montar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=falso, login=LoginFalso(),
                                      relogio=rel, gateway=gateway)
    return TestClient(app), rel


def test_saude_sem_gateway_explica_o_que_falta(tmp_path):
    cli, _ = _servidor(tmp_path)
    s = cli.get("/v1/admin/saude", headers=HA).json()
    assert s["gateway"] is False and s["ia_ligada"] is False and "ORQUESTRIA_GATEWAY_TOML" in s["frase"]
    t = cli.post("/v1/admin/testar_ia", headers=HA).json()
    assert t["ok"] is False and "ORQUESTRIA_GATEWAY_TOML" in t["frase"]


def test_saude_e_teste_do_haiku_so_para_o_admin(tmp_path):
    rel = Relogio()
    tomada = TomadaFalsa(["ok"], tokens=(10, 2))
    tomada.nome = "claude_code"
    gw, _, livro = _gateway_secretario(rel, "ok", admin=A, tomada=tomada)
    cli, _ = _servidor(tmp_path, gateway=gw)
    assert cli.get("/v1/admin/saude", headers=HB).status_code == 403
    assert cli.post("/v1/admin/testar_ia", headers=HB).status_code == 403
    assert cli.get("/v1/admin/saude").status_code == 401
    s = cli.get("/v1/admin/saude", headers=HA).json()
    assert s["ia_ligada"] and s["assinatura"] and s["modelos"]["secretario"] == MODELOS["secretario"]
    assert "assinatura" in s["frase"]
    t = cli.post("/v1/admin/testar_ia", headers=HA).json()
    assert t == {**t, "ok": True, "resposta": "ok", "modelo": MODELOS["secretario"]}
    assert tomada.pedidos[0][0].papel == "secretario" and tomada.pedidos[0][0].dono == A
    for _ in range(4):
        cli.post("/v1/admin/testar_ia", headers=HA)
    assert cli.post("/v1/admin/testar_ia", headers=HA).status_code == 429   # no máximo 5 por minuto


def test_teste_do_haiku_com_ia_fora_responde_a_frase(tmp_path):
    rel = Relogio()
    gw, _, _ = _gateway_secretario(rel, "ok")
    gw.tomadas = []
    cli, _ = _servidor(tmp_path, gateway=gw)
    t = cli.post("/v1/admin/testar_ia", headers=HA).json()
    assert t["ok"] is False and "não está liberada" in t["frase"]


# ------------------------------------------------------------------ ID do admin colado com aspas ou espaço (04/12/2026)
def test_id_admin_limpa_aspas_espaco_e_maiuscula():
    from app.servidor_nuvem import id_admin
    assert id_admin(f'  "{A.upper()}"  ') == A
    assert id_admin(f"'{A}'") == A
    assert id_admin("meu-email@x.com") == "" and id_admin("") == ""


def test_admin_com_aspas_no_railway_continua_admin(tmp_path):
    from fastapi.testclient import TestClient
    rel = Relogio()
    falso = PostgrestFalso(agora=rel)
    semear_espacos(falso)
    env = {**ENV, "ORQUESTRIA_ADMIN_ID": f' "{A}" '}
    _m, app, _l = montar_nuvem(cfg_nuvem(tmp_path), env=env, transporte=falso, login=LoginFalso(), relogio=rel)
    cli = TestClient(app)
    assert cli.get("/v1/eu", headers=HA).json()["admin"] is True
    assert cli.get("/v1/admin/saude", headers=HA).status_code == 200


def test_ia_recusando_a_conta_diz_a_verdade(relogio):
    from app.secretario.interpretar_ia import SEM_IA, InterpretacaoErro, interpretar
    gw, _, _ = _gateway_secretario(relogio, "x")
    gw.tomadas = []
    with pytest.raises(InterpretacaoErro) as e:
        interpretar("salve", A, E, relogio(), gw)
    assert str(e.value) == SEM_IA and "não está liberada" in SEM_IA
