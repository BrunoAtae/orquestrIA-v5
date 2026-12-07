---
titulo: Planos das frentes — leia primeiro (divisão entre as duas pessoas)
status: rascunho para revisão do dono
data: 2026-12-04
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md)
---

# Planos das frentes — leia primeiro

O trabalho foi dividido entre duas pessoas, cada uma com o seu Claude Code. **Os Claudes não conversam entre si.** Eles se coordenam por estes arquivos e pelos Pull Requests no GitHub.

| Leva | Frente A — dono | Frente B — parceiro |
|---|---|---|
| 1 | [F1 Corpo](F1_CORPO.md): banco, fila, logs, login | [F2 Gateway](F2_GATEWAY.md): porta da IA e cotas |
| 2 | [F3 Servidor](F3_SERVIDOR.md): Railway e a API | [F4 App](F4_APP.md): Android e Windows |
| 3 | [F5 Secretário](F5_SECRETARIO.md): regras, Haiku, avisos | [F6 Maestro](F6_MAESTRO.md): equipe com revisor |
| 4 | [F7 Integrações](F7_INTEGRACOES.md): Agenda, Gmail, Spotify | [F8 Memória](F8_MEMORIA.md): RAG |

## Regras de convivência

1. **Um arquivo de plano por frente**, nesta pasta, com o mesmo formato (objetivo, restrições, pontos de atenção, tarefas com teste primeiro).
2. **Cada frente no seu ramo** (`frente/<nome>`) e na sua pasta (ver `../11_FRENTES.md`). Ninguém mexe na pasta da outra pessoa.
3. **Peças que uma frente entrega para outra** ficam na seção **"Interfaces"** de cada tarefa, com nome e assinatura exatos. Quem consome usa **esse nome**. Se precisar mudar, avisa no PR. Nunca muda em silêncio.
4. **Pontos de encontro já combinados nos planos A** (o parceiro confere e responde no próprio plano B):
   - **F1 → F2:** o custo de cada chamada de IA é gravado por `Registros.custo(op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd)` (ver F1, Tarefa 6). Se a F2 preferir outro formato, escreve no `F2_GATEWAY.md` e os dois ajustam antes de juntar a Leva 1.
   - **F2 → F5 e F7:** a F5 e a F7 chamam a IA **só pelo Gateway**. O `F2_GATEWAY.md` precisa dizer: o nome da função de chamar, como passar `dono`/`espaco`/`papel`, e se aceita **imagem** (a F5 precisa, para foto de receita e de boleto).
   - **F3 → F4:** o contrato da API está em `docs/api/CONTRATO.md` (F3, Tarefa 1). A F4 usa API simulada até o servidor existir.
   - **F3 → F6:** trabalho para o PC (mãos locais) entra pela fila `criar_trabalho_pc(...)` (F3, Tarefa 6).
   - **F5 → F8:** a tabela `notas` nasce na F5; a F8 decide se indexa.
5. **Juntar no principal (merge) é só com o OK do dono**, entre uma leva e outra. O Claude não junta sozinho.
6. Estes planos são **rascunhos**: o dono revisa antes de cada leva começar. Nenhum código foi escrito ainda.

## Ordem de leitura para um Claude que vai executar uma frente
`../00_INDICE.md` → `../PLANO_MESTRE.md` (seções 8, 10 e 11) → este arquivo → o plano da sua frente → os planos das frentes de que a sua depende (seções "Interfaces").
