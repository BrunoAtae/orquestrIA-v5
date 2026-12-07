"""Os prompts do produto atendem um usuário geral: não supõem profissão nem dizem que ele "não é programador"."""
import pytest

from app.agents.conversa import SISTEMA, SISTEMA_CODE
from app.agents.superior import SISTEMA_SUPERIOR
from app.workers.tarefas_jarvis import SISTEMA_PC


@pytest.mark.parametrize("texto", [SISTEMA, SISTEMA_CODE, SISTEMA_SUPERIOR, SISTEMA_PC],
                         ids=["conversa", "code", "superior", "pc"])
def test_prompt_nao_rotula_o_usuario(texto):
    baixo = texto.lower()
    for proibido in ("não é programador", "não é programadora", "não programador", "empresário"):
        assert proibido not in baixo, proibido
    assert "formação técnica" in baixo  # continua pedindo linguagem simples, sem supor quem é a pessoa
