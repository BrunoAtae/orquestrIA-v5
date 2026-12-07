---
titulo: Etapa 7 — Logs e Central de Atividades
status: fechada
data: 2026-12-04
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 6](06_GATEWAY_E_CUSTO.md), [Índice](00_INDICE.md)
---

# Etapa 7 — Logs e Central de Atividades

Logs são **funcionalidade central do produto**, não só ferramenta interna.

## Central de Atividades (o que o usuário vê) — decisão: opção A

- Lista em **linguagem simples**: "Criei o lembrete do remédio", "O Maestro terminou seu relatório (usou 12% da cota)", "Não consegui ler a foto do boleto".
- Botão **"ver detalhes"** em cada item, para quem quiser saber mais: etapas que o Maestro fez, agentes usados, tempo, motivo de falha, aprovações dadas.
- Falhas aparecem como falhas, com o que fazer em seguida. **Nunca** mostrar como concluído algo que falhou.
- O usuário pode perguntar ao Secretário: "o que o Maestro fez?", "por que falhou?", "por que você me avisou?". O Secretário responde lendo os registros, sem inventar.
- Cada usuário vê **só as próprias atividades** (e, no futuro, as da aba FAMÍLIA em que for membro).

## Painel de administração (só o dono)
- Tudo da Central + detalhes técnicos + consumo em tokens e reais por usuário.

## Três registros por baixo (técnico)
| Registro | Guarda |
|---|---|
| **Operação** | o que aconteceu: pedido, estados (recebido → em execução → concluído/falhou), etapas, tempo. |
| **Auditoria** | quem aprovou o quê, permissões conferidas, ações sensíveis. Protegido contra alteração. |
| **Custo** | tokens, modelo usado, custo, % da cota. |

### Regras técnicas
- Cada operação tem um **identificador único** que liga Secretário, Maestro, motor e integrações.
- Todo registro tem **dono** e **espaço**.
- **Nunca** gravar senhas, tokens ou segredos. Não guardar conversa ou documento inteiro no log — só o necessário para explicar o que aconteceu.

## Pendências desta etapa
- [ ] Definir por quanto tempo os registros ficam guardados (retenção).
