"""Textos que o usuário vê no Telegram (português simples, datas dd/mm/aaaa)."""
from __future__ import annotations

import functools
from typing import Optional

from app.core.contracts import Status, TaskRequest

NOME_STATUS = {
    Status.RECEIVED: "recebido",
    Status.CLASSIFIED: "classificado",
    Status.PLANNED: "planejado",
    Status.AWAITING_APPROVAL: "aguardando a sua aprovação",
    Status.QUEUED: "na fila",
    Status.RUNNING: "executando",
    Status.VERIFYING: "conferindo o resultado",
    Status.COMPLETED: "concluído ✅",
    Status.FAILED: "falhou ❌",
    Status.INTERRUPTED: "interrompido (o programa parou no meio)",
}

NOME_TIPO = {
    "test_read": "teste de leitura",
    "test_echo": "teste",
    "test_approval": "teste com aprovação",
    "autonomia_subir": "subir autonomia",
    "autonomia_baixar": "baixar autonomia",
}  # os tipos dos módulos (app/modulos/) trazem o nome deles: veja nomes_dos_tipos()


def texto_plano(plano: dict, limite: int = 3000) -> str:
    linhas = [f"Plano: {plano.get('resumo', '')}"]
    for i, t in enumerate(plano.get("tarefas") or [], 1):
        linhas.append(f"{i}. {t.get('instrucao', '')[:400]}\n   Entrega: {t.get('arquivo_esperado', '')} — "
                      f"aceite: {t.get('criterio', '')[:200]}")
    if plano.get("pendencias"):
        linhas.append("Pendências: " + "; ".join(plano["pendencias"])[:600])
    t = "\n".join(linhas)
    return t if len(t) <= limite else t[:limite - 1] + "…"


def nome_tipo(req: TaskRequest) -> str:
    return nomes_dos_tipos().get(req.task_type.value, req.task_type.value)


def resumo_payload(req: TaskRequest, limite: int = 200) -> str:
    p = req.payload or {}
    if isinstance(p.get("plano"), dict):
        return texto_plano(p["plano"], limite)
    if p.get("para") and p.get("assunto"):  # e-mail: mostra o conteúdo EXATO que vai sair
        t = f"Para: {p['para']}\nAssunto: {p['assunto']}\n\n{p.get('corpo', '')}"
        return t if len(t) <= limite else t[:limite - 1] + "…"
    if isinstance(p.get("itens"), list) and p["itens"]:  # apagar com o seu ✅: mostra a lista EXATA
        t = "Vou mandar para a Lixeira:\n" + "\n".join(
            f"• {i.get('tipo', '')} {i.get('alvo', '')}" for i in p["itens"] if isinstance(i, dict))
        if p.get("pedido"):
            t += f"\n\nSeu pedido: {p['pedido']}"
        return t if len(t) <= limite else t[:limite - 1] + "…"
    if p.get("branch") and p.get("commit"):  # aplicar mudança: mostra o que vai entrar no motor
        t = f"{p.get('resumo', '')}\n\nArquivos: {p.get('arquivos', '')}\nRamo: {p['branch']} ({str(p['commit'])[:10]})"
        return t if len(t) <= limite else t[:limite - 1] + "…"
    if p.get("description") and p.get("date"):
        return f"{p['description']} — {p['date']} {p.get('time', '')}".strip()
    for chave in ("texto", "instrucao", "description", "content", "descricao", "titulo", "pedido"):
        if p.get(chave):
            t = str(p[chave])
            return t if len(t) <= limite else t[:limite - 1] + "…"
    return ""


def linha_estado(req: TaskRequest) -> str:
    resumo = resumo_payload(req, 80)
    extra = f" — {resumo}" if resumo else ""
    return f"{req.request_id} ({nome_tipo(req)}{extra}): {NOME_STATUS[req.status]}"


def texto_recebido(req: TaskRequest) -> str:
    etiqueta = " (sugerido pela IA)" if req.from_.endswith("_ia") else ""
    return f"Recebido{etiqueta}. {linha_estado(req)}"


def texto_aprovacao(req: TaskRequest, motivo: str) -> str:
    resumo = resumo_payload(req, 1500)
    corpo = f"\n\nConteúdo exato:\n{resumo}" if resumo else ""
    return (f"🔐 Preciso do seu OK — {req.request_id} ({nome_tipo(req)})\n{motivo}{corpo}\n\n"
            "Vale só para este pedido e este conteúdo.")


# Pedidos rápidos e só locais: resposta curta, sem número de pedido nem "Conferido por".
SIMPLES: set[str] = set()  # o núcleo não tem resposta curta; a dos módulos vem da ficha (Tipo(..., simples=True))


@functools.cache
def nomes_dos_tipos() -> dict[str, str]:
    """NOME_TIPO + o nome declarado na ficha de cada módulo. Lido na hora do uso (não na carga deste arquivo),
    para um módulo poder importar daqui sem dar volta na importação."""
    from app.modulos import CATALOGO
    return {**NOME_TIPO, **{t.tipo.value: t.nome for m in CATALOGO for t in m.tipos}}


@functools.cache
def tipos_simples() -> frozenset[str]:
    from app.modulos import CATALOGO
    return frozenset(SIMPLES | {t.tipo.value for m in CATALOGO for t in m.tipos if t.simples})


def simples(req: TaskRequest) -> bool:
    return getattr(req.task_type, "value", req.task_type) in tipos_simples()


def texto_final(req: TaskRequest) -> str:
    if simples(req):
        if req.status is Status.COMPLETED:
            return f"✅ {(req.result or {}).get('message') or 'feito'}"
        if req.status is Status.FAILED:
            return f"❌ {req.error.message if req.error else 'não deu certo'}"
    if req.status is Status.COMPLETED:
        msg = (req.result or {}).get("message") or "pronto"
        prova = req.evidence.verification_method if req.evidence else "?"
        entregue = (req.result or {}).get("texto")
        extra = f"\n\n{entregue}" if isinstance(entregue, str) and entregue.strip() else ""
        return f"✅ {req.request_id} concluído: {msg}.\nConferido por: {prova}.{extra}"
    if req.status is Status.FAILED:
        erro = req.error.message if req.error else "sem detalhe"
        return f"❌ {req.request_id} não foi feito.\nMotivo: {erro}"
    return linha_estado(req)


def texto_decisao(aprovado: bool, quando_txt: str, ja_existia: bool) -> str:
    if ja_existia:
        return f"Já estava decidido ({'aprovado' if aprovado else 'negado'} em {quando_txt}). Nada mudou."
    return f"{'✅ Aprovado' if aprovado else '❌ Negado'} por você em {quando_txt}."


def texto_contagem(cont: dict[str, int]) -> str:
    if not cont:
        return "Nenhum pedido ativo."
    linhas = [f"• {NOME_STATUS.get(Status(k), k)}: {v}" for k, v in sorted(cont.items())]
    return "Pedidos ativos:\n" + "\n".join(linhas)


def texto_pedido(req: Optional[TaskRequest]) -> str:
    if req is None:
        return "Não achei esse pedido."
    partes = [linha_estado(req), f"Criado em {req.created_at:%d/%m/%Y %H:%M}; tentativas: {req.attempts}."]
    if req.status in (Status.COMPLETED, Status.FAILED):
        partes.append(texto_final(req))
    if req.next_action:
        partes.append(f"Próximo passo: {req.next_action}")
    return "\n".join(partes)
