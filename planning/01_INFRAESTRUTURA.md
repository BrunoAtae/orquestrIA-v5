---
titulo: Etapa 1 — Infraestrutura (onde roda cada coisa)
status: fechada
data: 2026-12-03
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 2](02_BANCO_E_MEMORIA.md), [Índice](00_INDICE.md)
---

# Etapa 1 — Infraestrutura: onde roda cada coisa

## Decisão final

**Tudo na nuvem.** O PC do dono deixa de ser o servidor.

| Peça | Onde roda | Papel |
|---|---|---|
| Secretário, Maestro e motor Python | **Railway** (plano Hobby, mensal, sem fidelidade) | O "escritório": entende pedidos, planeja, valida permissão, executa, registra logs. Ligado 24h. |
| Banco de dados, login e arquivos | **Supabase** (plano gratuito) | O "arquivo e portaria": guarda dados, controla quem entra, guarda os arquivos gerados. |
| PC do dono | Casa | Só "mãos locais" **opcionais**, para coisas exclusivas do dono (abrir programas, Spotify, limpar pastas). **Nunca atende outro usuário.** |
| App | Celular / PC / Web (Flutter, já existe em `APP/`) | Só tela. Conversa apenas com a API do servidor. |

```
 App Flutter (celular / web / PC)
          │
          ▼
 ┌── RAILWAY (Python, 24h) ────────┐
 │  Secretário · Maestro · Motor   │──► Gateway de IA ──► provedores
 └───────────────┬─────────────────┘
                 ▼
 SUPABASE: banco · login · arquivos · memória (RAG)
                 ▲
 PC do dono: mãos locais (opcional, só do dono)
```

## Por que não deixar o corpo no PC

- PC desligado = ninguém é atendido.
- Dados de outras pessoas passariam pela máquina do dono.
- Um erro do sistema ou da IA poderia mexer nos arquivos pessoais do dono ao atender outra pessoa.

## Por que Railway (e não as alternativas)

Pesquisa de preços feita em 03/12/2026 (conferir na página oficial antes de assinar):

| Opção | Preço encontrado | Motivo da escolha / descarte |
|---|---|---|
| **Railway Hobby** ✅ | US$ 5/mês, com US$ 5 de uso incluídos | Mensal, sem fidelidade, publica direto do GitHub, ninguém administra servidor, aceita limite de gasto. |
| Hostinger KVM 1 (São Paulo) | R$ 29,99/mês só no contrato de 24 meses (R$ 719,76); renova pelo dobro | Compromisso longo e exige administrar o servidor. |
| Hetzner | ~€ 5/mês após reajuste de 2026 | Europa, euro, preços confusos entre fontes. |

**Configurar no Railway:** limite de gasto mensal (hard limit) para nunca passar do teto.

## Custos e rateio

- Orçamento-alvo de nuvem: ~R$ 50/mês.
- Ideia do dono: cada usuário contribui com R$ 5–10/mês. **Sem fins lucrativos por enquanto.** Isso cobre o servidor.
- O custo que **varia** é a IA (principalmente o Maestro). Será calculado **por script** na etapa do Gateway. Regra: cada usuário tem limite próprio de consumo; ninguém gasta o dinheiro dos outros.

## Regra sobre a assinatura do Claude (importante)

- A assinatura do Claude Code do dono é **individual**: serve para o dono testar e para construir o sistema.
- **Não** usar a assinatura para atender outras pessoas (nem familiares): é compartilhar a conta e arrisca bloqueio da ferramenta principal de construção.
- Outros usuários (incluindo a família): usam o Secretário por regras (custo zero de IA) e, para o que precisar de IA, a **API com teto mensal baixo**.
- O Gateway nasce com duas "tomadas": Claude Code (só o dono, testes) e API (para os demais, com teto).

## Pendências desta etapa
- [ ] Confirmar preço final do Railway na página oficial no dia da assinatura.
- [ ] Definir o teto mensal de API (etapa do Gateway).
