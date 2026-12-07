"""Livro de receitas (Fase 6 do ROTEIRO_APP, 02/12/2026; ideia inspirada no Hermes Agent).

Receita = o passo a passo que DEU CERTO, para reaproveitar num pedido parecido em vez de pensar do zero.
Hoje a fonte é o Maestro: o plano validado (`maestro_executar`) que terminou com prova é o passo a passo.

Ciclo de vida (só a APROVADA é oferecida):
- deu certo e não há receita igual → RASCUNHO (nova). Parecida com uma aprovada, mas com outros passos → RASCUNHO
  que "substitui" a aprovada (receita mudada). A aprovada continua valendo até o seu ✅ na nova;
- `/receita aprovar N` → pedido P2 que SEMPRE pede o seu ✅ (preso ao resumo dos passos) → APROVADA;
- uma aprovada que falhar ao ser usada → REVISAO (sai das ofertas até você aprovar de novo);
- `/receita arquivar N` → ARQUIVADA (nada é apagado).
Usar uma receita cria o mesmo `maestro_executar` de sempre: os passos andam com o nível deles e o ✅ do plano
continua sendo pedido. Aprovar a receita só a libera para ser OFERECIDA.

Estado em `07_SISTEMA_DADOS/receitas.json` (escrito só pelo Python). Semelhança medida por script (palavras em
comum, limiar fixo), nunca por IA. Pedido com palavra de segredo não vira receita (o arquivo fica no Drive).
"""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.core.contracts import Status, TaskRequest, TaskType
from app.core.quarentena import _normal
from app.utils.arquivos import gravar_atomico, ler_json, para_json
from app.workers.tarefas_jarvis import _RE_SEGREDO

LIMIAR = 0.6  # parte das palavras importantes em comum (Jaccard) para oferecer uma receita
MAX_VISTOS = 500
# falha que não é culpa da receita: você recusou, a aprovação venceu, o pedido chegou tarde
NAO_CONTA = {"aprovacao_negada", "aprovacao_expirada", "conteudo_alterado", "chegou_tarde"}
SITUACOES = ("rascunho", "aprovada", "revisao", "arquivada", "substituida")
NOME_SITUACAO = {"rascunho": "📝 rascunho", "aprovada": "✅ aprovada", "revisao": "⚠️ em revisão",
                 "arquivada": "📦 arquivada", "substituida": "↩️ substituída"}
_VAZIAS = {"para", "pela", "pelo", "como", "uma", "umas", "uns", "com", "sem", "que", "isso", "esse", "essa", "este",
           "esta", "aqui", "favor", "quero", "preciso", "faca", "fazer", "monte", "montar", "crie", "criar", "minha",
           "meu", "meus", "minhas", "dele", "dela", "sobre", "todo", "toda", "todos", "todas", "mais", "menos"}


def hash_plano(plano: dict) -> str:
    return hashlib.sha256(json.dumps(plano, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def palavras(texto: str) -> list[str]:
    vistas = []
    for w in _normal(texto).split():
        r = w[:-1] if len(w) > 4 and w.endswith("s") else w
        if len(r) >= 4 and r not in _VAZIAS and r not in vistas:
            vistas.append(r)
    return vistas


def semelhanca(a: list[str], b: list[str]) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def texto_passos(plano: dict, limite: int = 1500) -> str:
    linhas = [f"Plano: {plano.get('resumo', '')}"]
    for i, t in enumerate(plano.get("tarefas") or [], 1):
        linhas.append(f"{i}. {str(t.get('instrucao', ''))[:300]} → {t.get('arquivo_esperado', '')}")
    t = "\n".join(linhas)
    return t if len(t) <= limite else t[:limite - 1] + "…"


@dataclass
class Receita:
    id: int
    titulo: str
    gatilho: str           # o pedido que deu origem
    palavras: list[str]
    plano: dict
    hash: str
    situacao: str
    versao: int
    criada_em: str
    origem_req: str
    substitui: Optional[int] = None
    aprovada_em: str = ""
    aprovada_req: str = ""
    usos: int = 0
    falhas: list[dict] = field(default_factory=list)

    def texto(self) -> str:
        troca = f" (muda a receita {self.substitui})" if self.substitui else ""
        return (f"Receita {self.id} v{self.versao}{troca} — {NOME_SITUACAO[self.situacao]}\n"
                f"Pedido de origem: {self.gatilho[:300]}\n{texto_passos(self.plano)}\n"
                f"Usada com sucesso: {self.usos} vez(es); falhas: {len(self.falhas)}")


class LivroReceitas:
    def __init__(self, pasta_estado: Path | str):
        self.arquivo = Path(pasta_estado) / "receitas.json"
        self._trava = threading.Lock()

    # ---------------------------------------------------------------- arquivo
    def _ler(self) -> dict:
        if not self.arquivo.exists():
            return {"proximo_id": 1, "desde": "", "receitas": [], "vistos": []}
        dados = ler_json(self.arquivo)
        for k, v in (("proximo_id", 1), ("desde", ""), ("receitas", []), ("vistos", [])):
            dados.setdefault(k, v)
        return dados

    def _gravar(self, dados: dict) -> None:
        dados["vistos"] = dados["vistos"][-MAX_VISTOS:]
        gravar_atomico(self.arquivo, para_json(dados))

    def iniciar(self, agora: datetime) -> None:
        """Marca o começo: pedidos terminados antes disto não viram receita (não inunda com o histórico)."""
        with self._trava:
            dados = self._ler()
            if not dados["desde"]:
                dados["desde"] = agora.isoformat(timespec="seconds")
                self._gravar(dados)

    def receitas(self) -> list[Receita]:
        return [Receita(**r) for r in self._ler()["receitas"]]

    def receita(self, rid: int) -> Optional[Receita]:
        return next((r for r in self.receitas() if r.id == rid), None)

    # ---------------------------------------------------------------- oferecer
    def parecida(self, texto: str, situacoes=("aprovada",)) -> Optional[tuple[Receita, float]]:
        alvo = palavras(texto)
        melhor = None
        for r in self.receitas():
            if r.situacao not in situacoes:
                continue
            s = semelhanca(alvo, r.palavras)
            if s >= LIMIAR and (melhor is None or s > melhor[1]):
                melhor = (r, s)
        return melhor

    # ---------------------------------------------------------------- aprender com o que terminou
    def observar(self, req: TaskRequest) -> Optional[str]:
        """Olha um `maestro_executar` que terminou. Devolve o aviso para você (ou None). Não repete por pedido."""
        if req.task_type is not TaskType.MAESTRO_EXECUTAR or req.status not in (Status.COMPLETED, Status.FAILED):
            return None
        with self._trava:
            dados = self._ler()
            if req.request_id in dados["vistos"]:
                return None
            dados["vistos"].append(req.request_id)
            if not dados["desde"] or req.updated_at < datetime.fromisoformat(dados["desde"]):
                self._gravar(dados)
                return None
            plano, pedido = req.payload.get("plano"), str(req.payload.get("pedido", ""))
            if not isinstance(plano, dict):
                self._gravar(dados)
                return None
            h = hash_plano(plano)
            receitas = [Receita(**r) for r in dados["receitas"]]
            mesma = next((r for r in receitas if r.hash == h and r.situacao not in ("arquivada", "substituida")), None)
            aviso = None
            if req.status is Status.FAILED:
                codigo = req.error.code if req.error else ""
                if mesma is not None and mesma.situacao == "aprovada" and codigo not in NAO_CONTA:
                    mesma.situacao = "revisao"
                    mesma.falhas.append({"req": req.request_id, "quando": req.updated_at.isoformat(timespec="seconds"),
                                         "erro": (req.error.message if req.error else "")[:300]})
                    aviso = (f"⚠️ A receita {mesma.id} falhou ({req.request_id}) e voltou para revisão: não ofereço "
                             f"mais até você olhar. /receita {mesma.id} para ver; /receita aprovar {mesma.id} quando "
                             "estiver certa")
            elif mesma is not None:
                if mesma.situacao == "aprovada":
                    mesma.usos += 1
            elif _RE_SEGREDO.search(pedido) or _RE_SEGREDO.search(json.dumps(plano, ensure_ascii=False)):
                aviso = ("📒 Deu certo, mas não guardei como receita: o pedido tem palavra de segredo "
                         "(senha, token...) e o livro de receitas fica no Drive.")
            else:
                base = self._parecida_em(receitas, pedido, ("aprovada",))
                nova = Receita(id=dados["proximo_id"], titulo=" ".join(pedido.split())[:80], gatilho=pedido[:2000],
                               palavras=palavras(pedido), plano=plano, hash=h, situacao="rascunho",
                               versao=(base.versao + 1) if base else 1,
                               criada_em=req.updated_at.isoformat(timespec="seconds"), origem_req=req.request_id,
                               substitui=base.id if base else None)
                dados["proximo_id"] += 1
                receitas.append(nova)
                muda = f" (é uma mudança da receita {base.id}, que continua valendo até você decidir)" if base else ""
                aviso = (f"📒 Deu certo, então guardei o passo a passo como RASCUNHO: receita {nova.id}{muda}. "
                         f"Para eu oferecer da próxima vez: /receita aprovar {nova.id}")
            dados["receitas"] = [asdict(r) for r in receitas]
            self._gravar(dados)
            return aviso

    @staticmethod
    def _parecida_em(receitas: list[Receita], texto: str, situacoes) -> Optional[Receita]:
        alvo = palavras(texto)
        cands = [(semelhanca(alvo, r.palavras), r) for r in receitas if r.situacao in situacoes]
        cands = [c for c in cands if c[0] >= LIMIAR]
        return max(cands, key=lambda c: c[0])[1] if cands else None

    # ---------------------------------------------------------------- decisões suas (sempre por pedido)
    def aprovar(self, rid: int, h: str, request_id: str, quando: datetime) -> Receita:
        with self._trava:
            dados = self._ler()
            receitas = [Receita(**r) for r in dados["receitas"]]
            r = next((x for x in receitas if x.id == rid), None)
            if r is None:
                raise ValueError(f"não existe a receita {rid}")
            if r.situacao == "aprovada" and r.aprovada_req == request_id:
                return r  # refazer o mesmo pedido
            if r.hash != h:
                raise ValueError("a receita mudou depois que você viu: nada foi aprovado")
            if r.situacao not in ("rascunho", "revisao"):
                raise ValueError(f"a receita {rid} está {NOME_SITUACAO[r.situacao]}: só rascunho ou revisão se aprova")
            r.situacao, r.aprovada_em, r.aprovada_req = "aprovada", quando.isoformat(timespec="seconds"), request_id
            if r.substitui:
                antiga = next((x for x in receitas if x.id == r.substitui), None)
                if antiga is not None and antiga.situacao == "aprovada":
                    antiga.situacao = "substituida"
            dados["receitas"] = [asdict(x) for x in receitas]
            self._gravar(dados)
            return r

    def arquivar(self, rid: int) -> Receita:
        with self._trava:
            dados = self._ler()
            receitas = [Receita(**r) for r in dados["receitas"]]
            r = next((x for x in receitas if x.id == rid), None)
            if r is None:
                raise ValueError(f"não existe a receita {rid}")
            r.situacao = "arquivada"
            dados["receitas"] = [asdict(x) for x in receitas]
            self._gravar(dados)
            return r


__all__ = ["LivroReceitas", "Receita", "hash_plano", "palavras", "semelhanca", "texto_passos", "LIMIAR",
           "NOME_SITUACAO"]
