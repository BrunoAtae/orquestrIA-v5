"""F3 Tarefa 1: contrato da API v1 (documento e modelos)."""
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.api.modelos_nuvem import (ConfigAdmin, Decisao, Dispositivo, NovaMensagem, NovoPC, PermissaoPC,
                                   ResultadoPC, exemplo)

CONTRATO = Path(__file__).resolve().parents[2] / "docs" / "api" / "CONTRATO.md"
ROTAS_V1 = ["GET /vivo", "GET /v1/eu", "POST /v1/mensagens", "GET /v1/pedidos", "GET /v1/pedidos/{request_id}",
            "POST /v1/pedidos/{request_id}/aprovar", "POST /v1/pedidos/{request_id}/recusar", "GET /v1/atividades",
            "GET /v1/atividades/{id}/detalhes", "PUT /v1/dispositivos", "DELETE /v1/dispositivos", "POST /v1/pcs",
            "PUT /v1/pcs/{pc_id}/permissao", "GET /v1/pcs/{pc_id}/trabalho",
            "POST /v1/pcs/{pc_id}/trabalho/{id}/resultado", "GET /v1/admin/config", "PUT /v1/admin/config"]
ENTRADAS = (NovaMensagem, Decisao, Dispositivo, NovoPC, ResultadoPC, ConfigAdmin, PermissaoPC)


@pytest.mark.parametrize("M", ENTRADAS)
def test_todos_os_modelos_de_entrada_recusam_campo_extra(M):
    M.model_validate(exemplo(M))  # o exemplo do contrato é válido
    with pytest.raises(ValidationError):
        M.model_validate({**exemplo(M), "dono": "x"})


def test_limites():
    with pytest.raises(ValidationError):
        NovaMensagem(texto="")
    with pytest.raises(ValidationError):
        NovaMensagem(texto="a" * 4001)
    with pytest.raises(ValidationError):
        Dispositivo(token="curto")
    with pytest.raises(ValidationError):
        Decisao(motivo="x" * 301)
    with pytest.raises(ValidationError):
        NovoPC(nome="x" * 61)


def test_contrato_md_cita_todas_as_rotas():
    md = CONTRATO.read_text(encoding="utf-8")
    for rota in ROTAS_V1:
        assert f"`{rota}`" in md, rota
    for codigo in ("entrada_invalida", "sem_login", "login_vencido", "sem_permissao", "nao_existe", "ja_decidido",
                   "devagar", "ainda_nao", "login_indisponivel", "banco_indisponivel"):
        assert codigo in md
