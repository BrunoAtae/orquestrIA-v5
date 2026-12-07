"""F6, Tarefas 2, 3, 4, 5, 7 e 8: o fluxo da equipe com o Gateway (TomadaFalsa), o diário de efeitos de verdade e
o estado de arquivos de verdade. Nenhuma IA real."""
import json
import threading
import time

import pytest

from app.core.contracts import Status, TaskType
from app.core.idempotency import DiarioDeEfeitos
from app.core.state_manager import Estado
from app.gateway import LivroMemoria
from app.gateway.cota import CotaMaestro
from app.gateway.gateway import Gateway
from app.gateway.precos import TabelaPrecos
from app.gateway.tomadas import TomadaFalsa
from app.gateway.trava import TravaAbuso
from app.maestro.entregas import EntregasMemoria
from app.maestro.equipe import Equipe, Quem
from app.maestro.estimativa import ParametrosEstimativa
from app.maestro.plano import PlanoEquipe
from app.maestro.tarefas import TarefaExecutarEquipe, TarefaPlanejarEquipe
from app.workers.executor import Contexto

A, B = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
E = "7c1e2d3f-4a5b-4c6d-9e8f-0a1b2c3d4e5f"
PRECOS = TabelaPrecos.de_dict({"fonte": "teste", "conferido_em": "2026-12-04", "modelos": {
    m: {"entrada_micro_usd_por_milhao": 1_000_000, "saida_micro_usd_por_milhao": 1_000_000}
    for m in ("haiku", "sonnet", "opus")}})
MODELOS = {"secretario": "haiku", "maestro_planejador": "opus", "maestro_executor": "haiku",
           "maestro_revisor": "sonnet"}
PARAM = ParametrosEstimativa(caracteres_por_token=4, tokens_sistema=10, tokens_saida_por_arquivo=10,
                             tokens_saida_revisor=10, folga_devolucao_pct=0)


def parte(i, depende=(), tipo="texto", arquivos=None, **kw):
    return {"indice": i, "tipo": tipo, "briefing": f"Escreva a parte {i}", "criterio": f"tem PARTE{i}",
            "arquivos_esperados": arquivos or [f"p{i}.md"], "depende_de": list(depende), **kw}


class Roteiro:
    """Responde pelo papel. `reprovar`: índices que o revisor reprova na 1ª vez; `sempre_reprovar`: sempre."""

    def __init__(self, plano, reprovar=(), sempre_reprovar=(), barreira=None, ativos=None):
        self.plano, self.reprovar, self.sempre = plano, set(reprovar), set(sempre_reprovar)
        self.barreira, self.ativos = barreira, ativos
        self.papeis = []
        self._trava = threading.Lock()

    def __call__(self, pedido, modelo):
        with self._trava:
            self.papeis.append(pedido.papel)
        if pedido.papel == "maestro_planejador":
            return json.dumps(self.plano)
        if pedido.papel == "maestro_executor":
            if '"op"' in json.dumps(pedido.json_schema):  # receita de cálculo
                return json.dumps({"passos": [{"op": "agrupar", "colunas": ["regiao"],
                                               "agregacoes": [{"op": "soma", "coluna": "valor"}]}]})
            i = int(pedido.texto.split("Parte ")[1].split(" ")[0])
            if self.ativos is not None:
                with self._trava:
                    self.ativos["agora"] += 1
                    self.ativos["max"] = max(self.ativos["max"], self.ativos["agora"])
                time.sleep(0.05)
                with self._trava:
                    self.ativos["agora"] -= 1
            if self.barreira is not None and i in (0, 1):
                self.barreira.wait(timeout=5)  # só passa se as duas partes estiverem rodando juntas
            nomes = pedido.texto.split("Arquivos que você deve devolver: ")[1].split("\n")[0].split(", ")
            corrigido = "DEVOLVIDA" in pedido.texto
            return json.dumps({"arquivos": [{"nome": n, "conteudo": f"# PARTE{i}\n{'corrigida' if corrigido else 'v1'}"}
                                            for n in nomes]})
        if pedido.papel == "maestro_revisor":
            i = int(pedido.texto.split("tem PARTE")[1][0])
            corrigida = "corrigida" in pedido.texto
            if i in self.sempre or (i in self.reprovar and not corrigida):
                return json.dumps({"ok": False, "motivo": f"Falta a conclusão na parte {i}.", "citacao": ""})
            return json.dumps({"ok": True, "motivo": "ok", "citacao": f"PARTE{i}"})
        raise AssertionError(pedido.papel)


def gateway(relogio, roteiro, cota=10**9):
    livro = LivroMemoria(relogio)
    gw = Gateway([TomadaFalsa([roteiro], tokens=(10, 10))], PRECOS, livro, TravaAbuso(livro, relogio, 100, 1000),
                 None, CotaMaestro(livro, PRECOS, relogio, lambda d: cota), None, MODELOS, relogio)
    return gw, livro


class Diario(DiarioDeEfeitos):
    pass


def quem():
    return Quem(dono=A, espaco=E, op_id="REQ-20261204-0009")


def rodar(relogio, tmp_path, roteiro, plano, cota=10**9, max_agentes=4, entregas=None, diario=None):
    gw, livro = gateway(relogio, roteiro, cota)
    equipe = Equipe(gw, entregas or EntregasMemoria(), tmp_path / "areas", max_agentes=max_agentes)
    diario = diario or DiarioDeEfeitos(tmp_path / "efeitos", "REQ-20261204-0009", relogio)
    return equipe.executar(PlanoEquipe.model_validate(plano), quem(), diario), livro, diario


PLANO_2 = {"resumo": "Dois textos", "partes": [parte(0), parte(1)]}


def test_partes_independentes_rodam_juntas(relogio, tmp_path):
    r, _, _ = rodar(relogio, tmp_path, Roteiro(PLANO_2, barreira=threading.Barrier(2)), PLANO_2)
    assert [x["ok"] for x in r["partes"]] == [True, True] and not r["parcial"]
    assert len(r["entregas"]) == 2 and r["entregas"][0] == f"{A}/REQ-20261204-0009/p0.md"
    assert list((tmp_path / "areas").iterdir()) == []  # área apagada


def test_nunca_passa_do_limite_de_agentes(relogio, tmp_path):
    plano = {"resumo": "Quatro", "partes": [parte(i) for i in range(4)]}
    ativos = {"agora": 0, "max": 0}
    rodar(relogio, tmp_path, Roteiro(plano, ativos=ativos), plano, max_agentes=2)
    assert ativos["max"] == 2


def test_depende_de_espera_a_anterior_e_recebe_a_entrega(relogio, tmp_path):
    plano = {"resumo": "Em fila", "partes": [parte(0), parte(1, depende=[0])]}
    roteiro = Roteiro(plano)
    r, _, _ = rodar(relogio, tmp_path, roteiro, plano)
    assert all(x["ok"] for x in r["partes"])
    assert roteiro.papeis == ["maestro_executor", "maestro_revisor", "maestro_executor", "maestro_revisor"]


def test_revisor_e_outro_papel_e_uma_devolucao_so(relogio, tmp_path):
    roteiro = Roteiro(PLANO_2, reprovar=[1])
    r, _, _ = rodar(relogio, tmp_path, roteiro, PLANO_2)
    assert [x["ok"] for x in r["partes"]] == [True, True] and r["partes"][1]["devolvida"] is True
    roteiro2 = Roteiro(PLANO_2, sempre_reprovar=[1])
    r2, _, _ = rodar(relogio, tmp_path / "b", roteiro2, PLANO_2)
    assert r2["partes"][1]["ok"] is False and "conclusão" in r2["partes"][1]["motivo"]
    assert roteiro2.papeis.count("maestro_revisor") == 3  # parte 0 uma vez, parte 1 duas vezes (1 devolução)
    assert r2["parcial"] is True and len(r2["entregas"]) == 1


def test_citacao_inventada_reprova(relogio, tmp_path):
    class Inventa(Roteiro):
        def __call__(self, pedido, modelo):
            if pedido.papel == "maestro_revisor":
                return json.dumps({"ok": True, "motivo": "ok", "citacao": "trecho que não existe na entrega"})
            return super().__call__(pedido, modelo)
    r, _, _ = rodar(relogio, tmp_path, Inventa(PLANO_2), PLANO_2)
    assert not any(x["ok"] for x in r["partes"]) and "citação" in r["partes"][0]["motivo"]


def test_dependente_de_parte_que_falhou_nem_roda(relogio, tmp_path):
    plano = {"resumo": "xyz", "partes": [parte(0), parte(1, depende=[0])]}
    roteiro = Roteiro(plano, sempre_reprovar=[0])
    r, _, _ = rodar(relogio, tmp_path, roteiro, plano)
    assert r["partes"][1]["ok"] is False and "Dependia" in r["partes"][1]["motivo"]


def test_cota_no_meio_vira_falha_com_parcial(relogio, tmp_path):
    plano = {"resumo": "xyz", "partes": [parte(0), parte(1, depende=[0]), parte(2, depende=[1])]}
    r, livro, _ = rodar(relogio, tmp_path, Roteiro(plano), plano, cota=40)  # cada chamada custa 20
    assert r["partes"][0]["ok"] is True and r["parou_por_cota"] is True and r["parcial"] is True
    assert "cota" in r["partes"][2]["motivo"]
    assert len(r["entregas"]) == 1  # o que ficou pronto e aprovado é entregue como parcial


def test_queda_no_meio_nao_refaz(relogio, tmp_path):
    roteiro = Roteiro(PLANO_2)
    r, _, diario = rodar(relogio, tmp_path, roteiro, PLANO_2)
    chamadas = len(roteiro.papeis)
    r2, _, _ = rodar(relogio, tmp_path, roteiro, PLANO_2, diario=diario)  # o mesmo pedido de novo
    assert len(roteiro.papeis) == chamadas and r2["entregas"] == r["entregas"]


def test_calculo_por_receita_e_texto_com_numeros_da_tabela(relogio, tmp_path):
    entregas = EntregasMemoria()
    entregas.entradas[f"{A}/vendas.csv"] = b"regiao;valor\nSul;100\nSul;50\nNorte;30\n"
    plano = {"resumo": "Vendas", "partes": [parte(0, tipo="calculo", arquivos=["tabela.csv"],
                                                  arquivo_dados="vendas.csv")]}

    class Revisa(Roteiro):
        def __call__(self, pedido, modelo):
            if pedido.papel == "maestro_revisor":
                return json.dumps({"ok": True, "motivo": "ok", "citacao": "Sul,150"})
            return super().__call__(pedido, modelo)
    r, _, _ = rodar(relogio, tmp_path, Revisa(plano), plano, entregas=entregas)
    assert r["partes"][0]["ok"] is True
    conteudo = entregas.entregas[f"{A}/REQ-20261204-0009/tabela.csv"].decode()
    assert "Sul,150" in conteudo and "Norte,30" in conteudo  # calculado pelo pandas, não pela IA


def test_calculo_sem_o_arquivo_de_entrada_falha_com_frase(relogio, tmp_path):
    plano = {"resumo": "Vendas", "partes": [parte(0, tipo="calculo", arquivos=["t.csv"], arquivo_dados="v.csv")]}
    r, _, _ = rodar(relogio, tmp_path, Roteiro(plano), plano)
    assert r["partes"][0]["ok"] is False and "Não achei" in r["partes"][0]["motivo"]


def test_parte_pc_vira_um_trabalho_so_mesmo_com_queda(relogio, tmp_path):
    criados = []
    plano = {"resumo": "Pastas", "partes": [parte(0, tipo="pc")]}
    gw, _ = gateway(relogio, Roteiro(plano))
    equipe = Equipe(gw, EntregasMemoria(), tmp_path / "a",
                    criar_trabalho_pc=lambda dono, espaco, rid, tipo, payload: criados.append((dono, tipo)) or 77)
    diario = DiarioDeEfeitos(tmp_path / "e", "REQ-20261204-0009", relogio)
    r = equipe.executar(PlanoEquipe.model_validate(plano), quem(), diario)
    equipe.executar(PlanoEquipe.model_validate(plano), quem(), diario)
    assert criados == [(A, "organizar_pasta")] and r["partes"][0]["trabalho_pc"] == 77
    sem_pc = Equipe(gw, EntregasMemoria(), tmp_path / "b").executar(
        PlanoEquipe.model_validate(plano), quem(), DiarioDeEfeitos(tmp_path / "f", "R", relogio))
    assert sem_pc["partes"][0]["ok"] is False and "mãos locais" in sem_pc["partes"][0]["motivo"]


# ---- Tarefas do motor (planejar → OK → executar) -----------------------------------------------------------------
def _ctx(estado, tmp_path, relogio, rid):
    return Contexto(estado, tmp_path / "trab", relogio, DiarioDeEfeitos(tmp_path / "efeitos", rid, relogio),
                    lambda: False)


def test_cabe_cria_pedido_de_ok_com_porcentagem(relogio, tmp_path):
    gw, _ = gateway(relogio, Roteiro(PLANO_2), cota=1000)
    equipe = Equipe(gw, EntregasMemoria(), tmp_path / "areas")
    estado = Estado(tmp_path / "estado")
    req = estado.criar(TaskType.MAESTRO_PLANEJAR, {"pedido": "dois textos"}, origem="cli", quando=relogio())
    t = TarefaPlanejarEquipe(equipe, gw, PARAM, dono_padrao=A)
    res = t.executar(req, _ctx(estado, tmp_path, relogio, req.request_id))
    assert res["cota"]["cabe"] is True and isinstance(res["cota"]["custo_pct"], int) and res["execucao"]
    assert f"~{res['cota']['custo_pct']}% da sua cota" in res["message"]
    filho = estado.carregar(res["execucao"])
    assert filho.task_type is TaskType.MAESTRO_EXECUTAR and filho.payload["dono"] == A
    assert t.verificar(req, res, _ctx(estado, tmp_path, relogio, req.request_id)).verified


def test_nao_cabe_nao_pede_ok_e_oferece_opcoes(relogio, tmp_path):
    plano = {**PLANO_2, "versao_simples": [parte(0)]}
    gw, _ = gateway(relogio, Roteiro(plano), cota=100)  # por parte ≈ 70 (fórmula): 2 partes = 140 > 100; simples = 70 cabe
    equipe = Equipe(gw, EntregasMemoria(), tmp_path / "areas")
    estado = Estado(tmp_path / "estado")
    req = estado.criar(TaskType.MAESTRO_PLANEJAR, {"pedido": "dois textos"}, origem="cli", quando=relogio())
    t = TarefaPlanejarEquipe(equipe, gw, PARAM, dono_padrao=A)
    res = t.executar(req, _ctx(estado, tmp_path, relogio, req.request_id))
    assert res["execucao"] is None and res["cota"]["cabe"] is False
    assert any("versão mais simples" in o for o in res["cota"]["opcoes"]) and "/maestro simples" in res["message"]
    assert [r.task_type for r in estado.listar()] == [TaskType.MAESTRO_PLANEJAR]  # nenhum pedido de OK
    assert t.verificar(req, res, _ctx(estado, tmp_path, relogio, req.request_id)).verified


def test_executar_conclui_e_falha_aparece_como_falha(relogio, tmp_path):
    for reprovar, esperado in ((set(), True), ({1}, False)):
        gw, _ = gateway(relogio, Roteiro(PLANO_2, sempre_reprovar=reprovar))
        equipe = Equipe(gw, EntregasMemoria(), tmp_path / "areas")
        estado = Estado(tmp_path / f"estado{esperado}")
        req = estado.criar(TaskType.MAESTRO_EXECUTAR, {"pedido": "dois", "plano": PLANO_2, "dono": A, "espaco": E,
                                                       "custo_pct": 12}, origem="maestro", quando=relogio())
        registros = []

        class Reg:
            def operacao(self, *a):
                registros.append(a)
        t = TarefaExecutarEquipe(equipe, registros=Reg())
        ctx = _ctx(estado, tmp_path / f"c{esperado}", relogio, req.request_id)
        res = t.executar(req, ctx)
        assert t.verificar(req, res, ctx).verified is esperado
        op = registros[0]
        assert op[1] == A and op[4] == ("ok" if esperado else "falhou")
        assert "PARTE" not in json.dumps(op[6])  # o registro não leva conteúdo de arquivo


def test_modo_antigo_continua_igual(cfg, relogio):
    """Com maestro_equipe = false (o padrão), o /maestro monta exatamente as tarefas de antes."""
    from app.modulos.base import Servicos
    from app.modulos.maestro import ModuloMaestro
    from app.workers.tarefas_maestro import TarefaExecutarPlano, TarefaPlanejar
    assert cfg.dados["maestro_equipe"] is False
    mod = ModuloMaestro.montar(Servicos(cfg=cfg, relogio=relogio, cli=object()))
    assert isinstance(mod.planejar, TarefaPlanejar) and isinstance(mod.executar, TarefaExecutarPlano)


def test_comando_maestro_simples():
    from app.core.router import NovoPedido
    from app.modulos.maestro import comando_maestro
    d = comando_maestro("simples req-20261204-0007")
    assert isinstance(d, NovoPedido) and d.payload["simples_de"] == "REQ-20261204-0007"
    assert comando_maestro("organize minhas vendas").payload == {"pedido": "organize minhas vendas"}


def test_chave_maestro_equipe_liga_a_equipe(cfg, relogio, tmp_path, monkeypatch):
    from app.modulos.base import Servicos
    from app.modulos.maestro import ModuloMaestro
    (tmp_path / "precos.json").write_text(json.dumps({"fonte": "teste", "conferido_em": "2026-12-04", "modelos": {
        m: {"entrada_micro_usd_por_milhao": 1, "saida_micro_usd_por_milhao": 1} for m in ("haiku", "sonnet", "opus")}}),
        encoding="utf-8")
    (tmp_path / "gateway.toml").write_text(
        'precos = "precos.json"\napi_ligada = false\n[modelos_por_papel]\nsecretario = "haiku"\n'
        'maestro_planejador = "opus"\nmaestro_executor = "haiku"\nmaestro_revisor = "sonnet"\n'
        '[trava]\npor_minuto = 10\nteto_dia = 100\n[alerta]\nlimite_micro_usd = 1000\n'
        '[cota]\nmensal_micro_usd = 1000\n', encoding="utf-8")
    monkeypatch.setenv("ORQUESTRIA_ADMIN_ID", A)
    cfg.dados.update({"maestro_equipe": True, "gateway_arquivo": str(tmp_path / "gateway.toml")})
    mod = ModuloMaestro.montar(Servicos(cfg=cfg, relogio=relogio, cli=object()))
    assert isinstance(mod.planejar, TarefaPlanejarEquipe) and isinstance(mod.executar, TarefaExecutarEquipe)
    assert mod.planejar.dono_padrao == A
    cfg.dados["gateway_arquivo"] = ""
    with pytest.raises(ValueError, match="gateway_arquivo"):
        ModuloMaestro.montar(Servicos(cfg=cfg, relogio=relogio, cli=object()))
