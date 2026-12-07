---
titulo: F1 Corpo — Tarefa 0 (auditoria, só leitura)
status: aprovada pelo dono em 04/12/2026 (os 3 ajustes foram feitos na F1)
data: 2026-12-04
relacionados: [Plano da F1](F1_CORPO.md), [Leia primeiro](00_LEIA_PRIMEIRO.md)
---

# F1 Corpo — Auditoria do estado atual

Feita só lendo o código (nenhum arquivo do motor foi alterado), no ramo de trabalho da sessão, antes da Leva 0.

## Placar de testes de partida (rodado em 04/12/2026, Linux)

**1.338 passando, 3 falhando, 31 pulados** (25,9 s). Igual ao anotado no Plano Mestre.
As 3 falhas são de ambiente: `test_apagador.py::test_protegidos` (caminhos do Windows) e 2 de `test_hoje_organizado.py` (sem cofre de senhas no Linux: `NoKeyringError`). Este é o placar que nenhuma tarefa da F1 pode piorar.

## Preservar / adaptar / substituir

| Peça | Arquivo | Decisão | Por quê |
|---|---|---|---|
| Contratos (`TaskRequest`, `Status`, transições, prova obrigatória) | `app/core/contracts.py` | **Preservar** + 2 campos opcionais (`Context.dono`, `Context.espaco`) | É o coração da segurança; os campos opcionais mantêm todo JSON antigo válido. |
| Níveis P0/P1/P2 e freio | `app/core/permissions.py` (`REGRAS`, `motivo_do_freio`) | **Preservar** sem mudança | Não muda de significado (regra 11 do Plano Mestre). |
| Aprovações | `permissions.py`, classe `Aprovacoes` | **Adaptar**: nova `AprovacoesSupabase` com os mesmos 4 métodos | Hoje usa "o primeiro arquivo criado vence" (`criar_exclusivo`) para tratar clique repetido. No banco: `insert … on conflict do nothing` e depois ler a linha. É o mesmo efeito. |
| Estado dos pedidos | `app/core/state_manager.py` (`Estado`) | **Manter** (PC) + **substituir na nuvem** por `EstadoSupabase` | A "gravação desatualizada" vira a coluna `versao`. Arquivar vira a marca `arquivado`. |
| Número do pedido | `Estado._proxima_sequencia` (varre arquivos) | **Substituir na nuvem** pela função SQL `novo_request_id` | Varrer arquivos não funciona em banco; o contador atômico evita número repetido. |
| Idempotência | `app/core/idempotency.py` (`Idempotencia`) | **Adaptar** (`IdempotenciaSupabase`) | A "reserva abandonada há 60 s" hoje usa a data do arquivo; no banco, a coluna `reservado_em`. |
| Diário de efeitos | `idempotency.py` (`DiarioDeEfeitos`) | **Adaptar** (`DiarioSupabase`) | Hoje lê e regrava o JSON inteiro a cada passo; no banco, uma linha por passo. |
| Fila | `app/workers/queue.py` | **Adaptar** (1 linha) | Passa a chamar `estado.proximo_da_fila()`; na nuvem, a função SQL com `skip locked`. |
| Recuperação | `app/workers/recovery.py` | **Preservar** | Só usa `listar`/`salvar`, que existem nos dois armazéns. Ver o risco 2 abaixo. |
| Executor e orquestrador | `app/workers/executor.py:83`, `app/core/orchestrator.py:148` | **Adaptar** (1 linha cada) | Criam `DiarioDeEfeitos(self.estado.pasta_efeitos, …)` direto; passam a usar `self.estado.diario(…)`. |
| Montagem do motor | `app/motor.py:91-92` | **Adaptar** (usar `montar_armazem`) | |

**Continua em arquivo nesta frente:** a porta local (`app/api/porta.py:186`), o painel (`app/painel/servidor.py:192`), o diagnóstico (`app/diagnostico.py:31`), o agendador (`agendador.json`), os vínculos do Telegram e todos os módulos (lista, compras, metas…). Tudo isso é do PC. Os módulos são da F5.

## Três achados que mudam o plano (decisão do dono)

### 1. O laço do motor lê **todos** os pedidos a cada 2 segundos
`Orquestrador.ciclo()` (`orchestrator.py:172`) chama `estado.listar()` sem filtro e pula os terminados. Logo depois, `queue.proximo` lista de novo. Em arquivo isso é barato. No Supabase, seriam 2 consultas grandes a cada 2 s (`intervalo_ciclo_s = 2.0`), crescendo com o histórico de todos os usuários.
**Proposta:** na Tarefa 7, `ciclo()` e `tem_trabalho_automatico()` passam a chamar `listar(NAO_TERMINAIS)`. O resultado é o mesmo (os terminados já eram pulados), e o filtro vai para o banco. É uma mudança de 2 linhas em `orchestrator.py`, que já é exceção autorizada no plano.

### 2. A recuperação na partida derrubaria o trabalho de outro servidor
`Recuperacao.na_partida()` marca como INTERROMPIDO **todo** pedido "em execução" quando o motor liga. Com um só motor, está certo. Se o Railway subir **2 cópias** do servidor (ou uma cópia nova antes da velha morrer, numa atualização), a nova interromperia o trabalho da velha.
**Proposta:** (a) a F3 fixa **1 réplica** no `railway.json` e documenta. (b) A F1 grava em cada pedido "em execução" o `executando_por` (id do processo) e `vivo_em`. Na partida, só interrompe o que estiver parado há mais de 2 minutos. Acrescenta 1 tarefa pequena à F1 (entre a 4 e a 5).

### 3. O agendador do motor depende de uma pasta
`motor.py:139` sempre cria o `Agendador`, que grava `agendador.json` na pasta do estado (`estado.raiz`). O `EstadoSupabase` não tem pasta, e o disco do Railway se apaga a cada publicação.
**Proposta:** com `estado_backend = "supabase"`, o motor **não** cria o Agendador. Os horários na nuvem nascem na F5 (rodada de avisos, já no plano dela). A F1 só faz o motor não quebrar nesse modo e testa isso.

## O que fazer agora

Se o dono der o OK para os três ajustes acima, a F1 segue para a Tarefa 1. Nesse caso, atualizo o `F1_CORPO.md` com:
- o filtro `NAO_TERMINAIS` na Tarefa 7;
- uma nova tarefa "4b: dono da execução e vida";
- o modo sem agendador na Tarefa 7.

E aviso a F3 (1 réplica).
