---
titulo: Etapa 4 — Secretário (dia a dia e iniciativa)
status: fechada
data: 2026-12-03
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 3](03_LOGIN_E_ESPACOS.md), [Índice](00_INDICE.md)
---

# Etapa 4 — Secretário

O Secretário é o ponto de contato do dia a dia. Regra de ouro: **resolver por regras (Python) sempre que der; IA só quando precisar.** Ele **propõe**; o motor **valida e executa**.

## Os três níveis

### Nível 1 — Regras (custo zero de IA)

| Pedido | Como resolve |
|---|---|
| Anotar coisas | Guarda o texto na memória do usuário. |
| Lembrete | Entende "amanhã às 9h", "toda segunda" e avisa na hora. |
| Rotina | Repete no intervalo definido. |
| Aniversários | Repetição anual + avisos antes da data. |
| Lista de compras | Adiciona, risca, mostra (já existe no código: `app/lista/`). |
| Contas | Registra valor e vencimento; avisa antes. Linha digitável de boleto → Python extrai valor e vencimento, sem IA. |

### Nível 2 — IA leve (Haiku), centavos por uso

| Pedido | Por quê |
|---|---|
| Frase que as regras não entenderam | IA interpreta e devolve pedido estruturado ao motor. |
| Ler receita médica (foto) | IA lê imagem. Tarefa média, não precisa do Maestro. |
| Foto/PDF de boleto sem linha digitável | IA lê imagem. |

**Receita médica — regras de segurança:**
- Só **transcreve** o que está escrito. **Nunca** interpreta dose nem dá conselho médico.
- Mostra o que leu e **pede confirmação** antes de criar lembretes de remédio.
- Dado de saúde (LGPD): fica só no espaço pessoal.

### Nível 3 — Maestro
Só para trabalhos grandes (planilhas, análises, documentos). Nada do dia a dia listado precisa dele.

### Acompanhamento de entrega
Depende de serviço externo (Correios/transportadoras; API oficial dos Correios costuma exigir contrato) → **Etapa 10 (integrações)**, pendente de pesquisa. Até lá: guarda o código de rastreio e lembra o usuário de conferir.

## Iniciativa (avisos automáticos)

| Assunto | Quando avisa |
|---|---|
| **Conta** | vence esta semana · vence amanhã · vence hoje |
| **Remédio** | daqui a 15 min · agora |
| **Aniversário** | este mês · esta semana · hoje |

### Horário de silêncio
- **22h às 6h**: o Secretário não incomoda.
- **Exceção:** lembretes e notificações com hora marcada (ex.: remédio, lembrete criado pelo usuário) **são prioridade e são enviados mesmo no silêncio**.
- Avisos de antecedência (conta da semana, aniversário do mês) gerados no silêncio esperam até as 6h.
- *(Interpretação registrada; o dono pode corrigir.)*

### Regras gerais da iniciativa
- Configurável por usuário (cada um define seus avisos e silêncio).
- Sem repetição: o mesmo aviso não é mandado duas vezes no mesmo marco.
- Todo aviso vai para os logs (o usuário pode perguntar "por que você me avisou?").

## Pendências desta etapa
- [ ] Pesquisar rastreio de entregas (Etapa 10).
