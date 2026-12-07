"""Escada de autonomia (Fase 8). Vault: 00_SISTEMA/PERMISSOES.md, "Níveis fixos agora, escada só na Fase 8".

Níveis (por "chave" = tipo, ou tipo:destinatário no e-mail):
  0 = pergunta sempre (P2 normal)   1 = faz e avisa (o P2 vai direto para a fila, e o aviso chega)
Regras impostas aqui:
- SUBIR: nunca sozinho. Depois de `limiar` aprovações seguidas sem recusa, o sistema CRIA um pedido
  `autonomia_subir` (P2): só sobe se o usuário aprovar esse pedido (botão, conteúdo exato, validade).
- Só sobem os tipos de PROMOVIVEIS. O resto (inclusive a própria escada) fica no nível 0 para sempre.
- E-mail: a chave inclui o destinatário. Destinatário novo começa do zero (nunca é autônomo).
- BAIXAR: sempre permitido (comando ou automático). Execução autônoma que falha volta ao nível 0.
- Recusa zera a contagem de aprovações seguidas.
Origem: autonomia.py da v2 (escada 0/1/2 e lista proibida); na v3 a escada tem 2 degraus.
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.core.contracts import TaskRequest, TaskType
from app.utils.arquivos import gravar_atomico, ler_json, para_json

log = logging.getLogger("secretario.autonomia")

NIVEIS = {0: "pergunta sempre", 1: "faz e avisa"}
NIVEL_MAX = 1
# Conservador (P-23 ainda sem o critério do usuário): só e-mail para destinatário já aprovado N vezes
# e o teste. MAESTRO_EXECUTAR fica de fora: cada plano é diferente, aprovar um não diz nada do próximo.
PROMOVIVEIS = frozenset({TaskType.EMAIL_ENVIAR, TaskType.TEST_APPROVAL})


def chave_de(req: TaskRequest) -> str:
    if req.task_type is TaskType.EMAIL_ENVIAR:
        return f"{req.task_type.value}:{str(req.payload.get('para', '')).strip().lower()}"
    return req.task_type.value


def tipo_da_chave(chave: str) -> Optional[TaskType]:
    try:
        return TaskType(chave.split(":", 1)[0])
    except ValueError:
        return None


class Escada:
    def __init__(self, pasta_estado: Path, limiar: int = 5):
        self.arq = Path(pasta_estado) / "autonomia.json"
        self.limiar = max(2, int(limiar))

    # ---- persistência (um arquivo; só o laço principal escreve)
    def _ler(self) -> dict:
        try:
            return ler_json(self.arq) if self.arq.exists() else {"chaves": {}}
        except (OSError, ValueError):
            log.error("autonomia.json ilegível: tudo volta para 'pergunta sempre'")
            return {"chaves": {}}

    def _gravar(self, dados: dict) -> None:
        gravar_atomico(self.arq, para_json(dados))

    def _reg(self, dados: dict, chave: str) -> dict:
        return dados["chaves"].setdefault(chave, {"nivel": 0, "seguidas": 0, "pedido": None, "historico": []})

    @staticmethod
    def _anotar(reg: dict, quando: datetime, texto: str) -> None:
        reg["historico"] = [*reg.get("historico", []), f"{quando:%d/%m/%Y %H:%M} {texto}"][-20:]

    # ---- consulta
    def promovivel(self, chave: str) -> bool:
        t = tipo_da_chave(chave)
        if t is TaskType.EMAIL_ENVIAR and not chave.split(":", 1)[1:]:
            return False
        return t in PROMOVIVEIS

    def nivel(self, chave: str) -> int:
        if not self.promovivel(chave):
            return 0
        reg = self._ler()["chaves"].get(chave) or {}
        return max(0, min(NIVEL_MAX, int(reg.get("nivel", 0))))

    def resumo(self) -> list[dict]:
        d = self._ler()["chaves"]
        return [{"chave": k, "nivel": self.nivel(k), "seguidas": v.get("seguidas", 0), "pedido": v.get("pedido")}
                for k, v in sorted(d.items())]

    # ---- eventos
    def aprovado(self, chave: str, quando: datetime) -> bool:
        """Mais uma aprovação sem recusa. True = hora de PERGUNTAR se pode subir."""
        if not self.promovivel(chave):
            return False
        dados = self._ler()
        reg = self._reg(dados, chave)
        reg["seguidas"] = int(reg.get("seguidas", 0)) + 1
        hora = reg["seguidas"] >= self.limiar and self.nivel(chave) < NIVEL_MAX and not reg.get("pedido")
        self._gravar(dados)
        return hora

    def recusado(self, chave: str, quando: datetime) -> None:
        dados = self._ler()
        reg = self._reg(dados, chave)
        reg["seguidas"] = 0
        self._anotar(reg, quando, "recusa: contagem zerada")
        self._gravar(dados)

    def marcar_pedido(self, chave: str, request_id: Optional[str]) -> None:
        dados = self._ler()
        self._reg(dados, chave)["pedido"] = request_id
        self._gravar(dados)

    def subir(self, chave: str, quando: datetime, por: str) -> Optional[int]:
        """Só chamado pelo executor de `autonomia_subir` (depois da SUA aprovação)."""
        if not self.promovivel(chave):
            return None
        dados = self._ler()
        reg = self._reg(dados, chave)
        reg["nivel"] = min(NIVEL_MAX, int(reg.get("nivel", 0)) + 1)
        reg["pedido"] = None
        reg["seguidas"] = 0
        self._anotar(reg, quando, f"subiu para {reg['nivel']} ({NIVEIS[reg['nivel']]}), aprovado por {por}")
        self._gravar(dados)
        return reg["nivel"]

    def adiar(self, chave: str, quando: datetime) -> None:
        dados = self._ler()
        reg = self._reg(dados, chave)
        reg["pedido"] = None
        reg["seguidas"] = 0
        self._anotar(reg, quando, "subida não aprovada: contagem zerada")
        self._gravar(dados)

    def baixar(self, chave: str, quando: datetime, motivo: str) -> int:
        dados = self._ler()
        reg = self._reg(dados, chave)
        reg["nivel"] = 0
        reg["seguidas"] = 0
        self._anotar(reg, quando, f"baixou para 0: {motivo}")
        self._gravar(dados)
        log.warning("autonomia de %s baixou para 0: %s", chave, motivo)
        return 0


def comando_autonomia(escada):
    """/autonomia = ver (só lê). /autonomia baixar <chave> = volta a perguntar sempre (P0).
    Subir NÃO existe como comando: só pelo pedido que o próprio sistema cria e você aprova. É do núcleo (segurança),
    não de um módulo."""
    from app.core.router import NovoPedido, Responder

    def fazer(resto: str):
        partes = resto.split(maxsplit=1)
        if partes and partes[0].lower() == "baixar":
            if len(partes) < 2:
                return Responder("Formato: /autonomia baixar <chave> (veja as chaves com /autonomia)")
            return NovoPedido(TaskType.AUTONOMIA_BAIXAR, {"chave": partes[1].strip().lower()})
        linhas = [f"- {r['chave']}: nível {r['nivel']} ({NIVEIS[r['nivel']]}), {r['seguidas']} aprovação(ões) seguida(s)"
                  for r in escada.resumo()]
        return Responder("Autonomia (tudo começa em 'pergunta sempre'):\n" + ("\n".join(linhas) or "- nada registrado ainda")
                         + f"\nDepois de {escada.limiar} aprovações seguidas, eu PERGUNTO se posso subir. Nunca subo sozinho.")
    return fazer
