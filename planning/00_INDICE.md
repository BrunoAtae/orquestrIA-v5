---
titulo: Plano OrquestrIA multiusuário — índice
status: em andamento
data: 2026-12-03
---

# Plano OrquestrIA multiusuário — índice

Plano montado em conversa com o dono, etapa por etapa. Cada etapa fechada vira um arquivo.

| # | Etapa | Status |
|---|---|---|
| 1 | [Infraestrutura (onde roda cada coisa)](01_INFRAESTRUTURA.md) | ✅ fechada |
| 2 | [Banco de dados e memória (RAG)](02_BANCO_E_MEMORIA.md) | ✅ fechada |
| 3 | [Login e espaços (aba FAMÍLIA)](03_LOGIN_E_ESPACOS.md) | ✅ fechada |
| 4 | [Secretário](04_SECRETARIO.md) | ✅ fechada |
| 5 | [Maestro](05_MAESTRO.md) | ✅ fechada |
| 6 | [Gateway de IA e custo](06_GATEWAY_E_CUSTO.md) | ✅ fechada |
| 7 | [Logs e Central de Atividades](07_LOGS_E_ATIVIDADES.md) | ✅ fechada |
| 8 | [App (Android e Windows)](08_APP.md) | ✅ fechada |
| 9 | [PC como mãos locais](09_MAOS_LOCAIS.md) | ✅ fechada |
| 10 | [Integrações (Agenda, Gmail, Spotify)](10_INTEGRACOES.md) | ✅ fechada |
| — | [Frentes de código (8 frentes em 4 levas de 2)](11_FRENTES.md) | ✅ ordem aprovada |
| — | [**Plano Mestre** (documento final completo)](PLANO_MESTRE.md) | ✅ |
| — | [Planos de implementação das frentes](frentes/00_LEIA_PRIMEIRO.md) (as 8 frentes escritas: F1, F3, F5, F7 do dono; F2, F4, F6, F8 do parceiro) | 📝 rascunho para revisão |
| 0 | Leva 0: pastas em inglês (server, client, archive) + README — pedido pronto em [11_FRENTES](11_FRENTES.md) | ⏳ fazer em casa |

## Fatos verificados no repositório (03/12/2026)
- Repositório `BrunoAtae/OrquestrIA-v3` está **público**. Nenhuma chave real encontrada no código nem no histórico (só exemplos falsos). Recomendação: tornar privado.
- Testes: **1.338 passando, 3 falhando, 31 pulados** (falhas parecem do ambiente Linux: caminhos do Windows e cofre de senhas). README diz 264 — desatualizado.
- Motor: ~23 mil linhas de Python. App Flutter já existe (`APP/`, com `android/` e `windows/`).
