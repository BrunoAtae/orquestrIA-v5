---
id: sistema-agentes
tipo: sistema
status: ativo
atualizado: {{DATA}}
origem: "modelo da segunda instalação"
tags: [agentes]
---

# Quem faz o quê

Voltar ao [Nível 0](CLAUDE.md).

| Papel | O que é | Faz | Não faz |
|---|---|---|---|
| **Secretário** | Python (sem IA) | Recebe do Telegram, confere quem mandou, aplica as permissões, cuida da fila, da Agenda, do Gmail e da lista do dia | Não entende texto livre sozinho |
| **Conversa** | Claude (Sonnet), só lê a Biblioteca | Entende a frase, responde e sugere o comando certo | Não executa nada: quem executa é o Python |
| **Claude local** (`/claude`) | Claude numa pasta só do pedido | Escreve textos e listas em arquivo | Sem comandos do computador e sem internet |
| **Maestro** (`/maestro`) | Opus | Planeja um pedido maior; {{PESSOA}} aprova; o Claude local executa | Não age sem o OK |
| **Pesquisa** (`/pesquisa`) | Claude só com internet | Pesquisa e responde com as fontes | Não abre arquivo |

Esta instalação **não mexe no computador**: sem comandos do PC, sem apagar, sem rotinas, sem jogos.

Regra de ouro: nenhum agente aumenta as próprias permissões nem inventa prazo, resultado ou prova.
