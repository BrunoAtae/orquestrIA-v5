# OrquestrIA v3: resumo completo da arquitetura

> Documento para revisão externa (ChatGPT, Codex ou outra pessoa).
> Estado do código em **29/11/2026**, ramo `jarvis-primeira-leva`, último commit `50f4a23`.
> Os números abaixo foram medidos por script nesse dia, não copiados do README.
> Dados pessoais e nomes reais das empresas foram retirados (viram *Empresa A* e *Empresa B*). Caminhos locais aparecem como `<VAULT>` (pasta de notas) e `<PRIVADA>` (pasta local fora do Google Drive).

---

## 1. Em uma frase

Um **secretário pessoal** que a pessoa usa pelo **Telegram**. A **IA (Claude) só interpreta** o texto. Quem **decide, executa e prova** é um **motor em Python** testado, com uma lista fechada de ações, permissões fixas no código e evidência obrigatória para dizer que algo terminou.

**Lema do projeto:** *A IA interpreta. O Python decide, executa e prova.*

---

## 2. Números de hoje (medidos por script)

| Item | Valor |
|---|---|
| Testes automatizados (pytest) | **639 passando**, 38 arquivos de teste, cerca de 67 s |
| Linhas do motor (`app/` + `main.py`, contagem bruta com linhas em branco) | 13.660 |
| Linhas de teste (contagem bruta) | 6.397 |
| Tipos de ação na lista fechada (`TaskType`) | **34**: 10 P0, 16 P1, 8 P2 |
| Módulos ligados no `CATALOGO` | 15 |
| Agentes do Claude Code (`.claude/agents/`) | 53 (49 deles também em `docs/agentes/`, anonimizados) |

---

## 3. Visão geral: as camadas

```mermaid
flowchart TB
    U["👤 Usuário"]

    subgraph INTERFACE["Interface"]
        TG["Telegram<br/>texto, áudio, botões"]
        PN["Painel local<br/>existe, mas não é usado"]
    end

    subgraph MOTOR["Secretário: motor Python, sem IA"]
        RT["Roteador<br/>comandos e frases fixas"]
        PT["Porta única<br/>Secretário ou Code"]
        OR["Orquestrador<br/>máquina de estados"]
        PM["Permissões P0 P1 P2<br/>+ freio + escada"]
        EX["Executor<br/>executar e verificar"]
        ST["Estado em JSON<br/>gravação atômica"]
        MD["Módulos<br/>15 funções encaixadas"]
    end

    subgraph IA["Camada de IA: claude -p pela assinatura"]
        CV["Conversa<br/>Sonnet, só lê o Vault"]
        CD["Code<br/>Opus, só lê o Vault"]
        HK["Haiku<br/>palpites e tarefas pequenas"]
        MA["Maestro<br/>Opus planeja e revisa"]
    end

    subgraph EXT["Integrações"]
        GG["Google Agenda e Gmail<br/>OAuth PKCE"]
        WH["Whisper local<br/>voz para texto"]
        PC["Windows<br/>arquivos, jogos, cache"]
    end

    VA[("Vault Markdown<br/>memória + estado")]

    U --> TG --> RT
    RT --> PT --> CV
    PT --> CD
    CV -- "até 3 comandos" --> RT
    CD -- "/maestro" --> RT
    RT -- "novo pedido" --> OR
    OR --> PM
    OR --> EX --> MD
    MD --> GG
    MD --> PC
    MD --> MA
    MD --> HK
    TG --> WH
    OR --> ST --> VA
    CV -. "lê" .-> VA
    CD -. "lê" .-> VA
```

| Camada | Papel | Onde no código |
|---|---|---|
| Interface | Recebe mensagem, áudio e clique; mostra aprovações e avisos | `app/telegram/` |
| Motor (Secretário) | Roteia, valida, aplica permissões, enfileira, executa, verifica, grava | `app/core/`, `app/workers/`, `app/motor.py` |
| Módulos | Cada função do sistema é uma "ficha" encaixada no motor | `app/modulos/` |
| IA | Interpreta texto livre, planeja, revisa, faz trabalho local limitado | `app/agents/` |
| Integrações | Google, voz, PC | `app/integrations/`, `app/voz/`, `app/workers/` |
| Vault | Memória legível (Markdown) e estado dos pedidos (JSON, só o Python escreve) | `<VAULT>/07_SISTEMA_DADOS/` |

---

## 4. O caminho de uma mensagem do Telegram

Este é o fluxo real hoje (`app/telegram/handlers.py`, função `tratar`, e `app/core/router.py`, função `decidir`).

```mermaid
flowchart TD
    A["Chega uma mensagem no Telegram"] --> B{"É do dono?<br/>ID numérico pareado"}
    B -- "não" --> B1["Ignora e registra"]
    B -- "sim" --> C{"É mensagem<br/>encaminhada?"}
    C -- "sim" --> C1["Quarentena: vira encaminhada_ler P0<br/>Haiku sem ferramenta só resume"]
    C -- "não" --> D{"É áudio?"}
    D -- "sim" --> D1["Whisper transcreve no PC<br/>responde: Entendi ..."]
    D1 --> E
    D -- "não" --> E["Roteador.decidir"]

    E --> F{"Começa com barra?"}
    F -- "sim" --> F1["Comando da lista fechada<br/>do núcleo ou de um módulo"]
    F -- "não" --> G{"Palavra-atalho?<br/>hoje, status, ajuda..."}
    G -- "sim" --> F1
    G -- "não" --> H{"Frase fixa de módulo?<br/>regra sem IA"}
    H -- "sim" --> F1
    H -- "não" --> I["Conversar: texto livre"]

    F1 --> J{"Tipo de decisão"}
    J -- "Responder" --> J1["Responde texto"]
    J -- "Consultar" --> J2["Lê o estado e responde"]
    J -- "NovoPedido" --> K["Cria pedido REQ-AAAAMMDD-NNNN<br/>vai para o Orquestrador"]

    I --> P["Porta única"]
    P -- "Secretário" --> S["Conversa Sonnet com memória<br/>só lê o Vault"]
    P -- "Code" --> X["Code Opus<br/>só lê o Vault"]
    S --> R["Resposta + até 3 comandos com barra"]
    X --> R2["Resposta direta, ou /maestro se precisar mexer em arquivo"]
    R --> E2["Cada comando passa de novo<br/>pelo Roteador.decidir"]
    R2 --> E2
    E2 --> K2["Pedido com origem telegram_ia<br/>sugerido pela IA"]
```

Pontos importantes:
- **A IA nunca executa nada direto.** A conversa devolve *texto de comando* (ex.: `/lembrete 25/11 9h pagar conta`). Esse texto passa pelo **mesmo roteador** que um comando digitado. O que não está na lista fechada é recusado.
- Pedido de um tipo cujo módulo está desligado responde *"Essa função não está ligada neste PC. Nada foi feito."* e não vira pedido.
- A mesma entrada vira o mesmo pedido (chave de idempotência), então mensagem repetida não duplica.

---

## 5. A porta única: Secretário ou Code?

Arquivo: `app/core/porta.py`. Decide para onde vai o texto livre.

```mermaid
flowchart TD
    A["Texto livre"] --> B{"Começa com<br/>code: ou secretário: ?"}
    B -- "sim" --> Z["Vai direto para o escolhido"]
    B -- "não" --> C{"Esse jeito de pedir<br/>já foi aprendido?<br/>2 primeiras palavras"}
    C -- "sim" --> Y["Vai sozinho + botão<br/>Era para o outro"]
    C -- "não" --> D{"Palpite do Haiku<br/>certeza maior ou igual a 80?"}
    D -- "sim" --> Y
    D -- "não" --> E["Pergunta com botões:<br/>Secretário ou Code?"]
    E --> F["Anota a escolha"]
    F --> G{"3 escolhas iguais<br/>para o mesmo jeito?"}
    G -- "sim" --> H["Aprende: da próxima vez vai sozinho"]
    Y -- "usuário corrige" --> I["Correção pesa 2"]
```

- **Secretário** = conversa com Sonnet, voltada a operação (agenda, lista, e-mail...).
- **Code** = conversa com Opus, voltada a raciocínio e trabalho grande. Só lê; quando o pedido precisa criar ou mudar arquivos, devolve `/maestro ...` (plano + aprovação).
- O aprendido fica em `<VAULT>/07_SISTEMA_DADOS/triagem.json`. `/triagem` mostra; `/triagem esquecer <palavras>` desfaz.

---

## 6. Ciclo de vida de um pedido (máquina de estados)

Desenhado a partir da tabela `_TRANSICOES` em `app/core/contracts.py`. Qualquer transição fora dela lança `TransicaoInvalida`.

```mermaid
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> CLASSIFIED: o Python dá as permissões do tipo
    CLASSIFIED --> RUNNING: P0
    CLASSIFIED --> QUEUED: P1, ou P2 liberado
    CLASSIFIED --> PLANNED: P2 que precisa de OK
    PLANNED --> AWAITING_APPROVAL
    AWAITING_APPROVAL --> QUEUED: aprovado
    QUEUED --> RUNNING
    RUNNING --> VERIFYING
    RUNNING --> COMPLETED: P0
    VERIFYING --> COMPLETED: evidência verificada
    INTERRUPTED --> QUEUED: retoma
    INTERRUPTED --> PLANNED: replaneja
    INTERRUPTED --> AWAITING_APPROVAL: pede ajuda
    COMPLETED --> [*]
    FAILED --> [*]
```

Regras extras:
- De qualquer estado não terminal: erro → `FAILED`; queda do programa → `INTERRUPTED`.
- `COMPLETED` exige `evidence.verified = true`. `FAILED` exige um erro descrito.
- O pedido é **imutável** (Pydantic `frozen=True`, `extra="forbid"`): cada transição gera uma cópia nova com uma linha a mais no histórico (`de`, `para`, `quando`, `motivo`).
- Cada pedido é um JSON em `<VAULT>/07_SISTEMA_DADOS/requests/`, gravado de forma atômica.

---

## 7. Permissões: a regra REAL de hoje

> ⚠️ **Atenção, revisor:** o README diz que todo P2 pede aprovação. **O código hoje não funciona assim.** Por decisão do usuário (26/11/2026), `p2_autoaprovado = True`: o P2 segue sozinho, **exceto** nos casos do "freio". O fluxo abaixo foi desenhado a partir de `Orquestrador.passo` (`app/core/orchestrator.py`) e `motivo_do_freio` (`app/core/permissions.py`).

```mermaid
flowchart TD
    A["Pedido RECEIVED"] --> B{"Tipo tem regra<br/>na tabela REGRAS?"}
    B -- "não" --> F1["FAILED: sem regra, nada roda"]
    B -- "sim" --> C{"Nível do tipo"}
    C -- "P0 leitura" --> P0["Executa já"]
    C -- "P1 operação" --> P1["Fila, executa, mostra o que fez"]
    C -- "P2 restrito" --> D{"p2_autoaprovado?<br/>hoje: sim"}
    D -- "não" --> E{"Escada de autonomia<br/>nível 1?"}
    E -- "sim" --> P1
    E -- "não" --> AP["Pede ✅/❌ no Telegram"]
    D -- "sim" --> G{"Freio tem motivo?"}
    G -- "não" --> P1
    G -- "sim" --> H{"Escada nível 1<br/>e origem do dono?"}
    H -- "sim" --> P1
    H -- "não" --> AP
    AP --> I{"Resposta"}
    I -- "aprovado, mesmo conteúdo, no prazo" --> P1
    I -- "negado, vencido em 7 dias<br/>ou conteúdo mudou" --> F2["FAILED com o motivo"]
```

### Os casos do freio (sempre pedem OK, mesmo com P2 automático)

Trecho de `app/core/permissions.py`, `motivo_do_freio`, resumido:

```python
if tipo is APAGAR_CONFIRMAR:   -> sempre pede OK (itens que não batem com o pedido)
if tipo is PROGRAMAR_APLICAR:  -> sempre pede OK (muda o código do próprio motor)
if origem not in ORIGENS_DO_DONO: -> pede OK ("não foi digitado por você")
if tipo is EMAIL_ENVIAR e destinatário não é do próprio dono: -> pede OK
if tipo is ROTINA_REAL:        -> pede OK (envia ou sobe arquivos para fora)
if tipo is AUTONOMIA_SUBIR:    -> pede OK (decisão do dono)
senão: segue no automático
```

E a definição de "origem do dono":

```python
ORIGENS_DO_DONO = {"telegram", "cli"} | {"telegram_ia"}
# "telegram_ia" = comando que a IA da conversa sugeriu a partir de uma mensagem do dono
```

O chat do painel (`painel`) fica **fora** dessa lista, então todo P2 vindo do painel pede OK.

### Tabela de tipos por nível (lida do código)

| Nível | Qtde | Tipos |
|---|---|---|
| 🟢 P0 Leitura | 10 | `test_read`, `agenda_ler`, `autonomia_baixar`, `lista_ver`, `email_ler`, `resumo_dia`, `pesquisar`, `memoria_ler`, `documento_ler`, `encaminhada_ler` |
| 🟡 P1 Operação | 16 | `test_echo`, `claude_local`, `maestro_planejar`, `email_rascunho`, `lista_adicionar`, `lista_concluir`, `lista_reabrir`, `lista_adiar`, `rotina_ensaio`, `memoria_anotar`, `abrir_jogo`, `limpar_cache`, `programar`, `create_reminder`, `lista_repetir`, `lista_parar` |
| 🔴 P2 Restrito | 8 | `test_approval`, `maestro_executar`, `autonomia_subir`, `pc_executar`, `apagar_confirmar`, `programar_aplicar`, `email_enviar`, `rotina_real` |

Regras da aprovação (`app/core/permissions.py`, classe `Aprovacoes`):
- vale para **um** pedido e para o **hash do conteúdo** (tipo + dados);
- **vence em 7 dias** (`aprovacao_validade_horas = 168`);
- a decisão é gravada uma vez: clique repetido não executa de novo.

---

## 8. Escada de autonomia

Arquivo: `app/core/autonomia.py`. O sistema pode ganhar autonomia, mas **nunca sobe sozinho**.

```mermaid
flowchart LR
    N0["Nível 0<br/>pergunta sempre"] --> S{"5 aprovações seguidas<br/>sem recusa?"}
    S -- "não" --> N0
    S -- "sim" --> P["Cria pedido P2<br/>autonomia_subir"]
    P -- "dono aprova" --> N1["Nível 1<br/>faz e avisa"]
    P -- "recusa ou vence" --> N0
    N1 -- "execução autônoma falhou" --> N0
    N1 -- "/autonomia baixar" --> N0
```

- Contagem por chave (no e-mail, por destinatário). Uma recusa zera.
- Hoje só sobem o e-mail e o tipo de teste.
- Pagar, apagar algo importante e mexer em credenciais nunca entram na escada.

---

## 9. O motor por dentro: o que roda ao mesmo tempo

Arquivo: `app/motor.py`, funções `montar` e `rodar`.

```mermaid
flowchart TB
    W["Windows inicia"] --> TS["Tarefa agendada SecretarioV3<br/>1 min após o login"]
    TS --> SV["Supervisor<br/>religa se cair: 5 s até 5 min"]
    SV --> M["Motor: main.py rodar"]
    M --> LK["Trava de instância do Windows<br/>impede 2 cópias"]
    LK --> RC["Recuperação na partida<br/>RUNNING e VERIFYING viram INTERRUPTED"]
    RC --> L["Laço principal a cada 2 s"]

    subgraph LINHAS["Linhas de execução paralelas"]
        T1["Telegram<br/>long polling"]
        T2["Fila da Conversa<br/>Sonnet"]
        T3["Fila do Code<br/>Opus, separada"]
        T4["Chat do painel"]
        T5["Retrato do painel<br/>a cada 10 s"]
    end
    M --> LINHAS

    L --> L1["Orquestrador.ciclo<br/>avança pedidos e roda 1 da fila"]
    L --> L2["Agendador<br/>horários dos módulos e rotinas"]
    L --> L3["Rodada dos módulos<br/>ex.: vigia de e-mail e agenda"]
    L --> L4["Sinal de vida a cada 60 s<br/>system_status.json"]
    L --> L5["Backup diário do Vault<br/>guarda 14"]
    L --> L6["Arquivamento a cada 7 dias"]
    L --> L7{"Arquivo PARAR<br/>ou RELIGAR?"}
    L7 -- "RELIGAR" --> SV
```

Códigos de saída: `0` ok · `1` erro · `2` configuração inválida · `3` outra cópia rodando · `4` pedido de religar (o supervisor religa na hora).

---

## 10. Recuperação depois de uma queda

Arquivo: `app/workers/recovery.py` e `app/core/idempotency.py`.

```mermaid
flowchart TD
    A["Motor religa"] --> B["Pedidos em RUNNING ou VERIFYING<br/>viram INTERRUPTED"]
    B --> C{"Para cada interrompido"}
    C -- "efeito externo incerto<br/>ex.: e-mail pode ter saído" --> H["Pede ajuda no Telegram:<br/>não sei se terminou. Refaço?"]
    C -- "já caiu 3 vezes" --> H
    C -- "caso normal" --> Q["Volta para a fila"]
    Q --> D["Diário de efeitos pula<br/>o que já foi feito"]
    D --> OK["Concluído com efeito feito 1 vez só"]
```

Prova automática: `tests/test_linha_de_chegada.py` mata o processo no meio de um pedido e confere que, ao religar, o efeito acontece uma única vez. Desligar a proteção contra repetição faz 3 testes falharem (sabotagem controlada).

---

## 11. Módulos: como cada função se encaixa

Desde 29/11/2026 **toda função é um módulo**. O núcleo, sem módulos, só tem: `/status`, `/pedidos`, `/ajuda`, `/teste`, `/autonomia`, `/novaconversa`, aprovação, freio, escada, conversa, porta, agendador, porteiro e quarentena.

```mermaid
flowchart LR
    subgraph FICHA["Ficha do módulo em app/modulos/x.py"]
        T["tipos<br/>nome e se a resposta é curta"]
        C["comandos<br/>comando, linha do /ajuda, palavras"]
        TA["tarefas<br/>executar + verificar"]
        HO["horarios opcional"]
        FR["frases opcional"]
        AJ["ajustar opcional"]
        RO["rodada opcional"]
    end

    CAT["CATALOGO<br/>app/modulos/__init__.py<br/>lista escrita à mão"]
    FICHA --> CAT

    CAT --> RT["Roteador<br/>comandos, atalhos, frases, ajustes"]
    CAT --> EX["Executor<br/>tarefas por tipo"]
    CAT --> AG["Agendador<br/>cria pedidos no horário"]
    CAT --> LP["Laço do motor<br/>rodada a cada volta"]

    TY["TaskType em contracts.py"] -.-> T
    RG["REGRAS em permissions.py"] -.-> T
```

Os 15 módulos ligados, na ordem do `/ajuda`:

| # | Módulo | O que faz | Nível |
|---|---|---|---|
| 1 | Claude local | `/claude`: trabalho numa pasta só da tarefa, sem Bash e sem rede | P1 |
| 2 | Maestro | `/maestro`: Opus planeja, dono aprova, Haiku executa, Opus revisa | P1 → P2 |
| 3 | Agenda | Ler a agenda e criar lembrete | P0 / P1 |
| 4 | Lista do dia | `/hoje`, `/lista`, `/fiz`, `/adiar`, itens que se repetem | P0 / P1 |
| 5 | E-mail | Ler e triar, rascunho, enviar | P0 / P1 / P2 |
| 6 | Rotinas | Rotinas agendadas: ensaio (P1) ou de verdade (P2). Hoje todas desligadas | P1 / P2 |
| 7 | Resumo da manhã | Agenda + lista + e-mails, às 05:00 | P0 |
| 8 | Pesquisa | Claude só com busca e leitura web, responde com fontes | P0 |
| 9 | Memória | "guarda que ..." grava um fato no Vault; recusa senha | P0 / P1 |
| 10 | Mãos no PC | `/pc`: Claude com Bash no PC, vigiado pelo porteiro | P2 |
| 11 | Leitor | `/ler`: lê arquivo de terceiros em quarentena | P0 |
| 12 | Programar | `/programar`: o sistema muda o próprio código numa cópia isolada | P1 → P2 |
| 13 | Jogos | `/jogo`: abre um jogo pelo launcher e aperta "Jogar" | P1 |
| 14 | Limpeza | Limpa temporários do Windows toda semana | P1 |
| 15 | Vigia | Avisa sozinho e-mail importante e compromisso 30 min antes | só lê e avisa |

O teste `tests/test_modulos.py` recusa: tipo sem tarefa, sem nível ou sem nome; comando ou palavra repetidos; horário de tipo que não é do módulo.

---

## 12. Fluxo B: projeto grande com o Maestro

Arquivo: `app/workers/tarefas_maestro.py`.

```mermaid
flowchart TD
    A["/maestro monte um controle de estoque"] --> B["maestro_planejar P1"]
    B --> C["Opus lê os índices do Vault<br/>e abre só o necessário"]
    C --> D["Opus devolve um Plano<br/>tarefas + arquivo esperado + critério"]
    D --> E["Python valida o plano<br/>cria maestro_executar P2"]
    E --> F{"Dono aprova?<br/>aprovação presa ao hash do plano"}
    F -- "não, venceu ou plano mudou" --> X["FAILED"]
    F -- "sim" --> G["Cada tarefa vira um pedido claude_local<br/>com chave de idempotência"]
    G --> H["Haiku executa numa pasta só da tarefa<br/>sem Bash, sem rede"]
    H --> I["Python lê do disco o arquivo entregue"]
    I --> J["Opus revisa o conteúdo REAL<br/>não o que o Haiku disse"]
    J --> K{"Todos concluídos<br/>e revisão aprovada?"}
    K -- "não" --> X
    K -- "sim" --> L["Vault: projeto, decisões, pendências"]
    L --> M["COMPLETED + relatório no Telegram"]
```

---

## 13. Segurança no "mãos no PC" e na leitura de conteúdo de terceiros

### 13.1 Modo PC: porteiro e apagador

Arquivos: `app/core/porteiro.py`, `app/agents/claude_cli.py` (`BLOQUEIOS_PC`), `app/workers/apagador.py`.

```mermaid
flowchart TD
    A["/pc organiza meus downloads"] --> B["pc_executar P2<br/>automático quando o dono digita"]
    B --> C["Claude Sonnet com Bash e arquivos<br/>internet barrada só por lista de comandos"]
    C --> D{"Antes de CADA ferramenta:<br/>Porteiro"}
    D --> E["Abre o comando por dentro<br/>powershell -Command, cmd /c, python -c"]
    E --> F{"Bate em bloqueio fixo?<br/>apagar, formatar, desligar, registro,<br/>rede, .env, pasta privada, estado"}
    F -- "sim" --> G["Barrado + registro em jsonl"]
    F -- "não" --> H["Ferramenta roda"]
    D -- "erro no porteiro" --> G
    C --> I["Claude NÃO apaga:<br/>só lista o que apagar"]
    I --> J{"Quarentena: o dono<br/>citou essa pasta?"}
    J -- "sim e bate com o critério" --> K["Apagador do Python<br/>manda para a Lixeira<br/>ou desinstala pelo winget"]
    J -- "não bate com o critério" --> L["apagar_confirmar P2<br/>sempre pede ✅"]
    K --> M["Recusa o protegido:<br/>raiz do disco, Windows, Vault, motor..."]
    K --> N["Aviso 🗑️ no Telegram<br/>+ janela na tela"]
    H --> O["Python confere os arquivos<br/>que o Claude diz ter criado"]
```

Regra: sem o porteiro, o modo PC não roda. Se cair no meio, pede ajuda em vez de refazer.

### 13.2 Quarentena: conteúdo de terceiros é dado, não ordem

Arquivo: `app/core/quarentena.py`.

| Entrada de terceiros | O que acontece |
|---|---|
| Mensagem **encaminhada** no Telegram | Nunca passa pelo roteador. Vira `encaminhada_ler` (P0): Haiku **sem ferramenta nenhuma** só resume |
| Arquivo de terceiros | `/ler`: cópia isolada, Claude só com a ferramenta de ler |
| E-mails | Triagem pelo Haiku sem ferramentas; o texto é só dado |
| Lista de itens a apagar que não bate com o pedido do dono | Vira `apagar_confirmar`, que **sempre** pede OK |

---

## 14. `/programar`: o sistema mudando o próprio código

Arquivo: `app/workers/tarefa_programar.py`.

```mermaid
flowchart TD
    A["/programar muda tal coisa"] --> B["programar P1"]
    B --> C["git worktree isolado<br/>em pasta privada, sem .claude/"]
    C --> D["Claude Sonnet muda o código"]
    D --> E["Python roda os testes"]
    E -- "falhou" --> F{"Ainda tem chance?<br/>até 2 correções"}
    F -- "sim" --> D
    F -- "não" --> X["FAILED"]
    E -- "passou" --> G["Commit no ramo maestro/pedido"]
    G --> H["programar_aplicar P2<br/>SEMPRE pede ✅"]
    H --> I["Junta o ramo e testa de novo"]
    I -- "falhou" --> J["Desfaz"]
    I -- "passou" --> K["Grava arquivo RELIGAR<br/>motor sai com código 4"]
    K --> L["Supervisor religa com o código novo"]
    H -. "pasta principal com mudança não salva" .-> R["Recusa"]
```

---

## 15. Hierarquia de agentes (Claude Code)

```mermaid
flowchart TD
    M["Maestro Opus<br/>interpreta, planeja, delega, revisa"]
    M --> CA["Chefe Empresa A Opus<br/>distribuição de laticínios"]
    M --> CB["Chefe Empresa B Opus<br/>papelaria e kits"]
    M --> GN["Generalistas Sonnet<br/>analista, construtor, lotes, revisor QA"]
    CA --> FA["15 especialistas Sonnet<br/>fiscal, caixa, margem, auditoria...<br/>+ advogado do diabo + tradutor"]
    CB --> FB["29 especialistas Sonnet<br/>finanças, preço, marca, marketplaces...<br/>+ advogado do diabo + alinhador"]
    GN --> OP["3 operários Haiku<br/>dados, documentos, pesquisa"]
    FA --> OP
    FB --> OP
```

| Papel | Modelo | Faz | Não faz |
|---|---|---|---|
| Maestro | Opus | Interpreta, planeja, delega, revisa | Não declara concluído sem evidência |
| Chefes | Opus | Escolhem o mínimo de especialistas e integram | Não montam arquivo final |
| Especialistas | Sonnet | Conhecimento de domínio | Não chamam outros especialistas |
| Operários | Haiku | Uma tarefa pequena e conferível | Não fazem julgamento |
| Secretário | Python | Fila, estado, permissões, verificação | Não entende texto livre sozinho |

Triagem N0 a N3 antes de agir: N0 responde direto; N1 usa de 1 a 3 ajudantes; N2 e N3 mostram um plano e esperam o OK. Todo especialista devolve `STATUS`, `CONCLUSÃO`, `CONFIANÇA` e uma linha obrigatória `DESCONFIO DE`.

---

## 16. Onde fica cada dado

```mermaid
flowchart LR
    subgraph DRIVE["Google Drive: Vault"]
        V0["00_SISTEMA<br/>regras, permissões, fluxos"]
        V1["01_MEMORIA<br/>preferências, como eu falo, aprendido"]
        V2["02_PROJETOS<br/>RESUMO_ATUAL, DECISOES, PENDENCIAS"]
        V4["04_OPERACOES<br/>registro legível das ações externas"]
        V7["07_SISTEMA_DADOS<br/>JSON do estado: só o Python escreve"]
        V9["09_ARQUIVO<br/>backups do Vault"]
    end
    subgraph LOCAL["Pasta privada fora do Drive"]
        L1[".env, venv, travas, logs"]
        L2["sessões da conversa e do Code"]
        L3["pastas de trabalho das tarefas"]
        L4["rotinas e arquivos de cliente"]
    end
    subgraph COFRE["Cofre do Windows: keyring"]
        K1["tokens do Telegram e do Google"]
    end
```

Por que assim: o estado no Vault fica legível e com backup; trava e segredo ficam fora do Drive (sincronizar trava daria leitura atrasada; segredo nunca entra no Vault). `main.py anomalias` aponta cópias de conflito do Drive no estado.

**Memória progressiva:** o Maestro lê em camadas, como índice de livro: nível 0 (`00_SISTEMA/CLAUDE.md` e `INDEX.md`) → nível 1 (índices de memória e projetos) → nível 2 (só as notas apontadas) → nível 3 (histórico, só se a tarefa pedir).

---

## 17. Contrato de tarefas (Secretary Task Contract 1.0)

Cada pedido é um JSON validado por Pydantic (`app/core/contracts.py`):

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
  "payload": { "description": "Cobrar fornecedor", "date": "2026-11-25", "time": "09:00" },
  "context": { "vault_refs": ["01_MEMORIA/PREFERENCIAS.md"], "project_id": null },
  "permissions": { "calendar_write": true, "external_send": false, "file_delete": false },
  "result": null,
  "evidence": null,
  "error": null
}
```

- `permissions` começa tudo negado e só muda uma vez, ao classificar, pelo código (nunca pelo modelo).
- `vault_refs` só aceita caminho relativo dentro do Vault.
- `status` precisa bater com a última linha do histórico.

---

## 18. Segurança: ameaça e defesa

| Ameaça | Defesa |
|---|---|
| Estranho mandando comandos | Dono único pareado pelo ID numérico do Telegram |
| Modelo inventando ação | Lista fechada de tipos; Pydantic recusa o resto |
| Modelo dando permissão a si mesmo | Permissão vem só da tabela `REGRAS` |
| Prompt injection em e-mail, arquivo ou mensagem encaminhada | Quarentena: conteúdo é dado; freio para P2 que não veio do dono |
| Claude saindo da pasta | `claude -p` com ferramentas limitadas, pasta da tarefa, `--permission-mode dontAsk`, sem MCP nem hooks do usuário, tempo máximo |
| Custo de API inesperado | `ANTHROPIC_API_KEY` e `ANTHROPIC_AUTH_TOKEN` retiradas do processo filho: uso pela assinatura |
| Vazamento de segredo | Cofre do Windows, `.env` fora do Drive, logger que mascara segredos, config recusa segredo |
| Clique duplo | Aprovação presa ao hash; diário de efeitos por passo |
| Duas cópias rodando | Trava de instância do Windows |

---

## 19. Onde o README e o código divergem

Útil para quem for revisar: o README público ficou para trás em alguns pontos.

| Ponto | README diz | Código hoje |
|---|---|---|
| Testes | 264 | **639** |
| Linhas do motor | 7.085 | **13.660** (bruta) |
| Tabela de tipos | Não tem `pc_executar`, `apagar_confirmar`, `programar_aplicar` e outros | 34 tipos (10 P0, 16 P1, 8 P2) |
| Regra do P2 | Sempre pede aprovação | **P2 automático com freio** (`p2_autoaprovado = True`), ver seção 7 |
| Texto livre | Vai para o Haiku tradutor | Vai para a **porta única** → conversa Sonnet ou Code Opus; Haiku só como reserva quando a conversa está desligada |
| Estados | Não mostra `INTERRUPTED → PLANNED` | A transição existe em `_TRANSICOES` |
| Módulos | Não fala de módulos | Toda função é módulo desde 29/11/2026 |
| `LEIA-ME.md` da raiz | Diz "Fases 1 e 2 concluídas, Telegram não existe" | As 8 fases estão construídas e a v3 roda sozinha |

---

## 20. Perguntas abertas para o revisor

São fatos e dúvidas, não bugs confirmados. Opiniões externas são bem-vindas.

1. **`telegram_ia` conta como origem do dono.** O comando que a IA da conversa sugere a partir de uma mensagem do dono passa pelo freio como se o dono tivesse digitado. A conversa só lê o Vault, e mensagens encaminhadas ficam em quarentena. Mesmo assim: se algum conteúdo de terceiros chegar à conversa (ex.: uma nota do Vault que copiou um e-mail), dá para a IA sugerir um P2 que passe sem OK? O risco é aceitável dado o freio para e-mail externo, rotina real, apagar e programar?
2. **Porteiro do modo PC (pendência P-42).** O porteiro abre `powershell -Command`, `cmd /c` e `python -c` por dentro, mas sobra um buraco conhecido: um script escrito em arquivo e depois executado. Há um jeito simples de fechar isso sem matar a utilidade do modo PC?
3. **Estado em JSON dentro do Google Drive.** Gravação atômica + detector de cópias de conflito. É robusto o bastante, ou valeria mover o estado para fora do Drive e só espelhar no Vault?
4. **Painel.** Existe no código (servidor local, retrato a cada 10 s, chat), mas o dono registrou em 29/11/2026 que não usa. Vale desligar por padrão para reduzir superfície e linhas de execução?
5. **Duas conversas com memória (Sonnet e Opus) + palpite do Haiku na porta.** O desenho de rota com aprendizado por "2 primeiras palavras" é bom, ou há uma forma mais simples?
6. **Tamanho.** O motor dobrou de tamanho em poucos dias (7 mil → 13,6 mil linhas). Há partes que parecem complexidade sem necessidade comprovada?

---

## 21. Mapa rápido de arquivos

```text
OrquestrIA-v3/
├── CLAUDE.md, README.md, LEIA-ME.md
├── .claude/agents/            53 agentes (Maestro, chefes, especialistas, operários)
├── docs/                      README de agentes anonimizados, regras do Vault, este resumo
├── scripts/                   backup e validação do Vault, conectar Google e Telegram,
│                              início automático, ícone na bandeja, navegador
└── SECRETARIO_ENGINE/
    ├── main.py                linha de comando: rodar, supervisor, diagnostico, status, aprovar...
    ├── config.toml            configuração local (chaves conhecidas; segredo é recusado)
    ├── app/
    │   ├── motor.py           monta as peças e roda o laço
    │   ├── supervisor.py      religa se cair
    │   ├── config.py          padrões e validação da configuração
    │   ├── core/              contrato, estado, permissões, orquestrador, roteador,
    │   │                      porta, autonomia, idempotência, porteiro, quarentena
    │   ├── modulos/           15 fichas + CATALOGO
    │   ├── workers/           fila, executor, recuperação, agendador, tarefas, apagador
    │   ├── agents/            claude -p, conversa, Maestro, Haiku
    │   ├── telegram/          bot, handlers, botões, avisos
    │   ├── integrations/      Google OAuth, Agenda, Gmail
    │   ├── painel/            painel local (não usado)
    │   └── lista/ rotinas/ voz/ memory/ utils/
    └── tests/                 639 testes, com Telegram e serviços falsos
```
