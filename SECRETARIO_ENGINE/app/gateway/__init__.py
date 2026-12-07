"""Gateway de IA (F2): a única porta para a IA. Plano: planning/frentes/F2_GATEWAY.md. Guia: LEIA-ME.md."""
from app.gateway.contrato import GatewayErro, Imagem, Papel, PedidoIA, RespostaIA
from app.gateway.cota import EstimativaCota, EstimativaMaestro, ItemEstimativa, SituacaoCota
from app.gateway.gateway import Gateway
from app.gateway.livro import LivroDeCusto, LivroMemoria, LivroSobreRegistros
from app.gateway.montar import montar_gateway
from app.gateway.tomadas import TomadaFalsa

__all__ = ["Gateway", "GatewayErro", "Imagem", "Papel", "PedidoIA", "RespostaIA", "EstimativaMaestro",
           "ItemEstimativa", "EstimativaCota", "SituacaoCota", "LivroDeCusto", "LivroMemoria", "LivroSobreRegistros",
           "montar_gateway", "TomadaFalsa"]
