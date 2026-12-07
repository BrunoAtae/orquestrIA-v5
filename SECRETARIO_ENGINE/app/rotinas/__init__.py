"""Framework de rotinas do secretário (copiado da v2 em 25/11/2026; lógica igual).

Na v3 quem chama é app/workers/tarefas_rotinas.py (pedido com permissão e prova) e o agendador.
Uso:
    from app.rotinas import executar_rotina, listar_rotinas
    resultado = executar_rotina("relatorio_rubem_kunio", ensaio=True)   # chamar de uma thread
"""
from .base import (  # noqa: F401
    Contexto,
    Resultado,
    RotinaDef,
    ConfigRotinasErro,
    carregar_rotinas,
    carregar_config,
    listar_rotinas,
    executar_rotina,
    criar_contexto,
    proxima_execucao,
    cron_bate,
    detectar_injecao,
)
