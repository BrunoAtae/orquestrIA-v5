# Auditoria Etapa 1: resposta à revisão do Codex

> Data: 29/11/2026. Ramo `jarvis-primeira-leva`, commit `50f4a23`.
> **Nenhum código foi alterado.** Tudo abaixo foi conferido no código e, quando possível, provado por script.
> Classificação: **CONFIRMADO** (visto e reproduzido), **PARCIAL** (o risco existe, mas é menor do que o descrito), **FALSO POSITIVO** (o código já cobre), **NÃO VERIFICADO** (ficou para a próxima etapa).

---

## 1. Resumo em 5 linhas

1. **CONFIRMADO, crítico:** um `/pc` sugerido pela IA da conversa roda sem pedir OK, e o modo PC consegue ler o cofre de senhas do Windows e abrir conexão de rede. Juntas, essas duas coisas formam uma cadeia possível de vazamento de segredo.
2. **FALSO POSITIVO com ressalva:** o plano do Maestro pede OK, mas só porque o pedido nasce com origem `maestro`. Não existe uma regra explícita para isso, e nenhum teste cobre o caso com o P2 automático ligado.
3. **FALSO POSITIVO:** o hash da aprovação cobre o tipo e o conteúdo inteiro do pedido, inclusive o plano completo do Maestro.
4. **CONFIRMADO, lacuna de teste:** os testes rodam por padrão com `p2_autoaprovado = False`, e o PC real roda com `True`. A maior parte dos testes de aprovação prova um modo diferente do que está ligado.
5. **CONFIRMADO, documento:** o meu resumo dizia que o modo PC roda "sem internet". Isso é falso: o bloqueio de rede é só por texto (lista de comandos), não do sistema operacional.

---

## 2. Tabela de achados

| # | Achado | Arquivo e função | O que o código faz | Como foi provado | Teste que existe | Teste que falta | Classificação |
|---|---|---|---|---|---|---|---|
| A1 | IA sugere `/pc` e ele roda sem OK | `app/core/permissions.py` `motivo_do_freio`; `ORIGENS_DO_DONO` inclui `telegram_ia`; `app/motor.py:142` aceita todos os comandos do roteador na conversa | `pc_executar` vindo de `telegram_ia` devolve "segue sem OK" | Script: `motivo_do_freio(pc_executar, origem=telegram_ia)` → `None` | `test_jarvis_parte2.py::test_pc_pedido_por_outra_origem_pede_ok` (só origem `maestro`); `test_maestro_unico.py` (só `painel_ia`) | `/pc` vindo de `telegram_ia` com P2 automático | **CONFIRMADO** |
| A2 | O modo PC lê o cofre do Windows | `app/core/porteiro.py` (não conhece `keyring` nem `cmdkey`); `BLOQUEIOS_PC` em `app/agents/claude_cli.py` bloqueia `~/.orquestria` e `.env`, mas não o cofre | O agente roda como o mesmo usuário do Windows, e o cofre fica aberto para ele | Porteiro alimentado com `python -c "import keyring; ...get_password(...)"` → **PASSA**; `cmdkey /list` → **PASSA** | Nenhum | Porteiro barrando acesso ao cofre | **CONFIRMADO** (o porteiro deixa passar; não rodei a leitura de verdade) |
| A3 | "Sem internet" é só filtro de texto | `porteiro.py` `REDE` e `CODIGO_REDE` | Bloqueia `curl`, `certutil`, `urllib`, `requests`, `socket`...; não bloqueia `ftplib`, `smtplib` e outros | `python -c "import ftplib"` → **PASSA**; `certutil -urlcache` → BARRA | Testes do porteiro para os casos conhecidos | Bloqueio de rede pelo sistema (firewall por programa) ou lista ampliada | **CONFIRMADO** |
| A4 | Persistência pelo modo PC | `porteiro.py` `SISTEMA` | `schtasks /create` e `git config --global core.hooksPath` **PASSAM** | Porteiro alimentado com os dois comandos | Nenhum | Barrar criação de tarefa agendada, serviço e item de inicialização | **CONFIRMADO** |
| A5 | Código ofuscado passa | `porteiro.py` `CODIGO_OCULTO` | `getattr(__builtins__, 'ev'+'al')` **PASSA** | Porteiro alimentado com o comando | — | — | **CONFIRMADO**, já anotado no próprio porteiro e na P-42 |
| A6 | Aprovação do Maestro | `app/workers/tarefas_maestro.py:52` cria `maestro_executar` com `origem="maestro"` | Origem fora de `ORIGENS_DO_DONO`, então o freio pede OK | Script: `maestro_executar` com origem `maestro` → pede OK; **com origem `telegram` → segue sem OK** | `test_maestro.py` roda com P2 automático **desligado** | `maestro_executar` sempre pede OK com P2 automático ligado | **FALSO POSITIVO hoje, frágil**: a proteção depende da origem, não de uma regra |
| A7 | Hash da aprovação | `permissions.py` `hash_conteudo` | sha256 de `task_type` + `payload` inteiro; vale para o `request_id` e a rodada; vence em 7 dias | Leitura do código | `test_permissions.py` (conteúdo alterado não executa) | — | **FALSO POSITIVO** |
| A8 | Testes num modo diferente do real | `tests/conftest.py:31` `p2_autoaprovado: False` | O padrão real (`app/config.py`) é `True` | Leitura | 4 testes ligam o modo automático por conta própria | Rodar os testes de permissão nos dois modos | **CONFIRMADO** |
| A9 | Clique de quem não é o dono | `app/telegram/handlers.py` `tratar` | Mensagens **e** cliques conferem `dono.autorizado(user_id)` | Leitura | Testes de pareamento | — | **FALSO POSITIVO** |
| A10 | Conteúdo de terceiros chegando à conversa | `conversa.py` lê o Vault; encaminhadas e `/ler` ficam em quarentena | Uma nota do Vault com trecho copiado de e-mail chega à conversa como texto normal | Leitura | Testes de quarentena para encaminhada e `/ler` | Teste com nota do Vault "envenenada" | **PARCIAL**: o caminho existe; a chance depende do que se grava no Vault |
| A11 | Estado no Drive | `state_manager.py` + `gravar_atomico` + trava única por máquina | Um escritor por PC; o Drive só sincroniza | Leitura | `test_state*`, recuperação | Simulação de conflito do Drive | **NÃO VERIFICADO** a fundo (risco baixo com 1 PC só) |
| A12 | Efeito externo incerto | `recovery.py` + diário de efeitos | Efeito incerto pede ajuda em vez de refazer | Leitura do README e do LEIA-ME | `test_linha_de_chegada.py` | Falha "depois de o Gmail aceitar e antes de gravar" | **NÃO VERIFICADO** nesta etapa |

---

## 3. A cadeia que mais preocupa (A1 + A2 + A3)

```mermaid
flowchart TD
    A["Texto de terceiros chega à conversa<br/>ex.: nota do Vault com e-mail copiado"] --> B["IA da conversa sugere<br/>/pc ... em comandos"]
    B --> C["Pedido nasce com origem telegram_ia"]
    C --> D{"Freio"}
    D -- "telegram_ia conta como dono<br/>pc_executar não é caso do freio" --> E["Roda SEM OK"]
    E --> F["Agente do PC: Bash como o seu usuário"]
    F --> G["Porteiro deixa passar:<br/>keyring, cmdkey, ftplib, schtasks"]
    G --> H["Risco: ler token e mandar para fora,<br/>ou deixar algo programado no Windows"]
```

**Ressalva honesta:** cada passo depende de o modelo cooperar com a instrução plantada, e o Claude costuma resistir a isso. Mas o projeto promete que **o Python decide**, e nesse caminho quem segura é só o bom senso do modelo.

---

## 4. Correções propostas (ainda não feitas)

Da menor para a maior. Cada uma vem com teste de regressão.

| # | Correção | Tamanho | Fecha |
|---|---|---|---|
| C1 | `pc_executar` vindo de `telegram_ia` ou `painel_ia` **sempre pede OK**. O `/pc` digitado por você continua automático | 3 linhas em `motivo_do_freio` + 1 teste | A1 |
| C2 | `maestro_executar` **sempre pede OK**, como `programar_aplicar`, em vez de depender da origem | 2 linhas + 1 teste | A6 |
| C3 | Porteiro barra o cofre (`keyring`, `win32cred`, `cmdkey`, `vaultcmd`), a persistência (`schtasks`, `sc create`, `New-ScheduledTask`, pasta Inicializar, `git config --global`) e mais módulos de rede (`ftplib`, `smtplib`, `telnetlib`, `ssl`, `paramiko`) | Listas no porteiro + testes | A2, A3, A4 (parte) |
| C4 | Testes de permissão rodando também com `p2_autoaprovado = True` | Só testes | A8 |
| C5 | Bloquear a rede do agente do PC pelo **firewall do Windows**, e não só por texto | Médio; mexe em configuração do sistema (P2, precisa do seu OK) | A3 de verdade |
| C6 | Rodar o modo PC numa **conta Windows separada**, sem acesso ao seu cofre | Grande; muda a forma de uso | A2 de verdade |

Sugestão: fazer **C1 + C2 + C3 + C4** juntas (pequenas, sem mudar o uso do dia a dia) e decidir C5 e C6 depois.

**Atualização 29/11/2026: C1, C2, C3 e C4 FEITAS**, com aprovação do dono.
- C1 e C2: `app/core/permissions.py` (`ORIGENS_IA` e duas regras novas em `motivo_do_freio`).
- C3: `app/core/porteiro.py` (grupos `PERSISTIR` e `COFRE`, rede ampliada, `git config --global/--system`, pasta Inicializar e chave Run do registro).
- C4: `tests/test_auditoria_etapa1.py` (26 testes, nos dois modos do P2) e 30 casos novos em `tests/test_porteiro.py`.
- Prova: sem a correção, os testes novos falham nos casos do problema; com a correção, a suíte inteira passa.
- Dois testes antigos que esperavam o comportamento antigo foram atualizados (`test_porta_unica.py` e `test_maestro_unico.py`).
- C5 e C6 continuam abertas para decisão.

---

## 5. Sobre a revisão do Codex

- **Acertou em cheio:** `telegram_ia` herdando confiança (A1), "porteiro é filtro de texto, não isolamento" (A2 a A5), pergunta sobre o acesso a segredos (A2) e a falta de teste do Maestro com o P2 automático (A6).
- **Não se confirmou:** o hash da aprovação (A7) e o clique de estranho (A9) já estão cobertos.
- **Ficou para depois** (P1 e P2 dele): estados terminais separados, contrato de evidência por tipo, Drive, utilidade dos 53 agentes, porta e painel. Nada disso é urgente perto do item 3.
- **Correção no meu resumo:** "modo PC sem internet" estava errado. O certo é "bloqueio de internet por lista de comandos".

---

## 6. Decisões que são do dono

1. Aceita que `/pc` **sugerido pela IA** passe a pedir ✅ (o `/pc` que você digita continua automático)?
2. Aceita que o plano do Maestro **sempre** peça ✅?
3. Quer o bloqueio de rede pelo firewall do Windows (C5) ou fica só com a lista de texto?
4. Conta Windows separada para o modo PC (C6): agora, depois ou nunca?
