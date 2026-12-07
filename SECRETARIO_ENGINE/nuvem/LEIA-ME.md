# Arquivos SQL do Supabase — em que ordem rodar

Cada arquivo é colado **inteiro** no Supabase > **SQL Editor** > **New query** > **Run**. Todos podem rodar de novo
sem estragar nada (usam `if not exists` e `drop policy if exists`).

| Ordem | Arquivo | O que cria | Frente |
|---|---|---|---|
| 1 | `001_caixa_e_painel.sql` a `005_dispositivos.sql` | ponte do PC com o celular (já em uso). O `005` também é usado pelo servidor da nuvem (aviso push, F3) | antes do plano |
| 2 | `010_corpo.sql` | espaços, pedidos, fila, idempotência, aprovações, Central de Atividades, auditoria, custo | F1 |
| 3 | `011_maos_locais.sql` | PCs cadastrados, fila de trabalho do PC, chave geral do admin | F3 |
| 4 | `012_secretario.sql` | lembretes, contas, aniversários, compras, notas, preferências e avisos já mandados | F5 |
| 5 | `013_integracoes.sql` | cofre cifrado das contas Google e Spotify, conexões | F7 |
| 6 | `014_maestro_entregas.sql` e `015_memoria.sql` | entregas do Maestro e memória | outras frentes |
| 7 | `017_custo_por_papel.sql`, `018_aprendizado.sql`, `019_licoes_maestro.sql` e `020_iniciativas.sql` | custo por papel; aprendizado da noite (perfil, sugestões e atalhos de cada pessoa; o `018` também deixa a memória aceitar fatos aprendidos: rode depois do `015`); lições do Maestro compartilhadas entre todos (precisa do `015`); iniciativas aprovadas que rodam sozinhas no horário | Gateway; aprendizado |
| 8 | `016_permissoes.sql` | **por último**: dá ao servidor e ao app a permissão nas tabelas (projetos novos do Supabase não dão sozinhos; sem ele aparece `permission denied`, código 42501). Rode de novo se rodar outro arquivo depois | publicação |

## Depois de rodar o `010_corpo.sql`, confira
1. Em **Table Editor** aparecem `espacos`, `membros`, `pedidos`, `registro_operacao` e as outras.
2. Em **Authentication > Users**, cada conta que já existia ganhou uma linha em `membros` (papel `dono`) e um
   espaço `pessoal` em `espacos`. Contas novas ganham sozinhas, no primeiro cadastro.
3. A tabela `registro_auditoria` recusa mudança e exclusão (é de propósito: auditoria só cresce).

## Quem lê e quem escreve
- **O servidor** (Railway) escreve tudo, com a chave de serviço (`SUPABASE_CHAVE_SERVICO`). Essa chave fica só nas
  variáveis do Railway, **nunca** no app nem no código.
- **O app** só lê o que é do próprio usuário (as regras RLS garantem). Ele nunca grava pedido direto: pede à API.

## Testar o SQL no computador (opcional, para quem programa)
Com um Postgres local, os testes aplicam os arquivos de verdade:
`ORQUESTRIA_PG_TESTE="-h /tmp -p 5433 -U postgres" python -m pytest tests/test_sql_corpo.py`.
Sem a variável, esses testes são pulados e só o texto do SQL é conferido.
