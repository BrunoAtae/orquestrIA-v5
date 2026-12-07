---
titulo: Etapa 2 — Banco de dados e memória (RAG)
status: fechada
data: 2026-12-03
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 1](01_INFRAESTRUTURA.md), [Índice](00_INDICE.md)
---

# Etapa 2 — Banco de dados e memória

## Situação atual (verificada no código em 03/12/2026)

- O estado de cada pedido é um arquivo `REQ-AAAAMMDD-NNNN.json` numa pasta sincronizada pelo Google Drive (`SECRETARIO_ENGINE/app/core/state_manager.py`). O código já trata "cópias de conflito do Drive".
- O Supabase hoje é só uma **caixa de correio** entre celular e PC (`SECRETARIO_ENGINE/nuvem/001..005*.sql`). Essas tabelas já separam dados por dono (`dono = auth.uid()` com row level security) — boa base.
- O motor foi feito para **um dono só**. Por isso "não suporta múltiplos usuários".

## Decisão final

Tudo vai para o **Supabase (PostgreSQL)**, nesta ordem:

| Ordem | O quê | Por quê |
|---|---|---|
| 1º | Fila de pedidos e estados (recebido, em execução, aguardando aprovação, concluído, falhou…) | É o coração. Sem isso nada é multiusuário. |
| 1º | Logs (quem fez, o quê, quando, quanto custou) | Funcionalidade central; nasce junto com a fila. |
| 2º | Tarefas, compras, metas, notas, finanças | Um módulo de cada vez; cada um vira uma frente. |
| 3º | **Memória com RAG** (etapa própria, logo depois do corpo) | Depende de fila, login e donos prontos. |

### Regra fixa
**Todo registro nasce com `dono` e `espaco`.** É isso que permite a família entrar depois sem refazer nada. O isolamento é garantido no banco (row level security), não no app.

## Vault do Obsidian: descartado

- O Vault (`Meu Drive/Biblioteca_v3`) **sai da arquitetura**.
- Substituto: **memória com RAG no Supabase** (extensão `pgvector`, disponível no plano gratuito).
- Opcional: importar uma única vez o conteúdo atual do Vault para a memória do dono.

## Como a memória com RAG funciona

- RAG = memória pesquisável: o sistema busca só os trechos relevantes ao pedido, em vez de mandar tudo para a IA (economiza tokens).
- Cada usuário tem o próprio espaço de **memória e preferências** (registros com dono, não pastas de arquivo).
- A busca de um usuário **nunca** devolve trechos de outro.
- É dessa memória e das preferências que o Secretário tira contexto para **tomar iniciativa** (proatividade).
- Para tornar texto pesquisável é preciso um modelo de "embeddings". Existem opções gratuitas que rodam no próprio servidor; escolha técnica fica para a etapa de memória.

## Pendências desta etapa
- [ ] Decidir se importa o Vault atual para a memória do dono.
- [ ] Escolher o modelo de embeddings (técnico, sem custo se possível).
