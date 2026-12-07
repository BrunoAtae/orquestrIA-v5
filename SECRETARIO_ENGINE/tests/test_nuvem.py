"""P-56, Fase 3 (02/12/2026): ponte com o celular pelo Supabase. Tudo com um Supabase de mentira."""
import json
from urllib.parse import parse_qs, urlparse

import pytest

from app.core.contracts import Status, TaskType
from app.financas.caderno import CadernoFinancas
from app.modulos.nuvem import ModuloNuvem
from app.nuvem.ponte import ORIGEM, PonteNuvem
from app.nuvem.supabase import NuvemErro, Supabase

URL = "https://abcdefghijklmnop.supabase.co"
CHAVE = "sb_secret_" + "x" * 30
DONO = "11111111-2222-3333-4444-555555555555"

NOTIF = {"pacote": "com.nu.production", "titulo": "Compra aprovada",
         "texto": "Compra de R$ 45,90 APROVADA em PADARIA PAO QUENTE para o cartão com final 1234.",
         "postado_em": 1_796_300_000_000}


PUBLICA = "sb_publishable_" + "p" * 30
EMAIL, SENHA = "dono@exemplo.com", "senha-muito-secreta-123"
OUTRO = "99999999-2222-3333-4444-555555555555"


class NuvemFalsa:
    """Imita o Supabase só no que a ponte usa: o login (/auth/v1/token) e a API REST com as regras (RLS) do
    004_login_do_pc.sql. Com a chave secreta passa por cima das regras, como o de verdade. Guarda tudo o que recebeu."""

    def __init__(self, caixa=None, falhar=False, contas=None, sem_004=False, nada_muda=False):
        self.caixa = [dict(x) for x in (caixa or [])]
        self.painel: dict[tuple[str, str], dict] = {}
        self.chamadas: list[tuple[str, str, dict]] = []
        self.corpos: list[bytes] = []
        self.falhar = falhar
        self.contas = contas if contas is not None else {EMAIL: (SENHA, DONO)}
        self.sem_004 = sem_004       # banco sem as regras do 004: o login só lê
        self.nada_muda = nada_muda   # regra torta: o PATCH responde OK mas não muda nenhuma linha
        self.passes: dict[str, str] = {}     # passe de acesso -> dono
        self.renovacoes: dict[str, str] = {}  # passe de renovar -> dono (usado uma vez só, como o de verdade)
        self.logins = 0
        self.renovados = 0
        self._n = 0
        self.expira_em = 3600

    def _novo_passe(self, dono):
        self._n += 1
        acesso, renovar = f"eyJacesso{self._n}.x.y", f"renovar{self._n}"
        self.passes[acesso], self.renovacoes[renovar] = dono, dono
        # expires_at torto (relógio do servidor diferente do PC): o PC deve se guiar pelo próprio relógio (expires_in)
        return 200, json.dumps({"access_token": acesso, "refresh_token": renovar, "expires_in": self.expira_em,
                                "expires_at": 0,
                                "token_type": "bearer", "user": {"id": dono, "email": "x"}}).encode()

    def vencer_passes(self):
        """O Supabase deixou de aceitar os passes de acesso (venceu, foi revogado...)."""
        self.passes.clear()

    def _auth(self, url, cab, corpo):
        if cab.get("apikey") != PUBLICA:
            return 401, b'{"message":"Invalid API key"}'
        q = parse_qs(urlparse(url).query)
        j = json.loads(corpo)
        if q["grant_type"][0] == "password":
            conta = self.contas.get(j.get("email"))
            if not conta or conta[0] != j.get("password"):
                # o de verdade não ecoa a senha; este ecoa de propósito, para provar que o erro não mostra o corpo
                return 400, json.dumps({"error": "invalid_grant", "eco": j}).encode()
            self.logins += 1
            return self._novo_passe(conta[1])
        dono = self.renovacoes.pop(j.get("refresh_token"), None)
        if dono is None:
            return 400, b'{"error":"invalid_grant","error_description":"Refresh Token Not Found"}'
        self.renovados += 1
        return self._novo_passe(dono)

    def __call__(self, metodo, url, cab, corpo):
        self.chamadas.append((metodo, url, cab))
        self.corpos.append(corpo or b"")
        u = urlparse(url)
        if u.path == "/auth/v1/token":
            return self._auth(url, cab, corpo)
        if self.falhar:
            return 500, f'{{"message":"falhou com {cab["Authorization"]} e {cab["apikey"]}"}}'.encode()
        passe = cab["Authorization"].removeprefix("Bearer ")
        if passe == CHAVE and cab["apikey"] == CHAVE:
            quem = None  # chave secreta: passa por cima das regras
        elif cab["apikey"] == PUBLICA and passe in self.passes:
            quem = self.passes[passe]
        else:
            return 401, f'{{"code":"PGRST301","message":"JWT expired {passe}"}}'.encode()
        q = parse_qs(u.query)
        ver = (lambda x: True) if quem is None else (lambda x: x["dono"] == quem)
        if u.path.endswith("/caixa_entrada") and metodo == "GET":
            dono = q["dono"][0].removeprefix("eq.")
            itens = [x for x in self.caixa if ver(x) and x["dono"] == dono and x.get("processado_em") is None]
            return 200, json.dumps([{k: x[k] for k in ("id", "tipo", "dados", "criado_em")} for x in itens]).encode()
        if u.path.endswith("/caixa_entrada") and metodo == "PATCH":
            assert "dono" in q, "marcar sem filtrar pelo dono"
            if quem is not None and self.sem_004:
                return 403, b'{"code":"42501","message":"permission denied for table caixa_entrada"}'
            id_, dono = int(q["id"][0].removeprefix("eq.")), q["dono"][0].removeprefix("eq.")
            mudou = []
            if self.nada_muda:
                return 200, b"[]"
            for x in self.caixa:
                if x["id"] == id_ and x["dono"] == dono and ver(x) and (quem is None or x.get("processado_em") is None):
                    x.update(json.loads(corpo))
                    mudou.append({"id": x["id"]})
            return 200, json.dumps(mudou).encode()
        if u.path.endswith("/painel") and metodo == "POST":
            linhas = json.loads(corpo)
            if quem is not None and (self.sem_004 or any(linha["dono"] != quem for linha in linhas)):
                return 403, b'{"code":"42501","message":"new row violates row-level security policy"}'
            for linha in linhas:
                self.painel[(linha["dono"], linha["chave"])] = linha
            return 201, b""
        return 404, b"{}"


def _item(id_, dados, dono=DONO, tipo="notificacao_banco"):
    return {"id": id_, "dono": dono, "tipo": tipo, "dados": dados, "criado_em": "2026-12-02T20:00:00Z"}


def _ponte(motor, nuvem, painel=None):
    cliente = Supabase(URL, CHAVE, transporte=nuvem)
    return PonteNuvem(motor.cfg, cliente, DONO, motor.estado, motor.relogio,
                      montar_painel=painel or (lambda cfg: {"humor": {"media_7": 4.0}}))


def _girar(motor, voltas=8):
    for _ in range(voltas):
        motor.orquestrador.ciclo()


# ---------------------------------------------------------------- cliente
def test_cliente_recusa_url_errada_e_sem_chave():
    with pytest.raises(NuvemErro):
        Supabase("https://supabase.com/dashboard/project/abc", CHAVE)
    with pytest.raises(NuvemErro):
        Supabase(URL, "")


def test_erro_do_supabase_nunca_mostra_a_chave(motor):
    p = _ponte(motor, NuvemFalsa(falhar=True))
    p.sincronizar()
    assert p.situacao.erro and CHAVE not in p.situacao.erro and "***" in p.situacao.erro


# ---------------------------------------------------------------- caixa de entrada
def test_notificacao_do_celular_vira_gasto_e_o_texto_some_da_nuvem(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF), _item(2, NOTIF)])  # o celular mandou 2 vezes a mesma
    p = _ponte(motor, nuvem)
    p.sincronizar()
    assert p.situacao.erro == "" and p.situacao.recebidos == 2
    _girar(motor)
    regs = CadernoFinancas(motor.cfg.pasta_estado).registros()
    assert len(regs) == 1 and regs[0].centavos == 4590 and regs[0].loja == "PADARIA PAO QUENTE"
    for x in nuvem.caixa:  # marcado e com o conteúdo apagado
        assert x["processado_em"] and x["dados"] == {} and x["resultado"].startswith("pedido REQ-")
    req = motor.estado.carregar(nuvem.caixa[0]["resultado"].split()[1])
    assert req.from_ == ORIGEM and req.task_type is TaskType.FINANCAS_LANCAR and req.status is Status.COMPLETED
    # a próxima rodada não encontra nada pendente
    p.sincronizar()
    assert p.situacao.recebidos == 2


@pytest.mark.parametrize("dados,motivo", [
    ({**NOTIF, "pacote": "com.whatsapp"}, "não é gasto"),
    ({**NOTIF, "extra": "x"}, "formato inválido"),
    ({"texto": "sem nada"}, "formato inválido"),
])
def test_o_que_nao_serve_e_descartado_apagado_e_sem_pedido(motor, dados, motivo):
    nuvem = NuvemFalsa([_item(1, dados)])
    _ponte(motor, nuvem).sincronizar()
    x = nuvem.caixa[0]
    assert x["processado_em"] and x["dados"] == {} and motivo in x["resultado"]
    assert "pedido" not in x["resultado"]
    assert CadernoFinancas(motor.cfg.pasta_estado).registros() == []


def test_so_busca_a_caixa_do_dono(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF, dono=OUTRO)])
    _ponte(motor, nuvem).sincronizar()
    assert nuvem.caixa[0].get("processado_em") is None  # de outra pessoa: nem tocado


def test_financas_desligadas_descarta(motor):
    motor.cfg.dados["modulos_desligados"] = ["financas"]
    nuvem = NuvemFalsa([_item(1, NOTIF)])
    _ponte(motor, nuvem).sincronizar()
    assert "desligadas" in nuvem.caixa[0]["resultado"]


# ---------------------------------------------------------------- painel
def test_painel_so_manda_o_que_mudou(motor):
    estado = {"humor": {"media_7": 4.0}, "metas": {"metas": []}}
    nuvem = NuvemFalsa()
    p = _ponte(motor, nuvem, painel=lambda cfg: estado)
    p.sincronizar()
    # + conversa (aviso de chat desligado) e o batimento
    assert set(nuvem.painel) == {(DONO, "humor"), (DONO, "metas"), (DONO, "conversa"), (DONO, "batimento")}
    assert p.situacao.publicados == 4
    p.sincronizar()
    assert p.situacao.publicados == 4  # nada mudou e o batimento é a cada minuto: nada enviado
    estado["humor"] = {"media_7": 3.0}
    p.sincronizar()
    assert p.situacao.publicados == 5 and nuvem.painel[(DONO, "humor")]["dados"] == {"media_7": 3.0}


def test_painel_de_verdade_tem_os_4_blocos(motor):
    from app.nuvem.ponte import blocos_do_painel
    blocos = blocos_do_painel(motor.cfg)
    assert set(blocos) == {"quadro", "humor", "metas", "financas"}
    motor.cfg.dados["modulos_desligados"] = ["humor"]
    assert "humor" not in blocos_do_painel(motor.cfg)


# ---------------------------------------------------------------- módulo
def test_modulo_parado_diz_o_que_falta(motor):
    mod = next(x for x in motor.modulos if x.nome == "nuvem")
    assert mod.ponte is None and "supabase_dono" in mod.motivo_parada
    assert "parada" in motor.roteador.decidir("/nuvem").texto
    mod.rodada()  # parado: não faz nada


def test_modulo_com_dono_mas_sem_chave_diz_o_que_falta(cfg, relogio):
    from app.motor import montar
    cfg.dados["supabase_dono"] = DONO
    mod = next(x for x in montar(cfg, relogio=relogio).modulos if x.nome == "nuvem")
    assert mod.ponte is None and "SUPABASE_URL" in mod.motivo_parada


def test_modulo_roda_no_fio_e_respeita_o_intervalo(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF)])
    relogio = [100.0]
    mod = ModuloNuvem(_ponte(motor, nuvem), a_cada_s=30, relogio_s=lambda: relogio[0])
    mod.rodada()
    mod._fio.join(5)
    assert mod.ponte.situacao.recebidos == 1
    chamadas = len(nuvem.chamadas)
    relogio[0] += 10
    mod.rodada()  # ainda não deu 30 s
    assert len(nuvem.chamadas) == chamadas
    relogio[0] += 25
    mod.rodada()
    mod._fio.join(5)
    assert len(nuvem.chamadas) > chamadas
    texto = mod._comando("").texto
    assert "ligada" in texto and "Chegaram do celular: 1" in texto


# ---------------------------------------------------------------- revisão de 03/12/2026
def test_batimento_a_cada_minuto_mesmo_sem_mudanca(motor, monkeypatch):
    import app.nuvem.ponte as mod
    t = [1000.0]
    monkeypatch.setattr(mod.time, "monotonic", lambda: t[0])
    nuvem = NuvemFalsa()
    p = _ponte(motor, nuvem)
    p.sincronizar()
    primeiro = nuvem.painel[(DONO, "batimento")]["dados"]["agora"]
    assert primeiro == motor.relogio().isoformat(timespec="seconds")
    antes = p.situacao.publicados
    t[0] += 30
    p.sincronizar()
    assert p.situacao.publicados == antes  # meio minuto: ainda não
    t[0] += 31
    motor.relogio.andar(minutes=1)
    p.sincronizar()
    assert nuvem.painel[(DONO, "batimento")]["dados"]["agora"] > primeiro


def test_bloco_com_defeito_nao_impede_os_outros(motor, monkeypatch):
    from app.api import porta
    from app.nuvem.ponte import blocos_do_painel

    def quebra(cfg):
        raise KeyError("x")
    monkeypatch.setattr(porta, "humor", quebra)
    blocos = blocos_do_painel(motor.cfg)
    assert "humor" not in blocos and {"quadro", "metas", "financas"} <= set(blocos)


def test_chat_desligado_o_app_ve_aviso(motor):
    nuvem = NuvemFalsa()
    p = _ponte(motor, nuvem)
    p.sincronizar()
    assert "desligado" in nuvem.painel[(DONO, "conversa")]["dados"]["mensagens"][0]["texto"]


def test_modulo_com_intervalo_torto_fica_parado_com_motivo(cfg, relogio):
    from app.motor import montar
    cfg.dados["nuvem_a_cada_s"] = "abc"
    mod = next(x for x in montar(cfg, relogio=relogio).modulos if x.nome == "nuvem")
    assert mod.ponte is None and "número de segundos" in mod.motivo_parada


# ---------------------------------------------------------------- 03/12/2026: o PC entra como o dono (sem a chave secreta)
class Tempo:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def _cliente_login(nuvem, tempo=None, senha=SENHA, dono=DONO):
    return Supabase(URL, PUBLICA, transporte=nuvem, email=EMAIL, senha=senha, dono=dono, agora=tempo or Tempo())


def _ponte_login(motor, nuvem, tempo=None, senha=SENHA):
    return PonteNuvem(motor.cfg, _cliente_login(nuvem, tempo, senha), DONO, motor.estado, motor.relogio,
                      montar_painel=lambda cfg: {"humor": {"media_7": 4.0}})


def _auths(nuvem):
    return [c for c in nuvem.chamadas if "/auth/v1/token" in c[1]]


def test_login_entra_como_o_dono_com_a_chave_publica(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF), _item(2, NOTIF, dono=OUTRO)])
    p = _ponte_login(motor, nuvem)
    p.sincronizar()
    assert p.situacao.erro == "" and p.situacao.recebidos == 1 and nuvem.logins == 1
    assert nuvem.caixa[0]["processado_em"] and nuvem.caixa[0]["dados"] == {}
    assert nuvem.caixa[1].get("processado_em") is None  # de outra pessoa: o banco nem mostra
    assert (DONO, "humor") in nuvem.painel and p.cliente.uid == DONO and not p.cliente.inseguro
    for metodo, url, cab in nuvem.chamadas:
        assert cab["apikey"] == PUBLICA and "sb_secret_" not in json.dumps(cab)
        if "/rest/v1/" in url:
            assert cab["Authorization"].startswith("Bearer eyJacesso")
    p.sincronizar()
    assert nuvem.logins == 1  # o passe vale: não entra de novo a cada rodada


def test_passe_perto_de_vencer_e_renovado_sem_senha(motor):
    tempo = Tempo()
    nuvem = NuvemFalsa()
    p = _ponte_login(motor, nuvem, tempo)
    p.sincronizar()
    tempo.t += 3600 - 30  # faltam 30 s para vencer
    p.sincronizar()
    assert p.situacao.erro == "" and nuvem.logins == 1 and nuvem.renovados == 1
    tempo.t += 3600 - 30
    p.sincronizar()
    assert nuvem.logins == 1 and nuvem.renovados == 2  # o passe de renovar novo foi guardado


def test_renovacao_recusada_entra_de_novo_com_a_senha(motor):
    tempo = Tempo()
    nuvem = NuvemFalsa()
    p = _ponte_login(motor, nuvem, tempo)
    p.sincronizar()
    nuvem.renovacoes.clear()  # o Supabase esqueceu o passe de renovar
    tempo.t += 3600
    p.sincronizar()
    assert p.situacao.erro == "" and nuvem.logins == 2


def test_401_vira_novo_login_e_repete_uma_vez(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF)])
    p = _ponte_login(motor, nuvem)
    p.cliente.publicar(DONO, "humor", {"x": 1}, "2026-12-03T10:00:00")
    nuvem.vencer_passes()
    p.sincronizar()
    assert p.situacao.erro == "" and nuvem.logins == 2 and nuvem.caixa[0]["processado_em"]


def test_401_de_novo_depois_do_login_vira_erro_sem_laco(motor):
    nuvem = NuvemFalsa()
    cliente = _cliente_login(nuvem)
    cliente.publicar(DONO, "humor", {}, "x")
    nuvem.passes = type("SempreVencido", (dict,), {"__contains__": lambda self, k: False})()
    with pytest.raises(NuvemErro, match="recusou o passe logo depois de entrar"):
        cliente.publicar(DONO, "humor", {"y": 1}, "x")
    assert nuvem.logins == 2  # entrou de novo uma vez só
    with pytest.raises(NuvemErro, match="esperando"):
        cliente.publicar(DONO, "humor", {"y": 1}, "x")
    assert nuvem.logins == 2 and len(_auths(nuvem)) == 2  # freio: não entra com a senha a cada 5 s


def test_senha_recusada_freia_e_nao_mostra_segredo(motor, caplog):
    tempo = Tempo()
    nuvem = NuvemFalsa()
    p = _ponte_login(motor, nuvem, tempo, senha="senha-errada-456")
    caplog.set_level("DEBUG")
    p.sincronizar()
    erro = p.situacao.erro
    assert "recusou o e-mail ou a senha" in erro and len(_auths(nuvem)) == 1
    p.sincronizar()
    p.sincronizar()
    assert len(_auths(nuvem)) == 1  # freio: não martela o login a cada 5 s
    tempo.t += 601
    p.sincronizar()
    assert len(_auths(nuvem)) == 2
    tudo = erro + p.situacao.erro + caplog.text
    for segredo in ("senha-errada-456", EMAIL, PUBLICA):
        assert segredo not in tudo


def test_erro_do_rest_no_login_nunca_mostra_segredo(motor, caplog):
    nuvem = NuvemFalsa()
    p = _ponte_login(motor, nuvem)
    p.cliente.publicar(DONO, "humor", {}, "x")  # entra
    passe = next(iter(nuvem.passes))
    nuvem.falhar = True  # o corpo do erro ecoa o passe e a chave
    caplog.set_level("DEBUG")
    p.sincronizar()
    tudo = p.situacao.erro + caplog.text
    assert "500" in p.situacao.erro and "***" in p.situacao.erro
    for segredo in (passe, SENHA, PUBLICA, "renovar1"):
        assert segredo not in tudo


def test_conta_que_nao_e_a_do_supabase_dono_e_recusada(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF)], contas={EMAIL: (SENHA, OUTRO)})
    p = _ponte_login(motor, nuvem)
    p.sincronizar()
    assert "supabase_dono" in p.situacao.erro and nuvem.caixa[0].get("processado_em") is None
    assert not [c for c in nuvem.chamadas if "/rest/v1/" in c[1]]  # nem chegou a pedir dados


def test_marcar_filtra_por_id_e_dono_e_recusa_outro_dono(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF), _item(2, NOTIF, dono=OUTRO)])
    cliente = _cliente_login(nuvem)
    cliente.marcar(DONO, 1, "2026-12-03T10:00:00", "ok")
    patch = [c for c in nuvem.chamadas if c[0] == "PATCH"][0]
    assert f"dono=eq.{DONO}" in patch[1] and "id=eq.1" in patch[1]
    with pytest.raises(NuvemErro, match="não é a conta do login"):
        cliente.marcar(OUTRO, 2, "2026-12-03T10:00:00", "ok")
    with pytest.raises(NuvemErro, match="não é a conta do login"):
        cliente.pendentes(OUTRO)
    with pytest.raises(NuvemErro, match="não é a conta do login"):
        cliente.publicar(OUTRO, "humor", {}, "x")
    assert nuvem.caixa[1].get("processado_em") is None and (OUTRO, "humor") not in nuvem.painel


def test_rls_da_nuvem_falsa_barra_outro_dono_mesmo_sem_a_conferencia_do_pc(motor):
    """Prova que o banco (as regras do 004) segura sozinho, se a conferência do PC falhasse."""
    nuvem = NuvemFalsa([_item(2, NOTIF, dono=OUTRO)])
    cliente = _cliente_login(nuvem)
    cliente._conferir_dono = lambda dono: None  # desliga a conferência do PC
    cliente.publicar(DONO, "humor", {}, "x")  # entra
    assert cliente.pendentes(OUTRO) == []
    with pytest.raises(NuvemErro, match="não deixou marcar"):
        cliente.marcar(OUTRO, 2, "x", "ok")
    with pytest.raises(NuvemErro, match="403"):
        cliente.publicar(OUTRO, "humor", {}, "x")
    assert nuvem.caixa[0].get("processado_em") is None and (OUTRO, "humor") not in nuvem.painel


def test_sem_o_sql_004_o_erro_diz_o_que_fazer(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF)], sem_004=True)
    p = _ponte_login(motor, nuvem)
    p.sincronizar()
    assert "403" in p.situacao.erro and "004_login_do_pc.sql" in p.situacao.erro
    assert nuvem.caixa[0].get("processado_em") is None


def test_marcar_que_nao_muda_nada_nao_passa_calado(motor):
    nuvem = NuvemFalsa([_item(1, NOTIF)], nada_muda=True)
    p = _ponte_login(motor, nuvem)
    p.sincronizar()
    assert "não deixou marcar o item 1" in p.situacao.erro and "004" in p.situacao.erro


# ---------------------------------------------------------------- módulo: qual jeito de entrar
def _modulo_com_env(cfg, relogio, texto):
    from app.motor import montar
    cfg.dados["supabase_dono"] = DONO
    cfg.env_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.env_path.write_text(texto, encoding="utf-8")
    return next(x for x in montar(cfg, relogio=relogio).modulos if x.nome == "nuvem")


def test_modulo_com_login_entra_como_o_dono(cfg, relogio):
    mod = _modulo_com_env(cfg, relogio, f"SUPABASE_URL={URL}\nSUPABASE_CHAVE_PUBLICA={PUBLICA}\n"
                                        f"SUPABASE_EMAIL={EMAIL}\nSUPABASE_SENHA={SENHA}\nSUPABASE_SECRET_KEY={CHAVE}\n")
    assert mod.ponte is not None and mod.ponte.cliente.login and not mod.ponte.cliente.inseguro
    texto = mod._comando("").texto
    assert "login da sua conta" in texto and SENHA not in texto and EMAIL not in texto


def test_modulo_so_com_a_chave_secreta_funciona_com_aviso(cfg, relogio):
    mod = _modulo_com_env(cfg, relogio, f"SUPABASE_URL={URL}\nSUPABASE_SECRET_KEY={CHAVE}\n")
    assert mod.ponte is not None and mod.ponte.cliente.inseguro
    texto = mod._comando("").texto
    assert "chave secreta" in texto and "TODAS as contas" in texto and "004_login_do_pc.sql" in texto
    assert CHAVE not in texto


@pytest.mark.parametrize("env,falta", [
    (f"SUPABASE_EMAIL={EMAIL}\nSUPABASE_SENHA={SENHA}\n", "SUPABASE_CHAVE_PUBLICA"),
    (f"SUPABASE_CHAVE_PUBLICA={PUBLICA}\nSUPABASE_SENHA={SENHA}\n", "SUPABASE_EMAIL"),
    (f"SUPABASE_CHAVE_PUBLICA={PUBLICA}\nSUPABASE_EMAIL={EMAIL}\n", "SUPABASE_SENHA"),
    (f"SUPABASE_CHAVE_PUBLICA={CHAVE}\nSUPABASE_EMAIL={EMAIL}\nSUPABASE_SENHA={SENHA}\n", "chave SECRETA"),
    ("", "SUPABASE_CHAVE_PUBLICA, SUPABASE_EMAIL e SUPABASE_SENHA"),
])
def test_modulo_com_login_incompleto_para_e_nunca_volta_para_a_chave_secreta(cfg, relogio, env, falta):
    mod = _modulo_com_env(cfg, relogio, f"SUPABASE_URL={URL}\nSUPABASE_SECRET_KEY={CHAVE}\n" * bool(env) +
                          (env or f"SUPABASE_URL={URL}\n"))
    assert mod.ponte is None and falta in mod.motivo_parada
    for segredo in (SENHA, EMAIL, CHAVE, PUBLICA):
        assert segredo not in mod.motivo_parada
