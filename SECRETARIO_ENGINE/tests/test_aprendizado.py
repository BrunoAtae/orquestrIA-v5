"""Aprendizado da noite (05/12/2026): coletor, presets por contagem, o Sonnet conferido pelo Python, a rodada e a API.
Supabase, login e IA de mentira; o motor e a API são os de verdade."""
import json
from types import SimpleNamespace

import pytest

from app.api.aprendizado_nuvem import rotas_aprendizado
from app.aprendizado import presets
from app.aprendizado.aprendiz import Aprendiz, ler_resposta
from app.aprendizado.coletor import Troca, pessoas_ativas, trocas
from app.aprendizado.rodada import RodadaAprendizado, frase_resumo, montar_rodada
from app.core.contracts import TaskType
from app.juncao_nuvem import MemoriaNuvem
from app.memory.rag.banco import BancoMemoria
from app.memory.rag.embedder import EmbedderFalso
from app.memory.rag.indice import IndiceMemoria
from app.memory.rag.preferencias import Preferencias
from tests.nuvem_api import HA, HB, A, E, nuvem  # noqa: F401 - fixture
from tests.test_secretario_ia import GatewayFalso

FRASE = "bora ver aquela parada do mercado"
HAIKU = {"tipo": "sec_ver", "payload": {"o_que": "compras"}}
NOITE = {
    "perfil": "Fala curto e informal. Chama a lista de compras de 'parada do mercado'.",
    "preferencias": [{"chave": "tratamento", "valor": "chefe"}, {"chave": "inventada", "valor": "x"},
                     {"chave": "cidade", "valor": "toma o remédio às 8h"}],
    "fatos": [{"assunto": "Contador", "texto": "O contador da Vitale é o João"},
              {"assunto": "Banco", "texto": "a senha do banco é 1234"}],
    "iniciativas": [{"texto": "Toda manhã mostrar a lista de compras", "por_que": "pediu 3 vezes hoje"}],
}


def T(texto, nivel="haiku", acao="sec_ver", payload=None, tipo="ver"):
    return Troca("2026-12-04T10:00:00-03:00", texto, "ok", tipo, nivel, acao,
                 {"o_que": "compras"} if payload is None else payload)


class GatewayNoite:
    """O Gateway que o aprendiz usa (`chamar` com o PedidoIA inteiro)."""

    def __init__(self, resposta=None, erro=None):
        self.resposta, self.erro, self.pedidos = resposta or NOITE, erro, []

    def chamar(self, pedido):
        self.pedidos.append(pedido)
        if self.erro:
            raise self.erro
        return SimpleNamespace(texto=json.dumps(self.resposta, ensure_ascii=False))


def _memoria():
    banco = BancoMemoria()
    return MemoriaNuvem(IndiceMemoria(banco, EmbedderFalso()), Preferencias(banco), None)


# ---------------------------------------------------------------- presets: contagem por script
def test_tres_iguais_pelo_haiku_viram_candidato():
    [c] = presets.candidatos([T("Bora ver aquela parada do mercado!"), T(FRASE), T("bora ver aquela parada do mércado")])
    assert c.gatilho == FRASE and c.tipo is TaskType.SEC_VER and c.payload == {"o_que": "compras"} and c.vezes == 3
    assert "sem pensar" in c.resumo()


@pytest.mark.parametrize("lista", [
    [T(FRASE), T(FRASE)],                                                       # só 2 vezes
    [T(FRASE), T(FRASE), T(FRASE, nivel="regras")],                             # regra fixa já resolve de graça
    [T(FRASE), T(FRASE), T(FRASE, payload={"o_que": "contas"})],                # nem sempre a mesma coisa
    [T(FRASE, acao="sec_lembrete_criar", tipo="pedido", payload={"texto": "x"})] * 3,   # lembrete nunca
    [T(FRASE, acao="int_agenda_ler", payload={"dia": "2026-12-10"})] * 3,       # data escrita vence
    [T(FRASE, tipo="pergunta")] * 3,                                            # o Haiku só perguntou
])
def test_nao_vira_candidato(lista):
    assert presets.candidatos(lista) == []


# ---------------------------------------------------------------- o que a IA devolve passa pelo Python
def test_resposta_da_ia_e_conferida():
    a = ler_resposta(json.dumps(NOITE))
    assert a.perfil.startswith("Fala curto")
    assert a.preferencias == {"tratamento": "chefe"}                    # chave fora da lista e saúde ficam de fora
    assert a.fatos == [("Contador", "O contador da Vitale é o João")]   # senha fica de fora
    assert a.iniciativas == [("Toda manhã mostrar a lista de compras", "pediu 3 vezes hoje")]
    com_saude = ler_resposta(json.dumps({**NOITE, "perfil": "Toma remédio para ansiedade"}))
    assert com_saude.perfil == ""
    with pytest.raises(ValueError):
        ler_resposta("não é json")


# ---------------------------------------------------------------- de ponta a ponta, pelo app
def _ligar(n, gw_haiku):
    from app.secretario.conversa import ResponderSecretario
    mod = next(m for m in n.motor.modulos if m.nome == "secretario_nuvem")
    mod.conversa.responder = ResponderSecretario(mod.servicos, gateway=gw_haiku)
    if not getattr(n, "rotas", False):
        n.app.include_router(rotas_aprendizado(n.app.state.ctx))
        n.rotas = True


def _dizer(n, texto, h=HA):
    rid = n.cli.post("/v1/mensagens", json={"texto": texto}, headers=h).json()["request_id"]
    n.girar()
    return n.arm.estado.carregar(rid).result


def _rodada(n, gw=None, memoria=None):
    aprendiz = Aprendiz(n.arm.cliente, gw or GatewayNoite(), memoria, n.arm.registros, relogio=n.relogio)
    return RodadaAprendizado(n.arm.cliente, aprendiz, n.relogio, n.arm.registros)


def test_resposta_marca_quem_resolveu(nuvem):  # noqa: F811
    _ligar(nuvem, GatewayFalso(HAIKU))
    r = _dizer(nuvem, FRASE)
    assert (r["nivel"], r["acao"], r["acao_payload"]) == ("haiku", "sec_ver", {"o_que": "compras"})
    assert _dizer(nuvem, "comprar leite")["nivel"] == "regras"
    [t1, t2] = trocas(nuvem.arm.cliente, A, nuvem.relogio().replace(hour=0))
    assert (t1.texto, t1.nivel, t1.acao) == (FRASE, "haiku", "sec_ver")
    assert (t2.nivel, t2.acao, t2.payload) == ("regras", "sec_compras_adicionar", {"itens": ["leite"]})
    assert pessoas_ativas(nuvem.arm.cliente, nuvem.relogio().replace(hour=0)) == [(A, E)]


def test_noite_aprende_propoe_e_nao_repete(nuvem):  # noqa: F811
    haiku = GatewayFalso(HAIKU)
    _ligar(nuvem, haiku)
    for _ in range(3):
        _dizer(nuvem, FRASE)
    _dizer(nuvem, "minha senha do banco é 4321, guarda aí")   # segredo: nem vai para a IA da noite
    memoria, noite = _memoria(), GatewayNoite()
    rodada = _rodada(nuvem, noite, memoria)
    assert rodada.uma_volta() == {"feitos": 0, "falhas": 0}   # 10h: ainda não é hora
    nuvem.relogio.andar(hours=13, minutes=40)                  # 23:40
    assert rodada.uma_volta() == {"feitos": 1, "falhas": 0}
    [pedido] = noite.pedidos
    assert (pedido.papel, pedido.modelo, pedido.dono) == ("secretario", "sonnet", A) and pedido.json_schema
    assert FRASE in pedido.texto and "4321" not in pedido.texto and "conversas_do_dia" in pedido.texto
    # o que foi gravado
    assert nuvem.falso.tabela("perfil_aprendido")[0]["texto"].startswith("Fala curto")
    assert memoria.preferencias.listar(A, E) == {"tratamento": "chefe"}
    [achado] = memoria.indice.buscar(A, E, "quem é o contador?", k=1)
    assert achado.origem == "aprendido" and "João" in achado.texto
    assert not any("1234" in x["texto"] for x in memoria.indice.banco.tabelas["memoria_trechos"])
    props = {x["tipo"]: x for x in nuvem.falso.tabela("aprendizado_propostas")}
    assert set(props) == {"preset", "iniciativa"} and all(x["situacao"] == "pendente" for x in props.values())
    assert props["preset"]["dados"]["vezes"] == 3
    [reg] = [x for x in nuvem.falso.tabela("registro_operacao") if x["tipo"] == "aprendizado"]
    assert reg["situacao"] == "ok" and "2 sugestão" in reg["resumo"] and "João" not in reg["resumo"]
    # uma vez por dia: a volta seguinte não chama a IA de novo
    assert rodada.uma_volta() == {"feitos": 0, "falhas": 0} and len(noite.pedidos) == 1
    # o Haiku passa a receber o perfil (como dado) para entender o jeito da pessoa
    _dizer(nuvem, "e a outra parada lá")
    assert "perfil_aprendido" in haiku.chamadas[-1]["sistema"] and "parada do mercado" in haiku.chamadas[-1]["sistema"]


def test_app_aprova_o_preset_e_a_frase_sai_sem_ia(nuvem):  # noqa: F811
    haiku = GatewayFalso(HAIKU)
    _ligar(nuvem, haiku)
    for _ in range(3):
        _dizer(nuvem, FRASE)
    nuvem.relogio.andar(hours=13, minutes=40)
    _rodada(nuvem).uma_volta()
    lista = nuvem.cli.get("/v1/aprendizado", headers=HA).json()["propostas"]
    assert {x["tipo"] for x in lista} == {"preset", "iniciativa"} and "dono" not in lista[0]
    assert nuvem.cli.get("/v1/aprendizado", headers=HB).json()["propostas"] == []     # a outra pessoa não vê
    preset = next(x for x in lista if x["tipo"] == "preset")
    assert nuvem.cli.post(f"/v1/aprendizado/{preset['id']}", json={"aprovar": True}, headers=HB).status_code == 404
    r = nuvem.cli.post(f"/v1/aprendizado/{preset['id']}", json={"aprovar": True}, headers=HA)
    assert r.status_code == 200 and r.json()["situacao"] == "aprovada"
    assert nuvem.cli.post(f"/v1/aprendizado/{preset['id']}", json={"aprovar": True}, headers=HA).status_code == 409
    chamadas = len(haiku.chamadas)
    res = _dizer(nuvem, "Bora ver aquela parada do mercado!")
    assert res["nivel"] == "preset" and len(haiku.chamadas) == chamadas     # resolvida sem IA
    assert _dizer(nuvem, FRASE, h=HB)["nivel"] == "haiku"                   # o atalho é só de quem aprovou
    # desfazer o atalho volta ao caminho de sempre
    [p] = nuvem.cli.get("/v1/aprendizado/presets", headers=HA).json()["presets"]
    assert p["frase"] == FRASE
    assert nuvem.cli.delete(f"/v1/aprendizado/presets/{p['id']}", headers=HB).status_code == 404
    assert nuvem.cli.delete(f"/v1/aprendizado/presets/{p['id']}", headers=HA).status_code == 200
    assert _dizer(nuvem, FRASE)["nivel"] == "haiku"
    # recusar a iniciativa; ver e esquecer o perfil
    ini = next(x for x in lista if x["tipo"] == "iniciativa")
    assert nuvem.cli.post(f"/v1/aprendizado/{ini['id']}", json={"aprovar": False}, headers=HA).json()["situacao"] \
        == "recusada"
    assert nuvem.cli.get("/v1/aprendizado/perfil", headers=HA).json()["perfil"].startswith("Fala curto")
    assert nuvem.cli.get("/v1/aprendizado/perfil", headers=HB).json()["perfil"] is None
    assert nuvem.cli.delete("/v1/aprendizado/perfil", headers=HA).json() == {"apagado": True}
    assert nuvem.cli.get("/v1/aprendizado/perfil", headers=HA).json()["perfil"] is None
    acoes = [x["acao"] for x in nuvem.falso.tabela("registro_auditoria")]
    assert "aprendizado_decidir" in acoes and "aprendizado_esquecer_perfil" in acoes


def test_ia_fora_marca_o_dia_e_ainda_propoe_presets(nuvem):  # noqa: F811
    from app.gateway.contrato import GatewayErro
    _ligar(nuvem, GatewayFalso(HAIKU))
    for _ in range(3):
        _dizer(nuvem, FRASE)
    nuvem.relogio.andar(hours=13, minutes=40)
    noite = GatewayNoite(erro=GatewayErro("provedor_fora"))
    rodada = _rodada(nuvem, noite)
    assert rodada.uma_volta() == {"feitos": 0, "falhas": 1}
    assert rodada.uma_volta() == {"feitos": 0, "falhas": 0} and len(noite.pedidos) == 1   # não insiste a noite toda
    assert [x["tipo"] for x in nuvem.falso.tabela("aprendizado_propostas")] == ["preset"]
    [reg] = [x for x in nuvem.falso.tabela("registro_operacao") if x["tipo"] == "aprendizado"]
    assert reg["situacao"] == "falhou"
    assert nuvem.falso.tabela("perfil_aprendido") == []


def test_contexto_do_maestro_leva_perfil_e_combinados(nuvem):  # noqa: F811
    nuvem.falso.tabela("perfil_aprendido").append({"dono": A, "espaco": E, "texto": "Gosta de resposta curta."})
    nuvem.falso.tabela("aprendizado_propostas").append({"id": 9, "dono": A, "espaco": E, "tipo": "iniciativa",
                                                        "chave": "x", "resumo": "Mandar o resumo toda segunda",
                                                        "dados": {}, "situacao": "aprovada"})
    memoria = _memoria()
    memoria.cliente = nuvem.arm.cliente
    texto = memoria.contexto(A, E, "monta o plano da semana")
    assert "Gosta de resposta curta." in texto and "Mandar o resumo toda segunda" in texto
    assert "perfil_aprendido" in texto      # embrulhado como dado
    from tests.nuvem_api import B
    assert memoria.contexto(B, "00000000-0000-4000-8000-000000000002", "x") == ""


def test_montar_rodada_respeita_as_variaveis(nuvem):  # noqa: F811
    cli, reg, rel = nuvem.arm.cliente, nuvem.arm.registros, nuvem.relogio
    assert montar_rodada(cli, None, None, reg, rel, {}) is None                     # sem IA, sem aprendizado
    assert montar_rodada(cli, object(), None, reg, rel, {"ORQUESTRIA_APRENDIZADO": "desligado"}) is None
    r = montar_rodada(cli, object(), None, reg, rel, {"ORQUESTRIA_APRENDIZADO_HORA": "22:15",
                                                      "ORQUESTRIA_APRENDIZADO_MODELO": "opus"})
    assert r.hora.strftime("%H:%M") == "22:15" and r.aprendiz.modelo == "opus"


def test_frase_do_resumo():
    assert frase_resumo({}) == "Li o nosso dia e não precisei mudar nada."
    assert frase_resumo({"perfil": 1, "fatos": 2, "presets": 1}) == (
        "Aprendi com o nosso dia: entendi melhor o seu jeito, guardei 2 coisa(s) que você me contou, "
        "deixei 1 sugestão(ões) para você aprovar.")


def test_rodada_da_noite_nao_trava_o_laco():
    import threading
    from app.servidor_nuvem import em_segundo_plano
    solta, vezes = threading.Event(), []

    def demorada():
        vezes.append(1)
        solta.wait(5)
    disparar = em_segundo_plano(demorada, "teste")
    disparar()          # volta na hora, mesmo com a função presa
    disparar()          # a anterior ainda roda: esta é pulada
    solta.set()
    for t in threading.enumerate():
        if t.name == "rodada-teste":
            t.join(5)
    assert vezes == [1]
    disparar()
    for t in threading.enumerate():
        if t.name == "rodada-teste":
            t.join(5)
    assert vezes == [1, 1]


# ---------------------------------------------------------------- lições do Maestro, compartilhadas (019)
from app.aprendizado.aprendiz import SCHEMA_LICOES  # noqa: E402
from app.aprendizado.licoes import Licoes, parece_pessoal  # noqa: E402

LICAO_BOA = {"titulo": "Planilha de custos precisa de categorias antes",
             "texto": "Em planilhas de custos, combinar as categorias com a pessoa antes de calcular evitou que o "
                      "revisor devolvesse a parte de totais."}


@pytest.mark.parametrize("texto,pessoal", [
    ("Combinar as categorias antes de calcular os totais", False),
    ("Mandar para joao@vitale.com.br", True), ("Ver em https://exemplo.com", True), ("Custou R$ 300", True),
    ("Ligar no 11987654321", True), ("CNPJ da empresa", True), ("prazo 12/10", True), ("a senha do sistema", True),
])
def test_licao_que_parece_pessoal_e_barrada(texto, pessoal):
    assert parece_pessoal(texto) is pessoal


class GatewayDasLicoes(GatewayNoite):
    def __init__(self, licoes):
        super().__init__()
        self.licoes = licoes

    def chamar(self, pedido):
        if pedido.json_schema == SCHEMA_LICOES:
            self.pedidos.append(pedido)
            return SimpleNamespace(texto=json.dumps({"licoes": self.licoes}, ensure_ascii=False))
        return super().chamar(pedido)


def _execucao(n, rid="REQ-20261204-0099", parcial=False):
    agora = n.relogio().isoformat()
    plano = {"resumo": "Planilha de custos da loja nova", "partes": [
        {"indice": 0, "tipo": "calculo", "briefing": "Somar os custos por categoria", "criterio": "totais batem",
         "arquivos_esperados": ["custos.csv"], "depende_de": []}]}
    n.falso.tabela("pedidos").append({
        "request_id": rid, "dono": A, "espaco": E, "task_type": "maestro_executar", "status": "completed",
        "priority": "normal", "created_at": agora, "updated_at": agora, "versao": 1, "arquivado": False,
        "dados": {"payload": {"plano": plano}, "result": {"parcial": parcial, "partes": [
            {"indice": 0, "ok": True, "motivo": "conferido", "devolvida": True}]}}})


def test_noite_escreve_licoes_pendentes_e_so_o_admin_aprova(nuvem):  # noqa: F811
    _ligar(nuvem, GatewayFalso(HAIKU))
    _dizer(nuvem, "Maestro, monta a planilha de custos")   # conversou hoje (o trabalho também conta)
    _execucao(nuvem)
    memoria = _memoria()
    memoria.cliente = nuvem.arm.cliente
    memoria.licoes = Licoes(nuvem.arm.cliente, memoria.indice.embedder)
    nuvem.app.state.memoria = memoria
    gw = GatewayDasLicoes([LICAO_BOA, {"titulo": "Orçamento", "texto": "A loja da Rua X custou R$ 30.000 no total."}])
    aprendiz = Aprendiz(nuvem.arm.cliente, gw, memoria, nuvem.arm.registros, relogio=nuvem.relogio,
                        licoes=memoria.licoes)
    nuvem.relogio.andar(hours=13, minutes=40)
    assert RodadaAprendizado(nuvem.arm.cliente, aprendiz, nuvem.relogio, nuvem.arm.registros).uma_volta()["feitos"] == 1
    [pedido_licao] = [p for p in gw.pedidos if p.json_schema == SCHEMA_LICOES]
    assert "Somar os custos por categoria" in pedido_licao.texto and "trabalhos_do_dia" in pedido_licao.texto
    [licao] = nuvem.falso.tabela("licoes_maestro")              # a do valor em reais foi barrada
    assert licao["situacao"] == "pendente" and licao["origem_pedido"] == "REQ-20261204-0099" and "dono" not in licao
    assert memoria.licoes.buscar("planilha de custos") == []    # pendente: o Maestro ainda não vê
    # só o administrador (A) vê e decide
    assert nuvem.cli.get("/v1/aprendizado/licoes", headers=HB).status_code == 403
    [vista] = nuvem.cli.get("/v1/aprendizado/licoes", headers=HA).json()["licoes"]
    assert nuvem.cli.post(f"/v1/aprendizado/licoes/{vista['id']}", json={"aprovar": True}, headers=HB).status_code \
        == 403
    assert nuvem.cli.post(f"/v1/aprendizado/licoes/{vista['id']}", json={"aprovar": True},
                          headers=HA).json()["situacao"] == "aprovada"
    assert nuvem.cli.post(f"/v1/aprendizado/licoes/{vista['id']}", json={"aprovar": True},
                          headers=HA).status_code == 409
    # aprovada: vale para TODO mundo, inclusive outra pessoa planejando algo parecido
    from tests.nuvem_api import B
    texto = memoria.contexto(B, "7c1e9a2b-2222-4a2b-9c3d-0000000000e2", "monta uma planilha de custos do mês")
    assert "combinar as categorias" in texto and "licoes_do_maestro" in texto
    # a mesma lição não entra duas vezes
    assert memoria.licoes.propor(LICAO_BOA["titulo"], LICAO_BOA["texto"]) is False


def test_sem_trabalho_do_maestro_nao_chama_a_ia_das_licoes(nuvem):  # noqa: F811
    _ligar(nuvem, GatewayFalso(HAIKU))
    _dizer(nuvem, FRASE)
    memoria = _memoria()
    memoria.licoes = Licoes(nuvem.arm.cliente, memoria.indice.embedder)
    gw = GatewayDasLicoes([LICAO_BOA])
    aprendiz = Aprendiz(nuvem.arm.cliente, gw, memoria, nuvem.arm.registros, relogio=nuvem.relogio,
                        licoes=memoria.licoes)
    nuvem.relogio.andar(hours=13, minutes=40)
    RodadaAprendizado(nuvem.arm.cliente, aprendiz, nuvem.relogio, nuvem.arm.registros).uma_volta()
    assert not [p for p in gw.pedidos if p.json_schema == SCHEMA_LICOES]
    assert nuvem.falso.tabela("licoes_maestro") == []
