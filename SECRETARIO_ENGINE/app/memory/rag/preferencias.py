"""Preferências do usuário (F8, Tarefa 4), para o Secretário tomar iniciativa.

Lista FECHADA de chaves (o Secretário não inventa chave). Preferência "aprendida" nunca sobrescreve a que o
usuário disse. Sem segredo e sem dado de saúde.
"""
from __future__ import annotations

from app.memory.rag.banco import ClienteBanco
from app.memory.rag.fatiador import tem_segredo
from app.memory.rag.indice import MemoriaErro, conferir_dono

CHAVES = frozenset({"horario_preferido_avisos", "tratamento", "cidade", "lembrar_contas_com_antecedencia_dias",
                    "assuntos_de_interesse"})
FONTES = frozenset({"usuario", "aprendida"})
_SAUDE = ("remedio", "remédio", "receita", "dose", "diagnostico", "diagnóstico", "humor", "doença", "doenca")


class Preferencias:
    TABELA = "preferencias"

    def __init__(self, banco: ClienteBanco):
        self.banco = banco

    def guardar(self, dono: str, espaco: str, chave: str, valor: str, fonte: str = "usuario") -> bool:
        """Devolve se gravou (False quando uma aprendida tentou passar por cima da do usuário)."""
        dono, espaco = conferir_dono(dono, espaco)
        if chave not in CHAVES:
            raise MemoriaErro(f"preferência desconhecida: {chave}")
        if fonte not in FONTES:
            raise MemoriaErro("fonte precisa ser 'usuario' ou 'aprendida'")
        valor = " ".join(str(valor or "").split())
        if not valor or len(valor) > 300:
            raise MemoriaErro("o valor precisa ter de 1 a 300 caracteres")
        if tem_segredo(valor) or any(p in valor.lower() for p in _SAUDE):
            raise MemoriaErro("preferência não guarda segredo nem dado de saúde")
        atual = self.banco.selecionar(self.TABELA, {"dono": dono, "chave": chave}, "fonte", limite=1)
        if atual and atual[0].get("fonte") == "usuario" and fonte == "aprendida":
            return False
        self.banco.inserir(self.TABELA, [{"dono": dono, "espaco": espaco, "chave": chave, "valor": valor,
                                          "fonte": fonte}], upsert="dono,chave")
        return True

    def listar(self, dono: str, espaco: str) -> dict[str, str]:
        dono, espaco = conferir_dono(dono, espaco)
        return {x["chave"]: x["valor"] for x in self.banco.selecionar(self.TABELA, {"dono": dono, "espaco": espaco},
                                                                       "chave,valor")}

    def apagar(self, dono: str, espaco: str, chave: str) -> int:
        dono, espaco = conferir_dono(dono, espaco)
        return self.banco.apagar(self.TABELA, {"dono": dono, "espaco": espaco, "chave": chave})


__all__ = ["Preferencias", "CHAVES"]
