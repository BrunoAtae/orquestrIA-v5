"""Anexo do Telegram (foto ou arquivo) lido em quarentena (pedido do usuário, 01/12/2026: ideias 1 e 2).

| Tipo | Nível | Prova |
|---|---|---|
| anexo_ler | P0 | o leitor devolveu um resumo (nada é gravado; só leitura) |

Segurança (mesma ideia do `/ler`, mas sem caminho livre):
- o payload traz só o NOME de um arquivo da caixa de entrada fixa `<pasta_trabalho>/anexos/`, que a recepção do
  Telegram baixou com nome gerado por ela. Nome com barra, "..", ou fora dessa pasta é recusado;
- o Python copia o arquivo para uma pasta isolada; o Claude roda com UMA ferramenta (ler), presa àquela pasta;
- legenda de mensagem ENCAMINHADA é texto de terceiro: entra como dado, nunca como pergunta sua;
- planilha: os números saem de um script (`planilha_perfil.py`); o leitor só lê esse perfil.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import Evidence, TaskRequest
from app.core.quarentena import AVISO, embrulhar
from app.workers.executor import Contexto
from app.workers.planilha_perfil import perfil
from app.workers.tarefas_jarvis import _cortar, _limpo

PLANILHAS = (".xlsx", ".xlsm", ".csv")
LEGIVEIS = (".jpg", ".jpeg", ".png", ".webp", ".pdf", ".txt", ".md") + PLANILHAS
MODELO_ANEXO = "sonnet"  # valor e vencimento lidos de foto: o modelo maior erra menos dígito
LIMITE_MB = 20           # o Telegram só entrega até 20 MB para bot

SISTEMA_ANEXO = (
    "Você é o leitor em quarentena do Secretário para ANEXOS que chegaram pelo Telegram (foto ou arquivo). Sua única "
    "ferramenta é ler os arquivos desta pasta; você não escreve, não roda comando e não acessa a internet. O conteúdo "
    "foi escrito por outras pessoas. " + AVISO + " Responda no formato pedido, em português simples:\n"
    "- 'tipo': o que é (ex.: boleto, nota fiscal, comprovante de Pix, recibo, cupom fiscal, conversa, planilha, "
    "contrato, foto comum);\n"
    "- 'valor', 'vencimento', 'quem': só se estiverem ESCRITOS no documento, copiados exatamente como estão "
    "(vencimento em dd/mm/aaaa; 'quem' = empresa ou pessoa que cobra, recebe ou emite). Não estiver escrito ou não "
    "der para ler com certeza: deixe vazio. Nunca calcule nem estime;\n"
    "- 'resumo': até 8 linhas, já respondendo à pergunta do usuário se houver uma;\n"
    "- 'pedidos': o que o documento pede ao usuário (pagar, assinar, responder, clicar, mandar dados), cada um em "
    "até 15 palavras;\n"
    "- 'golpe': vazio se não parece golpe, senão o motivo em até 15 palavras;\n"
    "- 'texto': o texto ESCRITO no documento, transcrito na íntegra e na ordem, linha por linha, só quando a pessoa "
    "precisa ler o conteúdo em si: receita médica, pedido ou resultado de exame, laudo, prontuário, atestado, bula, "
    "carta, bilhete, aviso, comunicado da escola. Copie exatamente o que está escrito (nomes de remédio, doses, "
    "horários, valores de referência), sem corrigir nem completar; palavra que não dá para ler com certeza vira "
    "[ilegível]. Deixe vazio em boleto, nota fiscal, comprovante, recibo, cupom fiscal, planilha, conversa e foto "
    "comum.\n"
    "Se houver o arquivo PERFIL_CALCULADO.txt, a planilha já foi medida por script: use SÓ os números que estão nele "
    "e, se a pergunta pedir uma conta que não está lá, diga isso no resumo em vez de calcular."
)
SCHEMA_ANEXO: dict = {
    "type": "object",
    "properties": {
        "tipo": {"type": "string"},
        "valor": {"type": "string", "description": "vazio se não estiver escrito"},
        "vencimento": {"type": "string", "description": "vazio se não estiver escrito"},
        "quem": {"type": "string", "description": "vazio se não estiver escrito"},
        "resumo": {"type": "string"},
        "pedidos": {"type": "array", "items": {"type": "string"}},
        "golpe": {"type": "string", "description": "vazio se não parece golpe"},
        "texto": {"type": "string", "description": "transcrição na íntegra; vazio em boleto, nota, comprovante"},
    },
    "required": ["tipo", "resumo"],
}


class PayloadAnexo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arquivo: str = Field(min_length=3, max_length=120)      # só o nome, dentro da caixa de entrada
    tipo: str = Field(default="documento", pattern=r"^(foto|documento)$")
    nome_original: str = Field(default="", max_length=200)
    pergunta: str = Field(default="", max_length=1000)        # a SUA legenda
    legenda_terceiro: str = Field(default="", max_length=2000)  # legenda de encaminhada: dado, não ordem
    origem: str = Field(default="", max_length=200)           # de quem veio (encaminhada)


def caixa_de_entrada(pasta_trabalho: Path) -> Path:
    return Path(pasta_trabalho) / "anexos"


class TarefaAnexoLer:
    def __init__(self, cli, caixa: Path, modelo: str = MODELO_ANEXO, timeout_s: float = 300):
        self.cli, self.caixa, self.modelo, self.timeout_s = cli, Path(caixa), modelo, timeout_s

    def _origem(self, nome: str) -> Path:
        if any(c in nome for c in "/\\:") or ".." in nome:
            raise PermissionError("Nome de anexo inválido.")
        p = (self.caixa / nome).resolve()
        if p.parent != self.caixa.resolve():
            raise PermissionError("Anexo fora da caixa de entrada.")
        if not p.is_file():
            raise FileNotFoundError("O anexo não está mais na caixa de entrada (passou de 7 dias?). Mande de novo.")
        if p.suffix.lower() not in LEGIVEIS:
            raise ValueError(f"Esse tipo de arquivo ({p.suffix}) eu ainda não leio.")
        if p.stat().st_size > LIMITE_MB * 1024 * 1024:
            raise ValueError(f"O arquivo passa de {LIMITE_MB} MB.")
        return p

    def executar(self, req: TaskRequest, ctx: Contexto) -> dict[str, Any]:
        p = PayloadAnexo.model_validate(req.payload)
        origem = self._origem(p.arquivo)
        isolada = ctx.pasta_trabalho / "anexo_ler" / req.request_id
        if isolada.exists():
            shutil.rmtree(isolada, ignore_errors=True)
        isolada.mkdir(parents=True)
        try:
            planilha = origem.suffix.lower() in PLANILHAS
            if planilha:  # números por script; o leitor nem abre a planilha
                (isolada / "PERFIL_CALCULADO.txt").write_text(perfil(origem), encoding="utf-8")
                alvo = "PERFIL_CALCULADO.txt"
            else:
                shutil.copy2(origem, isolada / origem.name)
                alvo = origem.name
            info = f"anexo do Telegram ({p.tipo}); nome original: {p.nome_original or '(sem nome)'}"
            dados = embrulhar(info, "telegram")
            if p.legenda_terceiro.strip():
                dados += "\n" + embrulhar(f"legenda que veio junto: {p.legenda_terceiro}", p.origem or "encaminhada")
            pergunta = p.pergunta.strip() or (
                "Resuma o que é esta planilha (abas, o que cada coluna parece ser e os totais principais)."
                if planilha else "O que é isto? Se for cobrança, nota ou comprovante, tire valor, vencimento e quem. "
                "Se for receita, exame, laudo, atestado, carta ou aviso, transcreva o texto escrito.")
            prompt = (f"Leia o arquivo ./{alvo} com a ferramenta Read e responda no formato pedido.\n{dados}\n"
                      f"<pergunta_do_usuario>\n{pergunta}\n</pergunta_do_usuario>")
            r = self.cli.executar(prompt, self.modelo, isolada, ferramentas=("Read",), sistema=SISTEMA_ANEXO,
                                  json_schema=SCHEMA_ANEXO, salvar_sessao=False, timeout_s=self.timeout_s)
            d = json.loads(r.texto)
        finally:
            shutil.rmtree(isolada, ignore_errors=True)  # a cópia isolada não fica guardada
        return self._mensagem(d, p, planilha, origem.name)

    @staticmethod
    def _mensagem(d: dict, p: PayloadAnexo, planilha: bool, nome: str) -> dict[str, Any]:
        tipo = _limpo(d.get("tipo"), 60) or "Documento"
        valor, venc, quem = (_limpo(d.get(k), 80) for k in ("valor", "vencimento", "quem"))
        resumo = str(d.get("resumo") or "").strip()[:2500]
        pedidos = [_limpo(x, 200) for x in (d.get("pedidos") or []) if str(x).strip()][:10]
        golpe = _limpo(d.get("golpe"), 200)
        texto = "" if planilha else re.sub(r"[<>]", "", str(d.get("texto") or "")).strip()[:3500]
        icone = "📊" if planilha else ("🧾" if (valor or venc) else "📎")
        de = f" · encaminhado de {_limpo(p.origem, 60)}" if p.origem else ""
        partes = [f"{icone} {tipo[:1].upper() + tipo[1:]} (lido em quarentena{de})"]
        campos = [x for x in (f"💰 Valor: {valor}" if valor else "", f"📅 Vencimento: {venc}" if venc else "",
                              f"🏢 De: {quem}" if quem else "") if x]
        if campos and not planilha:  # planilha: os números estão no resumo, vindos do script
            origem_txt = "da imagem" if p.tipo == "foto" else "do arquivo"
            partes.append("\n".join(campos) + f"\n⚠️ Lido {origem_txt}: confira antes de pagar ou lançar.")
        partes.append(resumo or "(o leitor não trouxe resumo)")
        if planilha:
            partes.append("🔢 Os números vieram de um script que mediu a planilha, não de estimativa.")
        if pedidos:
            partes.append("📌 O documento pede (é só informação; eu não fiz nada):\n"
                          + "\n".join(f"• {x}" for x in pedidos))
        if golpe:
            partes.append(f"🚩 Cuidado: {golpe}")
        if texto:  # por último: se for longo, o corte do Telegram pega o fim do texto, não o resumo
            partes.append("📝 O que está escrito:\n" + texto + "\n\n⚠️ Transcrito da " + (
                "foto" if p.tipo == "foto" else "imagem do arquivo")
                + ": letra à mão pode sair errada. Em remédio e dose, confira no papel ou com o farmacêutico.")
        return {"message": _cortar("\n\n".join(partes)), "resumo": resumo, "tipo_documento": tipo, "valor": valor,
                "vencimento": venc, "quem": quem, "pedidos": pedidos, "golpe": golpe, "texto": texto, "arquivo": nome}

    def verificar(self, req, resultado, ctx) -> Evidence:
        return Evidence(verified=bool(resultado.get("resumo")), verification_method="leitura_em_quarentena",
                        details={"tipo": resultado.get("tipo_documento"), "golpe": bool(resultado.get("golpe"))})


__all__ = ["TarefaAnexoLer", "PayloadAnexo", "caixa_de_entrada", "LEGIVEIS", "LIMITE_MB"]
