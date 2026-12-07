"""F5: as tarefas do Secretário no motor da nuvem (executar + verificar, no padrão dos módulos).

Cada tarefa valida o payload (`payloads.validar`), grava com o `dono` e o `espaco` DO PEDIDO (nunca do payload) e a
verificação lê de volta do banco. Item de outra pessoa = "não achei" (igual a não existir).
"""
from __future__ import annotations

import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.contracts import Evidence, TaskRequest, TaskType
from app.lista.compras import secao
from app.modulos.secretario_nuvem import SO_NA_NUVEM, SoNaNuvem, cliente_da_nuvem
from app.secretario.payloads import validar
from app.secretario.repositorio import Repositorio

FUSO_PADRAO = "America/Sao_Paulo"


class SecretarioErro(Exception):
    codigo = "secretario"


def _chave(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c)).strip()


def reais(centavos: int) -> str:
    inteiro, cent = divmod(int(centavos), 100)
    return f"R$ {inteiro:,}".replace(",", ".") + f",{cent:02d}"


def fuso_do(cliente, dono: str) -> ZoneInfo:
    try:
        linhas = cliente.selecionar("preferencias_avisos", {"dono": dono}, limite=1)
        return ZoneInfo(linhas[0]["fuso"]) if linhas else ZoneInfo(FUSO_PADRAO)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        return ZoneInfo(FUSO_PADRAO)


def _quando_txt(iso: str, fuso: ZoneInfo) -> str:
    return datetime.fromisoformat(iso).astimezone(fuso).strftime("%d/%m às %H:%M")


DIAS_NOME = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def _rep_txt(rep: Optional[dict]) -> str:
    if not rep:
        return ""
    dias = rep["dias"]
    quais = "todo dia" if len(dias) == 7 else ", ".join(DIAS_NOME[d] for d in dias)
    return f" ({quais}, {rep['hora']})"


class TarefaSecretario:
    def __init__(self, servicos, tipo: TaskType):
        self.servicos = servicos
        self.tipo = TaskType(tipo)

    # ------------------------------------------------------------ apoio
    def _base(self, req: TaskRequest) -> tuple[Repositorio, str, str, dict]:
        cliente = cliente_da_nuvem(self.servicos)
        if cliente is None or not req.context.dono or not req.context.espaco:
            raise SoNaNuvem(SO_NA_NUVEM)
        try:
            dados = validar(self.tipo, req.payload)
        except ValueError as e:
            raise SecretarioErro(str(e)) from None
        return Repositorio(cliente), req.context.dono, req.context.espaco, dados

    def _hoje(self, fuso: ZoneInfo) -> date:
        agora = self.servicos.relogio()
        return agora.astimezone(fuso).date() if isinstance(agora, datetime) and agora.tzinfo else date.today()

    # ------------------------------------------------------------ executar
    def executar(self, req: TaskRequest, ctx) -> dict[str, Any]:
        repo, dono, espaco, d = self._base(req)
        rid = req.request_id
        t = self.tipo
        if t is TaskType.SEC_LEMBRETE_CRIAR:
            linhas = repo.gravar("lembretes", dono, espaco, rid, [{
                "texto": d["texto"], "tipo": d["tipo"], "quando": d["quando"], "repeticao": d["repeticao"],
                "ativo": True}])
            fuso = fuso_do(repo.cliente, dono)
            icone = "💊" if d["tipo"] == "remedio" else "⏰"
            return {"resposta": f"{icone} Combinado: vou te lembrar de {d['texto']} em "
                                f"{_quando_txt(d['quando'], fuso)}{_rep_txt(d['repeticao'])}.",
                    "tabela": "lembretes", "ids": [x["id"] for x in linhas]}
        if t is TaskType.SEC_ANIVERSARIO_CRIAR:
            linhas = repo.gravar("aniversarios", dono, espaco, rid, [dict(d)])
            return {"resposta": f"🎂 Anotei o aniversário de {d['nome']}: {d['dia']:02d}/{d['mes']:02d}.",
                    "tabela": "aniversarios", "ids": [x["id"] for x in linhas]}
        if t is TaskType.SEC_CONTA_CRIAR:
            linhas = repo.gravar("contas", dono, espaco, rid, [{**d, "paga": False}])
            venc = date.fromisoformat(d["vencimento"]).strftime("%d/%m/%Y")
            return {"resposta": f"💡 Anotei a conta {d['descricao']}: {reais(d['centavos'])}, vence {venc}.",
                    "tabela": "contas", "ids": [x["id"] for x in linhas]}
        if t is TaskType.SEC_COMPRAS_ADICIONAR:
            linhas = repo.gravar("compras", dono, espaco, rid, [
                {"texto": item[:120], "secao": secao(item)[1][:40], "situacao": "lista"} for item in d["itens"]])
            return {"resposta": "🛒 Na lista: " + ", ".join(d["itens"]) + ".", "tabela": "compras",
                    "ids": [x["id"] for x in linhas]}
        if t is TaskType.SEC_NOTA_ANOTAR:
            linhas = repo.gravar("notas", dono, espaco, rid, [dict(d)])
            return {"resposta": f"📝 Anotado: {d['assunto']}.", "tabela": "notas", "ids": [x["id"] for x in linhas]}
        if t is TaskType.SEC_CONTA_PAGA:
            alvo = self._achar(repo, "contas", dono, {"paga": False}, d.get("id"), d.get("descricao"), "descricao",
                               "conta")
            repo.mudar("contas", dono, {"id": alvo["id"]}, {"paga": True})
            return {"resposta": f"✅ Conta {alvo['descricao']} marcada como paga.", "tabela": "contas",
                    "ids": [alvo["id"]], "esperado": {"paga": True}}
        if t is TaskType.SEC_COMPRAS_COMPREI:
            ids = []
            if d.get("id"):
                ids.append(self._achar(repo, "compras", dono, {"situacao": "lista"}, d["id"], None, "texto", "item")["id"])
            for item in d.get("itens") or []:
                ids.append(self._achar(repo, "compras", dono, {"situacao": "lista"}, None, item, "texto", "item")["id"])
            for id_ in ids:
                repo.mudar("compras", dono, {"id": id_}, {"situacao": "tirado"})
            return {"resposta": "✅ Tirei da lista.", "tabela": "compras", "ids": ids,
                    "esperado": {"situacao": "tirado"}}
        if t is TaskType.SEC_LEMBRETE_PARAR:
            alvo = self._achar(repo, "lembretes", dono, {"ativo": True}, d.get("id"), d.get("texto"), "texto",
                               "lembrete")
            repo.mudar("lembretes", dono, {"id": alvo["id"]}, {"ativo": False})
            return {"resposta": f"🔕 Parei de lembrar: {alvo['texto']}.", "tabela": "lembretes", "ids": [alvo["id"]],
                    "esperado": {"ativo": False}}
        if t is TaskType.SEC_VER:
            return {"resposta": ver(repo, dono, d["o_que"], fuso_do(repo.cliente, dono), self.servicos.relogio())}
        if t is TaskType.SEC_FOTO_LER:   # a leitura já foi feita na chegada da foto; aqui só fica registrada
            return {"resposta": d["mensagem"], "finalidade": d["finalidade"]}
        if t is TaskType.SEC_FOTO_CONFIRMAR:
            return self._confirmar_foto(repo, dono, espaco, rid, d)
        raise SecretarioErro(f"tipo sem tarefa: {t.value}")

    def _confirmar_foto(self, repo: Repositorio, dono: str, espaco: str, rid: str, d: dict) -> dict[str, Any]:
        from app.core.contracts import Status
        from app.core.state_manager import EstadoErro
        from app.secretario.regras import proxima_vez
        try:
            leitura = self.servicos.armazem.estado.carregar(d["leitura"], dono=dono)
        except EstadoErro:
            raise SecretarioErro("Não achei essa leitura de foto.") from None
        if leitura.task_type is not TaskType.SEC_FOTO_LER or leitura.status is not Status.COMPLETED:
            raise SecretarioErro("Não achei essa leitura de foto.")
        lp = leitura.payload
        if lp["finalidade"] == "receita":
            fuso, agora = fuso_do(repo.cliente, dono), self.servicos.relogio()
            linhas, sem_hora = [], []
            for i, item in enumerate(lp.get("itens") or []):
                horas = sorted(set(item.get("horarios_escritos") or []) | set(d["horarios_extras"].get(str(i), [])))
                if not horas:
                    sem_hora.append(item["remedio"])
                    continue
                for h in horas:
                    regra = {"hora": h, "dias": list(range(7))}
                    linhas.append({"texto": item["remedio"][:300], "tipo": "remedio", "ativo": True,
                                   "quando": proxima_vez(regra, agora, fuso).isoformat(), "repeticao": regra})
            gravadas = repo.gravar("lembretes", dono, espaco, rid, linhas)
            partes = [f"💊 Combinado: {len(gravadas)} lembrete(s) de remédio, todo dia."] if gravadas else []
            if sem_hora:
                from app.secretario.fotos import PERGUNTA_HORARIOS
                partes.append(f"Sem horário: {', '.join(sem_hora)}. {PERGUNTA_HORARIOS}")
            return {"resposta": " ".join(partes) or "Nada para lembrar.", "tabela": "lembretes",
                    "ids": [x["id"] for x in gravadas], "vazio_ok": not linhas}
        b = lp.get("boleto")
        if not b:
            raise SecretarioErro("Essa leitura não tem um boleto conferido. Digite a linha digitável.")
        venc = b.get("vencimento") or d.get("vencimento")
        if not venc:
            raise SecretarioErro("Falta o vencimento do boleto: me diga a data.")
        conta = validar(TaskType.SEC_CONTA_CRIAR, {"descricao": d.get("descricao") or "boleto",
                                                   "centavos": b["centavos"], "vencimento": venc,
                                                   "linha_digitavel": b["linha_digitavel"]})
        gravadas = repo.gravar("contas", dono, espaco, rid, [{**conta, "paga": False}])
        return {"resposta": f"💡 Anotei a conta {conta['descricao']}: {reais(conta['centavos'])}, vence "
                            f"{date.fromisoformat(conta['vencimento']).strftime('%d/%m/%Y')}.",
                "tabela": "contas", "ids": [x["id"] for x in gravadas]}

    @staticmethod
    def _achar(repo: Repositorio, tabela: str, dono: str, filtros: dict, id_: Optional[int], texto: Optional[str],
               campo: str, nome: str) -> dict:
        if id_ is not None:
            achados = repo.listar(tabela, dono, {**filtros, "id": id_}, limite=1)
        else:
            chave = _chave(texto or "")
            todos = repo.listar(tabela, dono, filtros, ordem="id.desc")
            achados = [x for x in todos if _chave(str(x[campo])) == chave] or \
                      [x for x in todos if chave and chave in _chave(str(x[campo]))]
        if not achados:
            raise SecretarioErro(f"Não achei {nome} com \"{texto or id_}\".")
        return achados[0]

    # ------------------------------------------------------------ verificar
    def verificar(self, req: TaskRequest, resultado: dict[str, Any], ctx) -> Evidence:
        if self.tipo in (TaskType.SEC_VER, TaskType.SEC_FOTO_LER):
            return Evidence(verified=bool(str(resultado.get("resposta", "")).strip()),
                            verification_method="resposta_ao_usuario")
        repo = Repositorio(cliente_da_nuvem(self.servicos))
        dono, tabela, ids = req.context.dono, resultado.get("tabela", ""), resultado.get("ids") or []
        if "esperado" in resultado:
            linhas = repo.listar(tabela, dono, {"id": ("in", ids)}) if ids else []
            ok = bool(ids) and len(linhas) == len(set(ids)) and all(
                all(x.get(k) == v for k, v in resultado["esperado"].items()) for x in linhas)
        else:
            linhas = repo.do_pedido(tabela, dono, req.request_id)
            ok = (bool(linhas) or bool(resultado.get("vazio_ok"))) and sorted(x["id"] for x in linhas) == sorted(ids)
        return Evidence(verified=ok, verification_method="lido_de_volta_no_banco",
                        details={"tabela": tabela, "linhas": len(linhas)})


# ---------------------------------------------------------------- ver (só lê)
def ver(repo: Repositorio, dono: str, o_que: str, fuso: ZoneInfo, agora) -> str:
    agora = agora if isinstance(agora, datetime) and agora.tzinfo else datetime.now(fuso)
    hoje = agora.astimezone(fuso).date()
    partes: list[str] = []
    if o_que in ("hoje", "lembretes"):
        fim = datetime.combine(hoje + timedelta(days=1), datetime.min.time(), tzinfo=fuso)
        filtros: dict[str, Any] = {"ativo": True}
        if o_que == "hoje":
            filtros["quando"] = ("lt", fim.isoformat())
        lem = repo.listar("lembretes", dono, filtros, ordem="quando.asc", limite=30)
        if lem:
            partes.append("⏰ Lembretes:\n" + "\n".join(
                f"• {datetime.fromisoformat(str(x['quando'])).astimezone(fuso).strftime('%d/%m %H:%M')} {x['texto']}"
                for x in lem))
    if o_que in ("hoje", "contas"):
        filtros = {"paga": False}
        if o_que == "hoje":
            filtros["vencimento"] = ("lte", hoje.isoformat())
        contas = repo.listar("contas", dono, filtros, ordem="vencimento.asc", limite=30)
        if contas:
            partes.append("💡 Contas:\n" + "\n".join(
                f"• {date.fromisoformat(str(x['vencimento'])).strftime('%d/%m')} {x['descricao']} "
                f"{reais(x['centavos'])}" for x in contas))
    if o_que == "compras":
        itens = repo.listar("compras", dono, {"situacao": "lista"}, limite=100)
        if itens:
            partes.append("🛒 Lista de compras:\n" + "\n".join(f"• {x['texto']}" for x in itens))
    if o_que == "aniversarios":
        ani = repo.listar("aniversarios", dono, limite=200)
        if ani:
            def proximo(x):
                dia = date(hoje.year, x["mes"], min(x["dia"], 28 if x["mes"] == 2 else x["dia"]))
                return dia if dia >= hoje else date(hoje.year + 1, dia.month, dia.day)
            ani.sort(key=proximo)
            partes.append("🎂 Aniversários:\n" + "\n".join(f"• {x['dia']:02d}/{x['mes']:02d} {x['nome']}"
                                                           for x in ani[:15]))
    if o_que == "notas":
        notas = repo.listar("notas", dono, ordem="id.desc", limite=15)
        if notas:
            partes.append("📝 Notas:\n" + "\n".join(f"• {x['assunto']}" for x in notas))
    return "\n\n".join(partes) if partes else "Nada por aqui. 🙂"


__all__ = ["TarefaSecretario", "SecretarioErro", "ver", "reais", "fuso_do"]
