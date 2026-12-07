---
titulo: F4 App — Tarefa 0 (auditoria do app)
status: entregue
data: 2026-12-04
relacionados: [Plano da F4](F4_APP.md)
---

# F4 App — Auditoria do app atual

Placar de partida: **não rodado aqui** (o ambiente da execução não tem Flutter). Rodar `flutter test` e `flutter analyze` no PC antes de juntar.

## Reaproveitar / adaptar / aposentar depois
| Peça | Arquivo | Decisão |
|---|---|---|
| Login do Supabase (entrar, renovar, guardar sessão) | `lib/nuvem.dart` (`ClienteNuvem`, `Sessao`, `GuardaSessao*`) | **Reaproveitar** (+2 métodos públicos: `passeValido`, `renovarAgora`) |
| Tela de entrar | `lib/celular.dart` (`TelaEntrar`) | **Reaproveitar** |
| Aviso no celular (FCM) | `lib/avisos.dart` | **Reaproveitar**; o token vai para `PUT /v1/dispositivos` no modo nuvem |
| Fonte da porta local (PC) | `lib/porta.dart` (`PortaDoMotor`) | **Continua** no modo de hoje |
| Fonte da caixa da nuvem (celular) | `lib/nuvem.dart` (`FonteNuvem`) | **Aposentar depois**, quando o servidor da F3 estiver de pé |
| Kanban, humor, metas, finanças, personalizar | `lib/kanban.dart`, `humor.dart`, `metas.dart`, `inicio.dart`, `personalizar.dart` | **Continuam** no modo de hoje: não há rota na API v1 para eles |
| Leitura de notificações de banco (Android) | `lib/celular.dart` (`CanalAndroid`) | **Continua** no modo de hoje; decidir se vira rota da F5 |

## Telas sem rota na API v1
Kanban, humor, metas e finanças. Nenhuma frente cria essas rotas hoje (pendência para o dono).
