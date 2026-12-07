---
titulo: Etapa 6 — Gateway de IA e custo (plano e cotas)
status: fechada
data: 2026-12-04
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 5](05_MAESTRO.md), [Etapa 1](01_INFRAESTRUTURA.md), [Índice](00_INDICE.md)
---

# Etapa 6 — Gateway de IA e custo

## O que é o Gateway
A única porta por onde o sistema fala com provedores de IA. Secretário e Maestro **nunca** chamam a IA direto. O Gateway escolhe o modelo, conta o consumo, aplica limites e registra o custo nos logs.

### Tomadas (provedores)
| Tomada | Quem usa | Estado |
|---|---|---|
| Claude Code (assinatura do dono) | **Só o dono**, para testes e construção | Ligada |
| API Anthropic (paga por uso) | Demais usuários | Pronta; liga quando houver verba/usuários |
| Outros provedores (OpenAI, DeepSeek, Llama…) | Futuro | Estrutura permite trocar sem reescrever |

## Plano de assinatura
- **Plano único** no começo: todos contribuem com o mesmo valor (R$ 5–10/mês, sem lucro) e têm as mesmas regras.

## O que gasta cota e o que não gasta

| Parte | Cota | Limite |
|---|---|---|
| **Secretário por regras** | Não gasta | **Ilimitado** (custo zero de IA). |
| **Haiku** (frase confusa, ler receita, ler boleto por foto) | **Não gasta** | **Ilimitado para o usuário**, sem contador na tela. Só existe uma **trava invisível contra abuso**: limite de velocidade (chamadas por minuto) + teto diário alto, para barrar robô/uso anormal. Uso normal nunca chega nele. |
| **Maestro** | **Gasta a cota mensal** | Plano mostrado sempre, com custo em **% da cota**; nunca passa do limite sozinho ([Etapa 5](05_MAESTRO.md)). |

## Proteções para o dono
- **Alerta** quando o gasto total com Haiku passar de um valor definido pelo dono.
- Limite de gasto no Railway e teto de gasto na conta da API.
- **Painel de administração**: consumo por usuário em tokens e reais.

## Regra de números
O tamanho da cota, o teto de abuso e o valor do alerta serão calculados **por script**, com os preços oficiais da API no dia — nunca de cabeça.

## Pendências desta etapa
- [ ] Script de custo: preço por tipo de trabalho do Maestro, Haiku por chamada, cota que cabe em R$ 5–10.
- [ ] Definir o valor do alerta de gasto do Haiku.
