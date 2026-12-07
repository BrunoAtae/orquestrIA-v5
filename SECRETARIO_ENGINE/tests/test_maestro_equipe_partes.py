"""F6, Tarefas 1, 3, 4, 6 e 7 (peças): plano, área isolada, estimativa, cálculos por receita, entregas e SQL."""
import json
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from app.maestro.area import AreaErro, AreaTrabalho
from app.maestro.calculos import CalculoErro, executar_receita, ler_csv, numeros_fora_da_tabela
from app.maestro.entregas import EntregaErro, EntregasMemoria, EntregasNaPasta, EntregasSupabase
from app.maestro.estimativa import ParametrosEstimativa, estimar
from app.maestro.plano import PlanoEquipe, hash_plano

A, B = "0b6f1a2e-3c4d-4e5f-8a9b-0c1d2e3f4a5b", "1c7a2b3f-4d5e-4f6a-9b0c-1d2e3f4a5b6c"
RAIZ = Path(__file__).resolve().parents[1]


def parte(i, tipo="texto", arquivos=None, depende=(), **kw):
    return {"indice": i, "tipo": tipo, "briefing": f"Faça a parte {i} com cuidado", "criterio": "tem título",
            "arquivos_esperados": arquivos or [f"parte{i}.md"], "depende_de": list(depende), **kw}


def plano(*partes, **kw):
    return {"resumo": "Relatório de vendas", "partes": list(partes), **kw}


# ---- Tarefa 1: plano ----------------------------------------------------------------------------------------------
def test_plano_valido():
    p = PlanoEquipe.model_validate(plano(parte(0), parte(1, depende=[0])))
    assert len(p.partes) == 2


def test_tipo_de_parte_fora_da_lista_recusado():
    with pytest.raises(ValidationError):
        PlanoEquipe.model_validate(plano(parte(0, tipo="publicar_site")))


def test_depende_de_parte_futura_recusado():
    with pytest.raises(ValidationError):
        PlanoEquipe.model_validate(plano(parte(0, depende=[1]), parte(1)))


@pytest.mark.parametrize("nome", ["../x.md", "C:\\x.md", "/etc/x", "CON.txt", ".env", "a/../../b.md", "x|y.md"])
def test_nome_de_arquivo_inseguro_recusado(nome):
    with pytest.raises(ValidationError):
        PlanoEquipe.model_validate(plano(parte(0, arquivos=[nome])))


def test_mais_partes_que_o_limite_recusado():
    with pytest.raises(ValidationError):
        PlanoEquipe.model_validate(plano(*[parte(i) for i in range(9)]))


def test_calculo_sem_arquivo_de_dados_recusado():
    with pytest.raises(ValidationError):
        PlanoEquipe.model_validate(plano(parte(0, tipo="calculo")))


def test_duas_partes_no_mesmo_arquivo_recusado():
    with pytest.raises(ValidationError):
        PlanoEquipe.model_validate(plano(parte(0, arquivos=["a.md"]), parte(1, arquivos=["a.md"])))


def test_hash_estavel_e_sem_padroes():
    a = PlanoEquipe.model_validate(plano(parte(0)))
    b = PlanoEquipe.model_validate(plano(parte(0), pendencias=[]))
    assert hash_plano(a) == hash_plano(b) and len(hash_plano(a)) == 64


# ---- Tarefa 4: área -------------------------------------------------------------------------------------------------
def test_area_isolada_e_apagada(tmp_path):
    area = AreaTrabalho.criar(tmp_path, "REQ-20261204-0001")
    area.gravar("sub/a.md", "oi")
    assert area.ler("sub/a.md") == "oi"
    for ruim in ("../fora.md", "/abs.md", "CON.txt"):
        with pytest.raises(AreaErro):
            area.gravar(ruim, "x")
    area.apagar()
    assert list(tmp_path.iterdir()) == []


def test_arquivo_grande_demais_recusado(tmp_path):
    with pytest.raises(AreaErro):
        AreaTrabalho.criar(tmp_path, "R").gravar("a.md", b"x" * (2 * 1024 * 1024 + 1))


# ---- Tarefa 3: estimativa -----------------------------------------------------------------------------------------
def test_estimativa_vem_da_formula_e_dos_parametros():
    p = ParametrosEstimativa(caracteres_por_token=4, tokens_sistema=100, tokens_saida_por_arquivo=1000,
                             tokens_saida_revisor=50, folga_devolucao_pct=100)
    pl = PlanoEquipe.model_validate(plano({**parte(0), "briefing": "x" * 400}))
    est = estimar(pl, p)
    executor, revisor = est.itens
    assert (executor.papel, executor.tokens_entrada, executor.tokens_saida) == ("maestro_executor", 400, 2000)
    assert (revisor.papel, revisor.tokens_entrada, revisor.tokens_saida) == ("maestro_revisor", 2600, 100)
    assert ParametrosEstimativa.de_arquivo().caracteres_por_token > 0  # o arquivo do repositório é válido


# ---- Tarefa 6: cálculos -------------------------------------------------------------------------------------------
CSV = b"regiao;valor\nSul;100\nSul;50\nNorte;30\nLeste;20\n"


def test_receita_soma_por_grupo_bate_com_pandas_direto():
    df = ler_csv(CSV)
    r = executar_receita(df, {"passos": [
        {"op": "agrupar", "colunas": ["regiao"], "agregacoes": [{"op": "soma", "coluna": "valor"}]},
        {"op": "ordenar", "coluna": "soma_valor", "desc": True}, {"op": "percentual", "coluna": "soma_valor"}]})
    direto = df.groupby("regiao")["valor"].sum().sort_values(ascending=False)
    assert list(r["regiao"]) == list(direto.index) and list(r["soma_valor"]) == list(direto.values)
    assert r["soma_valor_pct"].iloc[0] == 75.0


def test_operacao_fora_da_lista_recusada():
    with pytest.raises(CalculoErro, match="não sei"):
        executar_receita(ler_csv(CSV), {"passos": [{"op": "python", "codigo": "import os"}]})
    with pytest.raises(CalculoErro):
        executar_receita(ler_csv(CSV), {"passos": [{"op": "ordenar", "coluna": "inexistente"}]})


def test_nada_de_eval():
    fonte = (RAIZ / "app" / "maestro" / "calculos.py").read_text(encoding="utf-8")
    assert "eval(" not in fonte and "exec(" not in fonte and ".query(" not in fonte


def test_numero_no_texto_que_nao_esta_na_tabela():
    t = pd.DataFrame({"regiao": ["Sul", "Norte"], "total": [1234.5, 300.0]})
    assert numeros_fora_da_tabela("O Sul vendeu 1.234,50 e o Norte 300 em 2 meses.", t) == []
    assert numeros_fora_da_tabela("O Sul vendeu 9.999,00.", t) == ["9.999,00"]


# ---- Tarefa 7: entregas -------------------------------------------------------------------------------------------
def test_entrega_vai_para_a_pasta_do_dono(tmp_path):
    for armazem in (EntregasMemoria(), EntregasNaPasta(tmp_path)):
        caminho = armazem.guardar(A, "REQ-20261204-0001", "relatorio.md", b"oi", "text/plain")
        assert caminho == f"{A}/REQ-20261204-0001/relatorio.md"
        assert armazem.link_temporario(A, caminho)


def test_link_de_outro_dono_recusado(tmp_path):
    for armazem in (EntregasMemoria(), EntregasNaPasta(tmp_path)):
        caminho = armazem.guardar(A, "REQ-1", "r.md", b"oi", "text/plain")
        with pytest.raises(EntregaErro, match="não existe"):
            armazem.link_temporario(B, caminho)
        with pytest.raises(EntregaErro):
            armazem.link_temporario(B, f"{B}/../{caminho}")


def test_supabase_storage_monta_os_pedidos_sem_vazar_chave():
    pedidos = []

    def http(metodo, url, cab, corpo):
        pedidos.append((metodo, url, cab))
        if "/sign/" in url:
            return 200, json.dumps({"signedURL": "/object/sign/entregas/x?token=t"}).encode()
        return 200, b"{}"
    s = EntregasSupabase("https://exemplo.supabase.co", "CHAVE-SERVICO", transporte=http)
    caminho = s.guardar(A, "REQ-1", "r.md", b"oi", "text/plain")
    link = s.link_temporario(A, caminho)
    assert pedidos[0][1].endswith(f"/storage/v1/object/entregas/{A}/REQ-1/r.md")
    assert pedidos[0][2]["x-upsert"] == "true" and link.startswith("https://exemplo.supabase.co/storage/v1/object/sign/")

    def caido(*a):
        raise OSError("CHAVE-SERVICO")
    with pytest.raises(EntregaErro) as e:
        EntregasSupabase("https://x.supabase.co", "CHAVE-SERVICO", transporte=caido).guardar(A, "R", "a.md", b"", "t")
    assert "CHAVE" not in str(e.value)


def test_entrada_que_nao_existe_tem_frase(tmp_path):
    with pytest.raises(EntregaErro, match="Não achei"):
        EntregasNaPasta(tmp_path).ler_entrada(A, "vendas.csv")


def test_sql_bucket_privado_e_politica_por_dono():
    sql = (RAIZ / "nuvem" / "014_maestro_entregas.sql").read_text(encoding="utf-8").lower()
    assert "('entregas', 'entregas', false)" in sql and "('entradas', 'entradas', false)" in sql
    assert "on conflict (id) do update set public = false" in sql
    assert "(storage.foldername(name))[1] = auth.uid()::text" in sql
    assert "for select to authenticated" in sql and "for insert" not in sql and "for update" not in sql
    assert "drop policy if exists" in sql  # pode rodar de novo
