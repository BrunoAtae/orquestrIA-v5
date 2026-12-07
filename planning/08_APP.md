---
titulo: Etapa 8 — Aplicativo (Android e Windows)
status: fechada
data: 2026-12-04
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 7](07_LOGS_E_ATIVIDADES.md), [Índice](00_INDICE.md)
---

# Etapa 8 — Aplicativo

Base: o app **Flutter** que já existe em `APP/` (com `android/` e `windows/`). Um código só para os dois aparelhos.

## Decisão final

| Aparelho | Formato | Situação |
|---|---|---|
| **Android** | `.apk` instalado direto (grátis) | **Principal.** |
| **Windows** | App instalável `.exe` | Escolhido pelo dono por causa da **customização**. |
| iPhone | — | **Fora do plano.** |
| Web | — | Não agora. |
| Play Store | — | Só na Fase B (pública): taxa única de cadastro + revisão. |

## Regras do app
- O app é **só tela**: mostra, recebe pedidos, pede aprovações, mostra notificações. Fala **apenas** com a API do servidor na nuvem — nunca direto com o banco nem com a IA.
- Toda regra de segurança é conferida no servidor, nunca no app.
- **Notificações push no Android** já existem no código (FCM); passam a sair do servidor na nuvem, não do PC.
- Login pelo Supabase Auth (Etapa 3); mesma conta nos dois aparelhos.
- Telas iniciais: conversa com o Secretário, Central de Atividades (Etapa 7), aprovações do Maestro (Etapa 5), lista/lembretes/contas.

## Windows (.exe)
- **Aviso do Windows (SmartScreen):** sem certificado digital (pago), a 1ª instalação mostra "o Windows protegeu seu computador". Para a família: "Executar assim mesmo". Certificado só na Fase B.
- **Atualização automática:** o app avisa quando há versão nova, para todos ficarem na mesma versão.
- **Customização:** temas e aparência configuráveis (detalhe em etapa futura de personalização). Temas são configurações validadas, nunca código gerado por IA.

## Pendências desta etapa
- [ ] Definir o mecanismo de atualização automática do `.exe` e do `.apk`.
- [ ] Etapa futura: personalização visual (temas, fundo).
