"""Índice da memória (F8, Tarefa 3): guardar, esquecer e buscar trechos, sempre presos a `dono` e `espaco`.

Isolamento em três lugares (ponto de atenção 1): este código exige e passa o dono; a função SQL `buscar_memoria`
filtra por ele; o RLS é a segunda tranca. Cada trecho guarda o modelo e a dimensão: busca com modelo diferente não
mistura (ponto de atenção 3).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.memory.rag.banco import ClienteBanco
from app.memory.rag.embedder import Embedder
from app.memory.rag.fatiador import fatiar

_RE_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def eh_uuid(v: object) -> bool:
    return isinstance(v, str) and bool(_RE_UUID.match(v))


ORIGENS = frozenset({"nota", "preferencia", "vault", "aprendido"})  # aprendido: 018, a noite
LIMITE_K = 20


class MemoriaErro(Exception):
    pass


@dataclass(frozen=True)
class TrechoAchado:
    origem: str
    origem_id: str
    titulo: str
    texto: str
    pontos: float


def conferir_dono(dono: str, espaco: str) -> tuple[str, str]:
    if not eh_uuid(dono) or not eh_uuid(espaco):
        raise MemoriaErro("A memória precisa do dono e do espaço (uuid).")
    return dono.lower(), espaco.lower()


class IndiceMemoria:
    TABELA = "memoria_trechos"

    def __init__(self, banco: ClienteBanco, embedder: Embedder):
        self.banco = banco
        self.embedder = embedder

    def guardar(self, dono: str, espaco: str, origem: str, origem_id: str, titulo: str, texto: str) -> int:
        """Quantos trechos novos foram gravados. Repetir com o mesmo texto não faz nada."""
        dono, espaco = conferir_dono(dono, espaco)
        if origem not in ORIGENS:
            raise MemoriaErro(f"origem desconhecida: {origem}")
        novos = {t.hash: t for t in fatiar(texto, titulo, origem, str(origem_id))}
        filtro = {"dono": dono, "espaco": espaco, "origem": origem, "origem_id": str(origem_id)}
        existentes = self.banco.selecionar(self.TABELA, filtro, colunas="id,hash,modelo")
        ficam = {x["hash"] for x in existentes if x["hash"] in novos and x.get("modelo") == self.embedder.nome}
        velhos = [x["id"] for x in existentes if x["id"] is not None and
                  (x["hash"] not in novos or x.get("modelo") != self.embedder.nome)]
        if velhos:
            self.banco.apagar(self.TABELA, {**filtro, "id": ("in", velhos)})
        faltam = [t for h, t in novos.items() if h not in ficam]
        if not faltam:
            return 0
        vetores = self.embedder.vetores_de_trechos([f"{t.titulo}\n{t.texto}" for t in faltam])
        self.banco.inserir(self.TABELA, [{
            "dono": dono, "espaco": espaco, "origem": t.origem, "origem_id": t.origem_id, "titulo": t.titulo,
            "texto": t.texto, "hash": t.hash, "modelo": self.embedder.nome, "dimensao": self.embedder.dimensao,
            "vetor": v} for t, v in zip(faltam, vetores)])
        return len(faltam)

    def esquecer(self, dono: str, espaco: str, origem: str, origem_id: str) -> int:
        dono, espaco = conferir_dono(dono, espaco)
        return self.banco.apagar(self.TABELA, {"dono": dono, "espaco": espaco, "origem": origem,
                                               "origem_id": str(origem_id)})

    def precisa_reindexar(self, dono: str, espaco: str) -> bool:
        dono, espaco = conferir_dono(dono, espaco)
        return bool(self.banco.selecionar(self.TABELA, {"dono": dono, "espaco": espaco,
                                                        "modelo": ("neq", self.embedder.nome)}, "id", limite=1))

    def buscar(self, dono: str, espaco: str, pergunta: str, k: int = 5) -> list[TrechoAchado]:
        dono, espaco = conferir_dono(dono, espaco)
        if not (pergunta or "").strip():
            return []
        linhas = self.banco.rpc("buscar_memoria", {
            "p_dono": dono, "p_espaco": espaco, "p_vetor": self.embedder.vetor_da_pergunta(pergunta),
            "p_texto": pergunta[:500], "p_modelo": self.embedder.nome, "p_k": max(1, min(int(k), LIMITE_K))}) or []
        return [TrechoAchado(x["origem"], str(x["origem_id"]), x["titulo"], x["texto"], float(x.get("pontos") or 0))
                for x in linhas]


class IndiceMemoriaFalso(IndiceMemoria):
    """Para os testes da F5 e da F6: banco em memória e embedder falso, com o mesmo isolamento."""

    def __init__(self):
        from app.memory.rag.banco import BancoMemoria
        from app.memory.rag.embedder import EmbedderFalso
        super().__init__(BancoMemoria(), EmbedderFalso())


__all__ = ["IndiceMemoria", "IndiceMemoriaFalso", "TrechoAchado", "MemoriaErro", "conferir_dono", "ORIGENS"]
