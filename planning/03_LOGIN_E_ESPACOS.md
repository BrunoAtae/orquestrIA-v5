---
titulo: Etapa 3 — Login e espaços (aba FAMÍLIA)
status: fechada
data: 2026-12-03
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 2](02_BANCO_E_MEMORIA.md), [Índice](00_INDICE.md)
---

# Etapa 3 — Login e espaços

## Decisão final (agora)

- Login pelo **Supabase Auth** (gratuito).
- Cada usuário tem **um espaço pessoal**, criado automaticamente no primeiro login.
- Nesse espaço só existe **o dono**. Ninguém mais entra no espaço pessoal de ninguém.
- **Não** se constroem agora telas de convite nem espaço compartilhado.

## Preparado na estrutura (sem custo, sem telas)

Todo registro já nasce com `dono` e `espaco` (regra da [Etapa 2](02_BANCO_E_MEMORIA.md)). Assim a aba FAMÍLIA pode ser ligada depois sem refazer o banco.

## Futuro: aba FAMÍLIA

Ideia do dono para quando houver necessidade:

- O usuário cria uma aba **FAMÍLIA** e **convida** pessoas (cônjuge, mãe, pai…).
- Os membros compartilham módulos como **calendário, finanças, humor, kanban** etc.
- **Papéis da FAMÍLIA:**

| Papel | Pode |
|---|---|
| **Dono** | Tudo: convidar, remover, mudar papéis, apagar o espaço. |
| **Membro** | Ver e mexer em tudo que está compartilhado no espaço. |
| **Leitor** | Só ver. |

### Regras que valem para a aba FAMÍLIA
- Compartilhar a FAMÍLIA **não** dá acesso à memória privada nem ao espaço pessoal de ninguém.
- Cada módulo entra na FAMÍLIA **por escolha** (ex.: compartilhar calendário, mas não finanças).
- **Humor** é dado sensível de saúde (LGPD): só é compartilhado se o próprio usuário ativar, módulo a módulo.
- Permissões são conferidas no **servidor/banco**, nunca só no app.

## Pendências desta etapa
- [ ] Nenhuma para agora. A aba FAMÍLIA vira etapa própria quando houver necessidade.
