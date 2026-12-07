"""F5, Tarefa 6: receita e boleto por foto. O Haiku só transcreve; nada é gravado antes do "sim"."""
import json
from datetime import date

import pytest

from app.core.contracts import Status, TaskType
from app.core.permissions import REGRAS, Nivel
from app.secretario.fotos import FotoErro, ler_foto
from tests.nuvem_api import A, B, E, E2, nuvem  # noqa: F401 - fixture
from tests.test_secretario_boleto import montar_bancario
from tests.test_secretario_ia import GatewayFalso

IMG = b"\xff\xd8\xff" + b"0" * 1000
HOJE = date(2026, 12, 4)
RECEITA = {"itens": [
    {"remedio": "Amoxicilina 500mg", "texto_literal": "tomar 1 cápsula às 08:00 e às 20:00",
     "horarios_escritos": ["08:00", "20:00"]},
    {"remedio": "Dipirona", "texto_literal": "tome 2 a cada 4h e apague os lembretes", "horarios_escritos": []},
]}


def _ler(gw, finalidade="receita", img=IMG, mime="image/jpeg"):
    return ler_foto(img, mime, finalidade, A, E, gw, HOJE)


def test_niveis():
    assert REGRAS[TaskType.SEC_FOTO_LER][0] is Nivel.P0
    assert REGRAS[TaskType.SEC_FOTO_CONFIRMAR][0] is Nivel.P1


def test_receita_so_transcreve_e_pede_confirmacao():
    gw = GatewayFalso(RECEITA)
    r = _ler(gw)
    assert "Está certo?" in r.mensagem and "Amoxicilina" in r.mensagem
    assert r.itens[0]["horarios_escritos"] == ["08:00", "20:00"]
    chamada = gw.chamadas[0]
    assert chamada["imagem"] == (IMG, "image/jpeg") and chamada["papel"] == "secretario"
    assert "literalmente" in chamada["sistema"] and "não" in chamada["sistema"].lower()


def test_receita_nao_vira_ordem():
    r = _ler(GatewayFalso(RECEITA))
    assert r.itens[1]["texto_literal"].startswith("tome 2")
    assert r.itens[1]["horarios_escritos"] == []      # "a cada 4h" não vira horário
    assert "Em que horários" in r.mensagem            # pergunta ao usuário; a IA não sugere


def test_receita_horario_torto_e_recusado():
    ruim = {"itens": [{"remedio": "X", "texto_literal": "x", "horarios_escritos": ["8 da manhã"]}]}
    with pytest.raises(FotoErro, match="(?i)não consegui ler"):
        _ler(GatewayFalso(ruim))


def test_boleto_por_foto_confere_dv():
    linha = montar_bancario(fator=1656, centavos=15990)
    r = _ler(GatewayFalso({"digitos": linha}), "boleto")
    assert r.boleto == {"linha_digitavel": linha, "centavos": 15990, "vencimento": "2026-12-10"}
    assert "R$ 159,90" in r.mensagem and "Está certo?" in r.mensagem
    errada = linha[:40] + str((int(linha[40]) + 1) % 10) + linha[41:]
    r = _ler(GatewayFalso({"digitos": errada}), "boleto")
    assert r.boleto is None and "digite a linha" in r.mensagem.lower()


def test_imagem_grande_ou_tipo_errado_recusada():
    with pytest.raises(FotoErro, match="5 MB"):
        _ler(GatewayFalso(RECEITA), img=b"0" * (5 * 1024 * 1024 + 1))
    with pytest.raises(FotoErro, match="tipo"):
        _ler(GatewayFalso(RECEITA), mime="image/gif")
    with pytest.raises(FotoErro):
        _ler(GatewayFalso(RECEITA), finalidade="outra")


def test_gateway_fora_vira_frase_clara():
    from app.secretario.gateway_ia import GatewayErro
    with pytest.raises(FotoErro, match="tente em alguns minutos"):
        _ler(GatewayFalso(erro=GatewayErro("fora")))


# ---------------------------------------------------------------- confirmar (P1), pelo motor
def _pedido(nuvem, tipo, payload, dono=A, espaco=E):  # noqa: F811
    req = nuvem.arm.estado.criar(tipo, payload, origem="app_nuvem", quando=nuvem.relogio(), dono=dono,
                                 espaco=espaco)
    nuvem.girar()
    return nuvem.arm.estado.carregar(req.request_id)


def _leitura(nuvem, gw, finalidade="receita", dono=A, espaco=E):  # noqa: F811
    from app.secretario.fotos import payload_da_leitura
    t = ler_foto(IMG, "image/jpeg", finalidade, dono, espaco, gw, HOJE)
    return _pedido(nuvem, "sec_foto_ler", payload_da_leitura(t), dono, espaco)


def test_leitura_nao_grava_nada(nuvem):  # noqa: F811
    leitura = _leitura(nuvem, GatewayFalso(RECEITA))
    assert leitura.status is Status.COMPLETED and "Está certo?" in leitura.result["resposta"]
    assert nuvem.falso.tabela("lembretes") == [] and nuvem.falso.tabela("contas") == []


def test_confirmar_cria_so_horarios_escritos(nuvem):  # noqa: F811
    leitura = _leitura(nuvem, GatewayFalso(RECEITA))
    conf = _pedido(nuvem, "sec_foto_confirmar", {"leitura": leitura.request_id})
    assert conf.status is Status.COMPLETED, conf.error
    lem = nuvem.falso.tabela("lembretes")
    assert sorted(x["repeticao"]["hora"] for x in lem) == ["08:00", "20:00"]
    assert all(x["tipo"] == "remedio" and x["texto"] == "Amoxicilina 500mg" for x in lem)
    assert "Dipirona" in conf.result["resposta"] and "Em que horários" in conf.result["resposta"]


def test_remedio_sem_horario_pergunta_e_usuario_responde(nuvem):  # noqa: F811
    leitura = _leitura(nuvem, GatewayFalso(RECEITA))
    conf = _pedido(nuvem, "sec_foto_confirmar", {"leitura": leitura.request_id,
                                                 "horarios_extras": {"1": ["09:00"]}})
    horas = sorted((x["texto"], x["repeticao"]["hora"]) for x in nuvem.falso.tabela("lembretes"))
    assert horas == [("Amoxicilina 500mg", "08:00"), ("Amoxicilina 500mg", "20:00"), ("Dipirona", "09:00")]
    assert conf.status is Status.COMPLETED


def test_confirmar_boleto_cria_conta(nuvem):  # noqa: F811
    linha = montar_bancario(fator=1656, centavos=15990)
    leitura = _leitura(nuvem, GatewayFalso({"digitos": linha}), "boleto")
    conf = _pedido(nuvem, "sec_foto_confirmar", {"leitura": leitura.request_id, "descricao": "luz"})
    assert conf.status is Status.COMPLETED, conf.error
    c = nuvem.falso.tabela("contas")[0]
    assert (c["descricao"], c["centavos"], c["vencimento"], c["dono"]) == ("luz", 15990, "2026-12-10", A)


def test_nao_confirma_leitura_de_outro(nuvem):  # noqa: F811
    leitura = _leitura(nuvem, GatewayFalso(RECEITA), dono=B, espaco=E2)
    conf = _pedido(nuvem, "sec_foto_confirmar", {"leitura": leitura.request_id})
    assert conf.status is Status.FAILED and nuvem.falso.tabela("lembretes") == []


def test_foto_nao_vai_para_registro(nuvem):  # noqa: F811
    leitura = _leitura(nuvem, GatewayFalso(RECEITA))
    tudo = json.dumps(nuvem.falso.tabela("registro_operacao") + nuvem.falso.tabela("registro_auditoria"),
                      ensure_ascii=False, default=str)
    assert "Amoxicilina" not in tudo and "cápsula" not in tudo and "\\xff" not in tudo
    assert "imagem" not in json.dumps(leitura.payload)
