"""Aviso no celular (push) pelo Firebase (03/12/2026). Tudo com Google, Firebase e Supabase de mentira."""
import json
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.modulos.nuvem import ModuloNuvem
from app.nuvem.aviso_push import (ENV_CONTA, TITULO_OK, TITULO_RESPOSTA, AvisoErro, AvisoPush, Vigia,
                                  ler_conta)
from app.nuvem.ponte import PonteNuvem
from app.nuvem.supabase import Supabase

URL = "https://abcdefghijklmnop.supabase.co"
CHAVE = "sb_secret_" + "x" * 30
DONO = "11111111-2222-3333-4444-555555555555"
APARELHO = "aparelho-" + "a" * 40
SEGREDO = "Seu saldo no Nubank é R$ 12.345,67 e a senha do cofre é 9876"
PASSE = "ya29.passe-do-google-" + "p" * 20


@pytest.fixture(scope="module")
def chave_pem():
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                           serialization.NoEncryption()).decode()


@pytest.fixture
def conta(tmp_path, chave_pem):
    arq = tmp_path / "conta-firebase.json"
    arq.write_text(json.dumps({"type": "service_account", "project_id": "orquestria-teste",
                               "client_email": "push@orquestria-teste.iam.gserviceaccount.com",
                               "private_key": chave_pem, "token_uri": "https://malicioso.example/token"}),
                   encoding="utf-8")
    return arq


class Internet:
    """Supabase (tabela dispositivos), Google (passe) e Firebase (envio), de mentira. Guarda tudo."""

    def __init__(self, aparelhos=(APARELHO,), fcm_status=200, fcm_erro=None, google_status=200):
        self.aparelhos = list(aparelhos)
        self.fcm_status, self.fcm_erro, self.google_status = fcm_status, fcm_erro, google_status
        self.chamadas: list[tuple[str, str, dict, bytes]] = []
        self.enviados: list[dict] = []
        self.painel: dict[str, dict] = {}
        self.sem_tabela = False

    def __call__(self, metodo, url, cab, corpo):
        self.chamadas.append((metodo, url, cab, corpo or b""))
        u = urlparse(url)
        q = parse_qs(u.query)
        if u.netloc == "oauth2.googleapis.com":
            if self.google_status != 200:
                return self.google_status, b'{"error":"invalid_grant"}'
            return 200, json.dumps({"access_token": PASSE, "expires_in": 3600}).encode()
        if u.netloc == "fcm.googleapis.com":
            msg = json.loads(corpo)
            if self.fcm_status != 200:
                return self.fcm_status, json.dumps({"error": self.fcm_erro or {"status": "INTERNAL"}}).encode()
            self.enviados.append(msg)
            return 200, b'{"name":"projects/x/messages/1"}'
        if u.path.endswith("/dispositivos") and self.sem_tabela:  # o SQL 005 ainda não rodou
            return 404, b'{"code":"PGRST205","message":"Could not find the table \'public.dispositivos\'"}'
        if u.path.endswith("/dispositivos") and metodo == "GET":
            assert q["dono"] == [f"eq.{DONO}"]
            return 200, json.dumps([{"token": t} for t in self.aparelhos]).encode()
        if u.path.endswith("/dispositivos") and metodo == "DELETE":
            tirar = q["token"][0].removeprefix("eq.")
            self.aparelhos = [t for t in self.aparelhos if t != tirar]
            return 204, b""
        if u.path.endswith("/caixa_entrada") and metodo == "GET":
            return 200, b"[]"
        if u.path.endswith("/painel") and metodo == "POST":
            for linha in json.loads(corpo):
                self.painel[linha["chave"]] = linha
            return 201, b""
        return 404, b"{}"


def _aviso(conta, net, **kw):
    sb = Supabase(URL, CHAVE, transporte=net)
    return AvisoPush.montar({ENV_CONTA: str(conta)}, sb, DONO, transporte=net, **kw)


def _fala(texto, quando="2026-12-03T10:00:00", ok=False, **extra):
    m = {"de": "maestro", "texto": texto, "quando": quando, "responde_a": "m1", "pedido": None, **extra}
    if ok:
        m["opcoes"] = [{"rotulo": "✅ Aprovar", "texto": "/decidir a:REQ-1:1:abcd1234"},
                       {"rotulo": "❌ Negar", "texto": "/decidir n:REQ-1:1:abcd1234"}]
    return m


def _conversa(*falas):
    return {"pensando": False, "mensagens": [{"de": "voce", "id": "m1", "texto": "oi", "quando": "x"}, *falas]}


# ---------------------------------------------------------------- configuração
def test_desligado_sem_configuracao_diz_o_motivo():
    a = AvisoPush.montar({}, None, DONO)
    assert not a.ligado and ENV_CONTA in a.motivo
    assert "desligado" in a.linha() and ENV_CONTA in a.linha()
    a.conversa_publicada(_conversa(_fala("oi")))  # desligado: não faz nada nem quebra
    assert a.situacao.enviados == 0


def test_arquivo_errado_tem_motivo_claro_sem_mostrar_o_conteudo(tmp_path, chave_pem):
    with pytest.raises(AvisoErro, match="não achei"):
        ler_conta(str(tmp_path / "nao-existe.json"))
    torto = tmp_path / "torto.json"
    torto.write_text("isto não é json", encoding="utf-8")
    with pytest.raises(AvisoErro, match="JSON"):
        ler_conta(str(torto))
    outro = tmp_path / "google-services.json"  # o arquivo do app, no lugar errado
    outro.write_text(json.dumps({"project_info": {"project_id": "x"}, "private_key": chave_pem}), encoding="utf-8")
    with pytest.raises(AvisoErro, match="conta de serviço") as e:
        ler_conta(str(outro))
    assert "PRIVATE KEY" not in str(e.value)


def test_modulo_sem_firebase_liga_a_ponte_e_o_nuvem_diz_o_motivo(cfg, relogio, tmp_path):
    from app.motor import montar
    cfg.env_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.env_path.write_text(f"SUPABASE_URL={URL}\nSUPABASE_SECRET_KEY={CHAVE}\n", encoding="utf-8")
    cfg.dados["supabase_dono"] = DONO
    m = montar(cfg, relogio=relogio)
    mod = next(x for x in m.modulos if x.nome == "nuvem")
    assert mod.ponte is not None and mod.ponte.aviso is not None and not mod.ponte.aviso.ligado
    texto = m.roteador.decidir("/nuvem").texto
    assert "Aviso no celular: desligado" in texto and ENV_CONTA in texto


def test_modulo_com_firebase_fica_ligado(cfg, relogio, tmp_path, conta):
    from app.motor import montar
    cfg.env_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.env_path.write_text(f"SUPABASE_URL={URL}\nSUPABASE_SECRET_KEY={CHAVE}\n{ENV_CONTA}={conta}\n",
                            encoding="utf-8")
    cfg.dados["supabase_dono"] = DONO
    m = montar(cfg, relogio=relogio)
    mod = next(x for x in m.modulos if x.nome == "nuvem")
    assert mod.ponte.aviso.ligado
    assert "Aviso no celular: ligado" in m.roteador.decidir("/nuvem").texto


# ---------------------------------------------------------------- o que é novidade
def test_vigia_primeira_olhada_so_marca_e_depois_ve_o_novo():
    v = Vigia()
    assert v.novidade(_conversa(_fala("velha"))) is None  # motor acabou de ligar
    assert v.novidade(_conversa(_fala("velha"))) is None
    assert v.novidade(_conversa(_fala("velha"), _fala("nova", quando="2026-12-03T10:01:00"))) == "resposta"
    assert v.novidade(_conversa(_fala("velha"), _fala("nova", quando="2026-12-03T10:01:00"))) is None


def test_vigia_pedido_de_ok_ganha_e_botao_que_some_nao_e_novidade():
    v = Vigia()
    v.novidade(_conversa())
    com_botao = _fala("Preciso do seu OK", quando="t2", ok=True)
    assert v.novidade(_conversa(_fala("ok, vou ver", quando="t1"), com_botao)) == "ok"
    sem_botao = dict(com_botao)
    sem_botao.pop("opcoes")  # você clicou: os botões somem da mesma fala
    assert v.novidade(_conversa(_fala("ok, vou ver", quando="t1"), sem_botao)) is None


def test_vigia_ignora_espelho_do_telegram_e_as_suas_mensagens():
    v = Vigia()
    v.novidade(_conversa())
    conv = _conversa(_fala("respondido no Telegram", quando="t3", via="telegram"))
    conv["mensagens"].append({"de": "voce", "id": "m9", "texto": "mais uma", "quando": "t4"})
    assert v.novidade(conv) is None


# ---------------------------------------------------------------- envio (FCM de mentira)
def test_envia_um_aviso_sem_o_texto_da_conversa(conta):
    net = Internet()
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    a.conversa_publicada(_conversa(_fala(SEGREDO, quando="t2")))
    assert len(net.enviados) == 1 and a.situacao.enviados == 1
    msg = net.enviados[0]["message"]
    assert msg["token"] == APARELHO
    assert msg["notification"]["title"] == TITULO_RESPOSTA
    assert msg["data"] == {"abrir": "conversa"}
    tudo = b"".join(c[3] for c in net.chamadas).decode("utf-8", "replace")
    assert "Nubank" not in tudo and "12.345" not in tudo and "9876" not in tudo  # nada da conversa sai do PC
    fcm = [c for c in net.chamadas if "fcm.googleapis.com" in c[1]]
    assert fcm[0][1] == "https://fcm.googleapis.com/v1/projects/orquestria-teste/messages:send"
    assert fcm[0][2]["Authorization"] == f"Bearer {PASSE}"
    assert not any("malicioso" in c[1] for c in net.chamadas)  # o endereço do Google é fixo


def test_pedido_de_ok_tem_titulo_proprio_e_um_aviso_por_rodada(conta):
    net = Internet(aparelhos=(APARELHO, "outro-" + "b" * 40))
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    a.conversa_publicada(_conversa(_fala("primeira", quando="t1"), _fala("Preciso do OK", quando="t2", ok=True)))
    assert [m["message"]["notification"]["title"] for m in net.enviados] == [TITULO_OK, TITULO_OK]  # 1 por aparelho
    assert "Preciso" not in json.dumps(net.enviados, ensure_ascii=False)


def test_passe_do_google_e_reaproveitado(conta):
    net = Internet()
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    a.conversa_publicada(_conversa(_fala("um", quando="t1")))
    a.conversa_publicada(_conversa(_fala("um", quando="t1"), _fala("dois", quando="t2")))
    assert len(net.enviados) == 2
    assert sum("oauth2.googleapis.com" in c[1] for c in net.chamadas) == 1


def test_aparelho_que_saiu_e_esquecido(conta):
    net = Internet(fcm_status=404, fcm_erro={"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]})
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    a.conversa_publicada(_conversa(_fala("um", quando="t1")))
    assert net.aparelhos == [] and a.situacao.erro == ""


def test_erro_nao_mostra_chave_passe_nem_aparelho(conta, chave_pem):
    net = Internet(fcm_status=403, fcm_erro={"status": "PERMISSION_DENIED", "message": f"token {APARELHO}"})
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    a.conversa_publicada(_conversa(_fala("um", quando="t1")))
    erro = a.situacao.erro
    assert "403" in erro and "PERMISSION_DENIED" in erro
    for segredo in (APARELHO, PASSE, CHAVE, str(conta), chave_pem[30:60]):
        assert segredo not in erro and segredo not in a.linha()
    assert "PRIVATE KEY" not in repr(a.conta)


def test_google_recusa_vira_erro_curto(conta):
    net = Internet(google_status=400)
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    a.conversa_publicada(_conversa(_fala("um", quando="t1")))
    assert "Google recusou" in a.situacao.erro and net.enviados == []


def test_sem_aparelho_nao_chama_o_google(conta):
    net = Internet(aparelhos=())
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    a.conversa_publicada(_conversa(_fala("um", quando="t1")))
    assert not any("googleapis" in c[1] for c in net.chamadas) and a.situacao.erro == ""


def test_sql_005_nao_rodado_diz_o_que_fazer(conta):
    net = Internet()
    net.sem_tabela = True
    a = _aviso(conta, net)
    a.conversa_publicada(_conversa())
    assert "005_dispositivos.sql" in a.situacao.erro and "005_dispositivos.sql" in a.linha()
    assert CHAVE not in a.situacao.erro


def test_nuvem_mostra_quantos_celulares_e_explica_o_zero(conta):
    net = Internet(aparelhos=())
    a = _aviso(conta, net)
    assert "celulares cadastrados" not in a.linha()  # ainda não consultou
    a.conversa_publicada(_conversa())  # a primeira rodada já consulta
    assert "celulares cadastrados: 0" in a.linha() and "google-services.json" in a.linha()
    net.aparelhos = [APARELHO]
    a.conversa_publicada(_conversa(_fala("um", quando="t1")))
    assert "celulares cadastrados: 1" in a.linha() and "Nenhum celular" not in a.linha()


def test_json_dentro_do_vault_e_recusado(tmp_path, chave_pem):
    vault = tmp_path / "vault"
    (vault / "segredos").mkdir(parents=True)
    arq = vault / "segredos" / "conta.json"
    arq.write_text(json.dumps({"type": "service_account", "project_id": "p", "client_email": "e@x",
                               "private_key": chave_pem}), encoding="utf-8")
    a = AvisoPush.montar({ENV_CONTA: str(arq)}, None, DONO, vault=vault)
    assert not a.ligado and "Vault" in a.motivo


# ---------------------------------------------------------------- na ponte
class ChatFalso:
    def __init__(self):
        self.conversa = _conversa()

    def recentes(self):
        return self.conversa


def test_ponte_avisa_so_quando_o_secretario_fala_de_novo(motor, conta):
    net = Internet()
    sb = Supabase(URL, CHAVE, transporte=net)
    p = PonteNuvem(motor.cfg, sb, DONO, motor.estado, motor.relogio, montar_painel=lambda cfg: {})
    p.chat = ChatFalso()
    p.aviso = AvisoPush.montar({ENV_CONTA: str(conta)}, sb, DONO, transporte=net)
    p.sincronizar()  # primeira rodada: só marca
    p.sincronizar()  # nada mudou
    assert net.enviados == []
    p.chat.conversa = _conversa(_fala(SEGREDO, quando="t9"))
    p.sincronizar()
    assert len(net.enviados) == 1 and p.situacao.erro == ""
    assert net.painel["conversa"]["dados"]["mensagens"][-1]["texto"] == SEGREDO  # o app lê o texto pelo painel


def test_ponte_com_chat_desligado_nunca_avisa(motor, conta):
    net = Internet()
    sb = Supabase(URL, CHAVE, transporte=net)
    p = PonteNuvem(motor.cfg, sb, DONO, motor.estado, motor.relogio, montar_painel=lambda cfg: {})
    p.aviso = AvisoPush.montar({ENV_CONTA: str(conta)}, sb, DONO, transporte=net)
    p.sincronizar()
    assert net.enviados == [] and "conversa" in net.painel


def test_falha_do_aviso_nao_vira_erro_da_ponte(motor, conta):
    net = Internet(fcm_status=500)
    sb = Supabase(URL, CHAVE, transporte=net)
    p = PonteNuvem(motor.cfg, sb, DONO, motor.estado, motor.relogio, montar_painel=lambda cfg: {})
    p.chat = ChatFalso()
    p.aviso = AvisoPush.montar({ENV_CONTA: str(conta)}, sb, DONO, transporte=net)
    p.sincronizar()
    p.chat.conversa = _conversa(_fala("um", quando="t1"))
    p.sincronizar()
    assert p.situacao.erro == "" and "500" in p.aviso.situacao.erro
    mod = ModuloNuvem(p)
    assert "Último erro do aviso" in mod._comando("").texto
