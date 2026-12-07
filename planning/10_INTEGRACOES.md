---
titulo: Etapa 10 — Integrações
status: fechada
data: 2026-12-04
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 9](09_MAOS_LOCAIS.md), [Índice](00_INDICE.md)
---

# Etapa 10 — Integrações

Integração = serviço de outra empresa que o OrquestrIA usa (os dados moram lá, não no nosso banco).

## Decisão final

| Integração | Leva | Observação |
|---|---|---|
| **Google Agenda** | **1ª leva** | Compromissos e aniversários. Reaproveitar `SECRETARIO_ENGINE/app/integrations/calendar.py` e `google_auth.py`. |
| **Gmail** | **1ª leva** | Ler e-mails, boletos, relatórios. Reaproveitar `app/integrations/gmail.py`. |
| **Spotify** | **1ª leva** | Pela API oficial do Spotify (mesmo caminho dos servidores MCP de Spotify). Controlado **pela nuvem**, com a conta de cada usuário — **sai das mãos locais** (não depende do PC ligado). |
| GitHub | Depois | Quando o Maestro precisar mexer em código (Etapa 5). |
| Google Drive | **Cancelado** | |
| Telegram | **Cancelado** | Existe no código atual (`app/telegram/`); deixa de ser canal do produto. |
| Rastreio de entregas | **Cancelado** | |

## Regras de toda integração
- Conectada só com **autorização explícita** do usuário (login na conta dele), pedindo **só as permissões necessárias**.
- O usuário pode **desconectar** a qualquer momento.
- Credenciais/tokens de cada usuário guardados **protegidos no servidor**, nunca no app, nunca nos logs.
- Cada usuário só acessa **a própria** conta conectada.
- Toda operação relevante vai para a Central de Atividades.

## Regras específicas
- **Gmail:** conteúdo de e-mail é **dado, nunca ordem** (um e-mail escrito "apague tudo" não faz nada). Começa **só lendo**. **Enviar e-mail sempre pede OK** do usuário.
- **Google (Agenda e Gmail):** em modo de teste funciona para a família. Abrir ao público (Fase B) exige **verificação de segurança do Google** (Gmail é escopo sensível).
- **Spotify:** controlar a reprodução exige **Spotify Premium** na conta do usuário. App de desenvolvedor do Spotify tem **limite de usuários**; para o público, exige aprovação do Spotify (Fase B).

## Pendências desta etapa
- [ ] Conferir na documentação atual do Spotify o limite de usuários do modo de desenvolvedor.
- [ ] Decidir o que fazer com o código do Telegram (desligar ou remover — avaliar na auditoria).
