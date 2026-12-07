---
titulo: F8 — Escolha do modelo de embeddings
status: proposta; medição real pendente
data: 2026-12-04
relacionados: [Plano F8](F8_MEMORIA.md)
---

# F8 — Escolha do modelo de embeddings

## Situação
**Ainda não medido.** No ambiente em que a F8 foi construída não dá para instalar pacotes (sem rede para o `pip`), então o `fastembed` e os modelos não foram baixados. Nenhum número abaixo foi inventado: a tabela fica vazia até a medição rodar.

## Proposta (até a medição)
Padrão: **`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`**: 384 dimensões, licença Apache-2.0, multilíngue (inclui português), está no registro de modelos do `fastembed` e é pequeno o bastante para o plano Hobby do Railway. Alternativa: `intfloat/multilingual-e5-small` (384, MIT), se o `fastembed` instalado tiver.

A tabela `memoria_trechos` (`nuvem/015_memoria.sql`) já nasce com `vector(384)`, que serve para os dois.

## Como medir (no PC ou no servidor, com internet)
1. `pip install fastembed`
2. O dono escreve 30 perguntas reais em `perguntas.json`: `[{"pergunta": "...", "arquivo": "02_PROJETOS/frete.md"}, ...]`.
3. `python -m app.memory.rag.medir_modelos --perguntas perguntas.json --pasta "C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3"`
4. Copiar a tabela impressa para cá e escolher pelo **acerto entre os 5 primeiros**; empate → o mais leve.

## Resultado da medição
| Modelo | Acerto (5 primeiros) | Indexar | Por pergunta | Memória |
|---|---|---|---|---|
| (pendente) | | | | |
