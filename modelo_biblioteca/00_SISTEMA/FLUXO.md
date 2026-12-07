---
id: sistema-fluxo
tipo: sistema
status: ativo
atualizado: {{DATA}}
origem: "modelo da segunda instalação"
tags: [fluxo, contrato]
---

# Fluxos, estados e contrato

Abra quando for criar, rastrear ou recuperar uma solicitação. Voltar ao [Nível 0](CLAUDE.md).

## Fluxo A: solicitação simples
Exemplo: "Me lembre de pagar a conta amanhã."
1. Telegram recebe. 2. Python confere que é {{PESSOA}} e cria o `request_id`. 3. **Texto livre:** um modelo pequeno (Haiku ou Sonnet via `claude -p`) traduz a frase numa ação de lista fechada. Ele não executa nada. Mensagem que já é comando exato (`/hoje`) dispensa o modelo. 4. Python **valida** a ação contra o contrato e **confere a permissão** (P0, P1 ou P2). 5. O Maestro só entra se houver ambiguidade ou contexto relevante. 6. Python executa a integração autorizada (Agenda, Gmail). 7. A integração devolve um identificador. 8. Python **verifica** o resultado. 9. Registra no Vault (`04_OPERACOES/`). 10. Telegram recebe a confirmação.

A IA é só a tradutora: interpreta; o Python decide, executa e prova. Operação simples não chama o Opus.

## Fluxo B: projeto complexo
Exemplo: "Desenvolva um sistema de controle de estoque."
1. Telegram recebe. 2. Python registra o pedido. 3. Maestro lê os índices do Vault. 4. Abre só os documentos relevantes. 5. Planeja e define etapas. 6. Python cria as tarefas e controla a fila. 7. Claude Code executa o trabalho local autorizado. 8. Haiku organiza tarefas auxiliares. 9. Maestro revisa. 10. Python verifica arquivos, testes e resultados. 11. Vault recebe projeto, decisões, pendências e histórico. 12. Telegram recebe o relatório.

Nesta instalação, o Fluxo B é o `/maestro`: o Opus planeja, {{PESSOA}} aprova e o Claude local executa numa pasta só do pedido.

## Estados
Estados: `RECEIVED`, `CLASSIFIED`, `PLANNED`, `AWAITING_APPROVAL`, `QUEUED`, `RUNNING`, `VERIFYING`, `COMPLETED`, `FAILED`, `INTERRUPTED`.

`AWAITING_APPROVAL` só existe para **P2** (e para P1 que uma regra explícita exija, como o plano de um projeto). Os ramos:

- **P0 (leitura):** `RECEIVED` → `CLASSIFIED` → `RUNNING` → `COMPLETED`. Sem aprovação.
- **P1 (operação autorizada):** `RECEIVED` → `CLASSIFIED` → `QUEUED` → `RUNNING` → `VERIFYING` → `COMPLETED`. Sem aprovação; mostra o que fez e oferece Desfazer.
- **P2 (restrito):** `RECEIVED` → `CLASSIFIED` → `PLANNED` → `AWAITING_APPROVAL` → (aprovado) `QUEUED` → `RUNNING` → `VERIFYING` → `COMPLETED`. Aprovação negada ou expirada: `FAILED` com o motivo.
- **P1 de projeto (Fluxo B):** o plano passa por `AWAITING_APPROVAL` uma vez; depois, as tarefas seguem como P1.
- **Em qualquer ponto:** erro vai para `FAILED`; queda do programa deixa `INTERRUPTED`, e a recuperação decide entre retomar, replanejar ou pedir ajuda.

Cada solicitação guarda: ID, data de criação, solicitante, agente responsável, estado, tentativas, última atualização, resultado, evidências, próxima ação e erro.

## Recuperação após desligar
1. Task Scheduler inicia o controlador. 2. Python lê a fila. 3. Acha as interrompidas. 4. Confere registros e arquivos de trabalho. 5. Vê se dá para retomar a sessão do Claude Code. 6. Confere a operação externa antes de repetir. 7. Retoma, replaneja ou pede intervenção. 8. Avisa pelo Telegram.

## Secretary Task Contract (versão 1.0)
Validado por schema (Pydantic). Estado em JSON em `07_SISTEMA_DADOS/`, escrito só pelo Python (arquivo temporário e troca atômica, locks, idempotência).

**Solicitação:**
```json
{
  "protocol_version": "1.0",
  "request_id": "REQ-20261124-0001",
  "parent_id": null,
  "from": "telegram",
  "to": "maestro",
  "task_type": "create_reminder",
  "priority": "normal",
  "status": "received",
  "created_at": "2026-11-24T21:00:00-03:00",
  "payload": {"description": "Cobrar fornecedor", "date": "2026-11-25", "time": "09:00"},
  "context": {"vault_refs": ["01_MEMORIA/PREFERENCIAS.md"], "project_id": null},
  "permissions": {"calendar_write": true, "external_send": false, "file_delete": false},
  "result": null,
  "error": null
}
```

**Resposta:**
```json
{
  "protocol_version": "1.0",
  "request_id": "REQ-20261124-0001",
  "agent": "secretario",
  "status": "completed",
  "completed_at": "2026-11-24T21:01:00-03:00",
  "result": {"message": "Lembrete criado", "external_id": "calendar_event_123", "vault_file": "04_OPERACOES/LEMBRETES/2026-11.md"},
  "evidence": {"verified": true, "verification_method": "calendar_api_confirmation"},
  "next_action": null,
  "error": null
}
```

Campos essenciais: `request_id`, `parent_id` (liga a uma solicitação anterior), `from` e `to`, `task_type`, `payload`, `vault_refs` (contexto), `permissions` (dadas pelo controlador, nunca pelo modelo), `result`, `evidence` e `error`.
