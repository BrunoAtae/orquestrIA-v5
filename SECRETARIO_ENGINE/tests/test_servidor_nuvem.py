"""F3 Tarefa 4: comando nuvem (API e motor no mesmo processo) e configuração da nuvem."""
import threading
import time
from pathlib import Path

from app.config import carregar_config
from app.modulos import CATALOGO
from app.servidor_nuvem import LacoNuvem, montar_nuvem, rodar_nuvem
from tests.nuvem_api import ENV, cfg_nuvem, semear_espacos
from tests.fakes.postgrest_falso import PostgrestFalso

EXEMPLO = Path(__file__).resolve().parents[1] / "config.nuvem.exemplo.toml"


def test_nuvem_recusa_estado_em_arquivos(tmp_path, capsys):
    cfg = cfg_nuvem(tmp_path, estado_backend="arquivos")
    assert rodar_nuvem(cfg, env=ENV, servir=lambda app: None) == 2
    assert "na nuvem o estado tem que ser supabase" in capsys.readouterr().err


def test_nuvem_sem_variaveis_sai_com_2(tmp_path, capsys):
    assert rodar_nuvem(cfg_nuvem(tmp_path), env={}, servir=lambda app: None) == 2
    assert "SUPABASE" in capsys.readouterr().err


def test_config_exemplo_desliga_todo_modulo_de_pc():
    cfg = carregar_config(EXEMPLO)
    assert cfg.estado_backend == "supabase"
    ligados = {c.nome for c in CATALOGO} - set(cfg.modulos_desligados)
    # só o que já foi migrado para a nuvem (maestro: F6 pelo Gateway; sem Gateway o servidor o desliga sozinho)
    assert ligados == {"secretario_nuvem", "integracoes_nuvem", "maestro"}
    assert not cfg.acesso_ao_pc
    for chave in ("conversa_ligada", "tradutor_livre", "voz_ligada", "painel_chat", "vigia_ligado", "nuvem_ligada",
                  "triagem_email", "superior_ligado", "porta_unica", "rotinas_agendadas"):
        assert cfg.dados[chave] is False, chave
    assert cfg.dados["backup_a_cada_horas"] == 0 and cfg.dados["painel_retrato_s"] == 0


def test_config_exemplo_sem_segredo():
    texto = EXEMPLO.read_text(encoding="utf-8").lower()
    for proibido in ("sb_secret", "eyj", "service_role", "senha ="):
        assert proibido not in texto


def test_montar_nuvem_e_servir(tmp_path):
    falso = PostgrestFalso()
    semear_espacos(falso)
    servidos = []
    codigo = rodar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=falso, servir=servidos.append)
    assert codigo == 0 and len(servidos) == 1
    from fastapi.testclient import TestClient
    assert TestClient(servidos[0]).get("/vivo").json()["ok"] is True


def test_sigterm_para_o_laco(tmp_path):
    falso = PostgrestFalso()
    m, app, laco = montar_nuvem(cfg_nuvem(tmp_path, intervalo_ciclo_s=0.05), env=ENV, transporte=falso)
    laco.start()
    time.sleep(0.2)
    inicio = time.monotonic()
    laco.parar()
    laco.join(5)
    assert not laco.is_alive() and time.monotonic() - inicio < 5


def test_erro_no_ciclo_nao_derruba_o_laco(tmp_path):
    falso = PostgrestFalso()
    m, app, laco = montar_nuvem(cfg_nuvem(tmp_path, intervalo_ciclo_s=0.01), env=ENV, transporte=falso)
    falso.fora_do_ar = True
    laco.start()
    time.sleep(0.2)
    assert laco.is_alive() and laco.erros > 0
    falso.fora_do_ar = False
    laco.parar()
    laco.join(5)
    assert not laco.is_alive()


def test_rodadas_extras_rodam(tmp_path):
    falso = PostgrestFalso()
    m, app, laco = montar_nuvem(cfg_nuvem(tmp_path, intervalo_ciclo_s=0.01), env=ENV, transporte=falso)
    feito = threading.Event()
    laco.rodadas.append(lambda: feito.set())
    laco.start()
    assert feito.wait(3)
    laco.parar()
    laco.join(5)


def test_aviso_push_desligado_sem_firebase_e_ligado_com(tmp_path):
    import base64
    import json

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from app.api.avisos_nuvem import AvisadorNuvem
    falso = PostgrestFalso()
    semear_espacos(falso)
    m, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=falso)
    assert app.state.avisador is None and m.orquestrador.ao_mudar == []
    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    conta = json.dumps({"type": "service_account", "project_id": "p", "client_email": "e@p", "private_key": pem})
    env = {**ENV, "FIREBASE_CONTA_JSON_B64": base64.b64encode(conta.encode()).decode()}
    m, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=env, transporte=falso)
    assert isinstance(app.state.avisador, AvisadorNuvem) and len(m.orquestrador.ao_mudar) == 1


def test_rodada_pc_desligado_ligada_no_laco(tmp_path):
    falso = PostgrestFalso()
    semear_espacos(falso)
    m, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=falso)
    assert len(laco.rodadas) == 3     # PC desligado, avisos e iniciativas aprovadas
    from app.aprendizado.iniciativas import RodadaIniciativas
    assert isinstance(laco.rodadas[2], RodadaIniciativas)
    laco.rodadas[0]()  # sem trabalho parado: não faz nada e não quebra
    assert any("trabalhos_pc" in url for _m, url in falso.chamadas)


def test_rodada_de_avisos_ligada_no_laco(tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.secretario.rodada_avisos import RodadaAvisos
    from tests.armazens import A, E
    falso = PostgrestFalso()
    semear_espacos(falso)
    sp = ZoneInfo("America/Sao_Paulo")
    m, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env=ENV, transporte=falso,
                                relogio=lambda: datetime(2026, 12, 5, 9, 1, tzinfo=sp))
    rodada = next(r for r in laco.rodadas if isinstance(r, RodadaAvisos))
    falso.tabela("lembretes").append({"id": 1, "dono": A, "espaco": E, "request_id": "R", "ordem": 0,
                                      "texto": "dentista", "tipo": "lembrete", "repeticao": None, "ativo": True,
                                      "quando": datetime(2026, 12, 5, 9, 0, tzinfo=sp).isoformat()})
    rodada()   # sem Firebase: grava, anota "falhou" na Central e não quebra
    assert falso.tabela("avisos_enviados")[0]["marco"] == "hora"
    assert falso.tabela("registro_operacao")[-1]["situacao"] == "falhou"


def test_supabase_url_colada_com_rest_v1_funciona(tmp_path):
    """No painel do Supabase o endereço às vezes aparece com /rest/v1/ no fim. O servidor aceita assim mesmo."""
    falso = PostgrestFalso()
    semear_espacos(falso)
    vistos = []

    def transporte(metodo, url, cab, corpo):
        vistos.append(url)
        return falso(metodo, url.replace("https://outro.supabase.co", "https://teste.supabase.co"), cab, corpo)
    for colado in ("https://outro.supabase.co/rest/v1/", "https://outro.supabase.co/rest/v1", " https://outro.supabase.co/ "):
        vistos.clear()
        m, app, laco = montar_nuvem(cfg_nuvem(tmp_path), env={**ENV, "SUPABASE_URL": colado}, transporte=transporte)
        laco.volta()
        assert vistos and all("/rest/v1/rest/v1" not in u and u.startswith("https://outro.supabase.co/") for u in vistos)
