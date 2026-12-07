---
titulo: Etapa 5 — Maestro (trabalhos grandes)
status: fechada
data: 2026-12-04
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 4](04_SECRETARIO.md), [Índice](00_INDICE.md)
---

# Etapa 5 — Maestro

O Maestro cuida de trabalhos grandes. Funciona como uma **pequena equipe**, não como uma IA sozinha. O Secretário é quem passa o pedido a ele; o motor valida e executa.

## Como trabalha

```
Pedido grande
    │
    ▼
1. PLANEJADOR (modelo forte) — divide o trabalho em partes
    │
    ▼
2. EXECUTORES (2+ em paralelo quando fizer sentido)
    │
    ▼
3. REVISOR — confere; se achar erro, devolve ao executor
    │
    ▼
4. ENTREGA — arquivos salvos + registro do que foi feito
```

## Trabalhos previstos

| Trabalho | Como faz | Observação |
|---|---|---|
| Relatório/análise de vendas, planilhas grandes | Python lê e calcula; IA interpreta e escreve | Números sempre por script, nunca de cabeça. |
| Website | Gera os arquivos do site | Publicar na internet é passo separado, com OK do usuário. |
| Achar erro em código grande; integrar app a um produto | Trabalha numa cópia do repositório | Precisa de acesso ao GitHub → Etapa 10. |
| Organizar diretório de pastas | Se as pastas estão no PC do dono, quem executa são as **mãos locais** | Maestro planeja; PC executa → Etapa 9. |

## Regras fixas
- Cada trabalho roda numa **área isolada e temporária** no servidor, sem acesso a dados de outros usuários.
- **Limite de agentes por trabalho** (controle de custo).
- **Revisor obrigatório** em todo entregável. Nada é entregue como concluído sem conferência.
- Tudo vai para os logs: etapas, agentes, tempo, consumo.

## Aprovação e custo (decisão do dono)

- **O plano é mostrado sempre**, em linguagem simples, antes de começar, e o Maestro espera o OK.
- **Usuário final não vê tokens nem reais.** Vê o custo como **% da cota do mês** ("este trabalho deve usar ~15% da sua cota").
- **Cada plano de assinatura tem uma cota mensal** (limitador por usuário; por baixo, conta tokens).
- **Cota insuficiente:** o Maestro avisa e oferece versão mais simples ou esperar o próximo mês. Nunca passa do limite sozinho.
- **O dono (administrador)** vê tudo em tokens e reais num painel de administração.
- O Secretário não pede OK para coisas pequenas, mas o consumo dele também entra na cota.
- Detalhes de cotas e planos → [Etapa 6 (Gateway de IA e custo)](00_INDICE.md).

## Pendências desta etapa
- [ ] Definir planos e cotas (Etapa 6).
