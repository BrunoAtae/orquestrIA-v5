---
id: documentacao-tecnica
tipo: guia
status: ativo
atualizado: 2026-12-06
relacionados: [README](../README.md)
---

# OrquestrIA v3 · Documentação técnica

> A vitrine do projeto está no [README](../README.md). Aqui fica o detalhe: princípios, arquitetura, os seis
> processos, gateway de IA, memória, contrato de tarefas, segurança, estrutura, testes, histórico e pendências.

## 📑 Sumário

1. [Princípios de projeto](#-princípios-de-projeto)
2. [Arquitetura](#-arquitetura)
3. [O que o app faz hoje](#-o-que-o-app-faz-hoje)
4. [Processo 1 · Pedido simples (Secretário)](#-processo-1--pedido-simples-secretário)
5. [Processo 2 · Trabalho grande (Maestro em equipe)](#-processo-2--trabalho-grande-maestro-em-equipe)
6. [Processo 3 · Ciclo de vida de um pedido](#-processo-3--ciclo-de-vida-de-um-pedido)
7. [Processo 4 · Permissões P0, P1 e P2](#-processo-4--permissões-p0-p1-e-p2)
8. [Processo 5 · Escada de autonomia](#-processo-5--escada-de-autonomia)
9. [Processo 6 · Recuperação após queda](#-processo-6--recuperação-após-queda)
10. [Gateway de IA e custo](#-gateway-de-ia-e-custo)
11. [Memória](#-memória)
12. [O contrato de tarefas (Secretary Task Contract 1.0)](#-o-contrato-de-tarefas-secretary-task-contract-10)
13. [Segurança](#-segurança)
14. [Estrutura do repositório](#-estrutura-do-repositório)
15. [Como rodar](#-como-rodar)
16. [Testes](#-testes)
17. [Histórico e fases](#-histórico-e-fases)
18. [O que falta](#-o-que-falta)

---

## 🧭 Princípios de projeto

| # | Princípio | Como o código garante |
|---|---|---|
| 1 | **A IA é só a tradutora** | O modelo devolve uma ação de uma **lista fechada** (`TaskType`). Qualquer coisa fora dela é recusada pelo Pydantic |
| 2 | **Permissão é do código, nunca do modelo** | `app/core/permissions.py` dá o nível por tipo. Permissão declarada pelo modelo é ignorada |
| 3 | **Nada é concluído sem evidência** | O contrato recusa `completed` sem `evidence.verified = true` e `failed` sem erro descrito |
| 4 | **Nada roda duas vezes** | Chave de idempotência por pedido e **diário de efeitos** por passo |
| 5 | **Nada se perde** | Estado no banco (Supabase) com recuperação automática na partida |
| 6 | **Nada é inventado** | O que falta vira pendência escrita; números só saem de script (o Maestro calcula com pandas) |
| 7 | **Cada um só vê o que é seu** | Toda tabela tem `dono`; o Supabase aplica *row level security* (`dono = auth.uid()`) |
| 8 | **Conteúdo é dado, não ordem** | Texto de e-mail, arquivo ou mensagem nunca vira instrução (`app/core/quarentena.py`) |

---

## 🏗 Arquitetura

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','fontSize':'14px','lineColor':'#64748b'}}}%%
flowchart TD
    subgraph AP["📱 Aparelhos (só tela)"]
        AND["App Android (.apk)"]:::app
        WIN["App Windows (.exe)<br/>também é as 'mãos locais'"]:::app
    end
    subgraph RW["☁️ Railway: servidor Python, 24 h (main.py nuvem)"]
        API["API v1 (FastAPI)<br/>confere o login"]:::py
        SEC["Secretário"]:::py
        MAE["Maestro em equipe"]:::py
        MOT["Motor: permissões, aprovação,<br/>fila, execução, prova, recuperação"]:::py
        GW["Gateway de IA: escolhe o modelo,<br/>conta o custo, aplica cota e trava"]:::py
    end
    subgraph SB["🗄 Supabase"]
        DB["Banco + login + arquivos<br/>memória com RAG (pgvector)"]:::db
    end
    IA["🧠 Claude<br/>(assinatura do dono ou API)"]:::ia
    INT["🔌 Google Agenda · Gmail · Spotify<br/>(conta de cada usuário)"]:::int
    FCM["🔔 Aviso push (Firebase)"]:::int

    AND --> API
    WIN --> API
    API --> SEC --> MOT
    SEC -- "passa o difícil" --> MAE --> MOT
    SEC --> GW
    MAE --> GW --> IA
    MOT --> DB
    API --> DB
    MOT --> INT
    MOT --> FCM --> AND
    MOT -. "trabalho no PC" .-> WIN

    classDef app fill:#fce7f3,stroke:#db2777,stroke-width:2px,color:#831843
    classDef py fill:#e0f2fe,stroke:#0284c7,stroke-width:1.5px,color:#0c4a6e
    classDef db fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef ia fill:#ede9fe,stroke:#7c3aed,stroke-width:1.5px,color:#3b0764
    classDef int fill:#fef3c7,stroke:#d97706,stroke-width:1.5px,color:#78350f
```

| Peça | Onde | Faz | Nunca faz | Código |
|---|---|---|---|---|
| **App** | Celular e PC | Mostra, recebe pedidos, pede aprovação, notifica | Regras de segurança; falar direto com a IA | `APP/` (Flutter) |
| **API** | Railway | Porta de entrada; confere o login do Supabase | — | `SECRETARIO_ENGINE/app/api/` |
| **Secretário** | Railway | Conversa e resolve o dia a dia | Dar permissão a si mesmo | `app/secretario/`, `app/modulos/` |
| **Maestro** | Railway | Planeja, executa em paralelo e revisa trabalhos grandes | Começar sem o OK do usuário | `app/maestro/` |
| **Motor** | Railway | Permissões, fila, execução, verificação, recuperação | Entender texto livre sozinho | `app/core/`, `app/workers/` |
| **Gateway** | Railway | Única porta para a IA; custo, cota e trava anti-abuso | Guardar o texto do pedido ou a chave | `app/gateway/` |
| **Banco** | Supabase | Pedidos, conversas, logs, memória, aparelhos, segredos cifrados | — | `SECRETARIO_ENGINE/nuvem/*.sql` |
| **Mãos locais** | App Windows | Executa no PC do usuário o que só dá para fazer lá | Agir sem a chave geral ligada no painel do admin | `APP/lib/v1/maos_locais.dart`, `app/api/maos_nuvem.py` |

**Modo PC (legado).** Antes da nuvem, o motor rodava no PC do dono, com o Telegram como interface e o Vault do
Obsidian como memória. Esse modo ainda existe no código (`main.py supervisor`, `app/telegram/`), mas o Telegram foi
**cancelado** no plano multiusuário. O destino desse código é uma pendência (ver [O que falta](#-o-que-falta)).

---

## 📱 O que o app faz hoje

Telas e rotas conferidas no código em 05/12/2026 (`APP/lib/`, `SECRETARIO_ENGINE/app/api/`).

| Área | O que dá para fazer | Rota da API |
|---|---|---|
| **Conversa** | Falar com o Secretário em texto livre (ele chama o Maestro quando precisa) | `GET/POST /conversa` |
| **Tarefas** | Kanban (a fazer, em espera, feito), arrastando o cartão | `GET /tarefas`, `POST /tarefas/{id}/mover` |
| **Agenda** (só no PC) | Semana ou mês com o Google Agenda, as tarefas com hora e os prazos das metas juntos; "Novo compromisso" marca no Google (com alarme) e nas tarefas | `GET /agenda`, `POST /agenda` (porta do motor do PC) |
| **Meu dia** | Humor (1 a 5, com médias de 7 e 30 dias) e metas com progresso e prazo | `/humor`, `/metas` |
| **Casa e dinheiro** | Lista de compras, contas, finanças, aniversários, lembretes, notas | `/compras`, `/contas`, `/financas`, `/aniversarios`, `/lembretes`, `/notas` |
| **Aprovações** | Aprovar ou recusar o que é P2, vendo o custo em % da cota | `POST /pedidos/{id}/aprovar` e `/recusar` |
| **Central de Atividades** | Tudo o que foi feito, em linguagem simples, com "ver detalhes" | `GET /atividades` |
| **Entregas do Maestro** | Baixar os arquivos que o Maestro produziu | `GET /pedidos/{id}/entregas` |
| **Conexões** | Ligar e desligar a própria conta do Google (Agenda, Gmail) e do Spotify | `/{provedor}/conectar`, `DELETE /{provedor}` |
| **Música** | "Toca X" acha música, banda, playlist ou podcast (até com nome escrito errado); cartão "Tocando agora" | `GET /spotify/agora`, `POST /spotify/tecla` |
| **Avisos** | Push no Android e preferências de aviso | `/dispositivos`, `/preferencias/avisos` |
| **PC como mãos locais** | O app Windows recebe trabalhos da nuvem e executa naquele PC | `/pcs/...` |
| **Versão nova** | O app consulta a última Release do GitHub uma vez por dia e avisa | — |

No Windows, com a janela a partir de 1000 px, o app abre na "área de trabalho" (visual em `APP/lib/visual/`);
abaixo disso, e no celular, usa o layout em abas.

---

## ⚡ Processo 1 · Pedido simples (Secretário)

Exemplo: *"Me lembre de pagar a conta amanhã às 9h."* Operação simples **não chama o Maestro**.

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','actorBkg':'#e0f2fe','actorBorder':'#0284c7','actorTextColor':'#0c4a6e','signalColor':'#475569','noteBkgColor':'#fef3c7','noteBorderColor':'#d97706','activationBkgColor':'#ede9fe'}}}%%
sequenceDiagram
    autonumber
    actor U as 👤 Usuário
    participant APP as 📱 App
    participant API as ☁️ API (Railway)
    participant PY as ⚙️ Motor (Python)
    participant GW as 🧠 Gateway → Haiku
    participant AG as 📅 Google Agenda
    participant DB as 🗄 Supabase

    U->>APP: "me lembre de pagar a conta amanhã às 9h"
    APP->>API: POST /conversa (com o login)
    API->>PY: cria o pedido, com o dono
    PY->>GW: traduza para uma ação da lista fechada
    GW-->>PY: create_reminder {data, hora, texto}
    Note over PY: A IA só traduziu.<br/>Daqui em diante, só código.
    PY->>PY: valida o contrato e confere a permissão (P1)
    PY->>AG: cria o evento (conta do próprio usuário)
    AG-->>PY: event_id
    PY->>AG: confere que o evento existe
    PY->>DB: grava estado, atividade e prova
    PY-->>APP: ✅ "Lembrete criado" (com a prova)
```

Palavras e comandos exatos (por exemplo, "hoje") **dispensam o modelo**: o roteador traduz direto.

---

## 🏛 Processo 2 · Trabalho grande (Maestro em equipe)

Exemplo: *"Analise esta planilha de vendas e monte um relatório."* O plano é aprovado **uma vez**; depois, a equipe
trabalha sozinha (`app/maestro/equipe.py`).

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','fontSize':'14px','lineColor':'#64748b'}}}%%
flowchart TD
    A(["👤 Pedido grande no app"]):::user
    B["🧠 Planejador divide em até 8 partes<br/>texto · cálculo · site · PC"]:::ia
    C["⚙️ Python valida o plano e estima o custo<br/>em % da cota (com versão simples mais barata)"]:::py
    D{"👤 Aprova o plano<br/>no app?"}:::gate
    X(["❌ FAILED<br/>motivo registrado"]):::fail
    E["🧠 Executores em paralelo<br/>(cálculos feitos pelo Python, com pandas)"]:::ia
    F["⚙️ Python grava os arquivos numa área isolada<br/>cada parte vira um passo do diário de efeitos"]:::py
    G["🧠 Revisor confere o conteúdo real<br/>contra o critério de aceite de cada parte"]:::ia
    H(["✅ Entrega no app<br/>arquivos para baixar"]):::ok

    A --> B --> C --> D
    D -- "não / venceu / conteúdo mudou" --> X
    D -- "sim" --> E --> F --> G
    G -- "reprovado na 1ª vez:<br/>devolve com o motivo" --> E
    G -- "reprovado de novo" --> X
    G -- "aprovado" --> H

    classDef user fill:#fce7f3,stroke:#db2777,stroke-width:2px,color:#831843
    classDef py fill:#e0f2fe,stroke:#0284c7,stroke-width:1.5px,color:#0c4a6e
    classDef ia fill:#ede9fe,stroke:#7c3aed,stroke-width:1.5px,color:#3b0764
    classDef gate fill:#fff7ed,stroke:#ea580c,stroke-width:2px,color:#7c2d12
    classDef ok fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef fail fill:#fee2e2,stroke:#dc2626,stroke-width:2px,color:#7f1d1d
```

Detalhes que tornam o fluxo seguro:
- A aprovação fica presa ao **hash do plano exato**. Se o plano mudar, a aprovação deixa de valer.
- **Números nunca de cabeça:** a parte "cálculo" é feita pelo Python sobre o CSV do usuário; o texto só pode usar
  números da tabela calculada (`app/maestro/calculos.py` confere números fora da tabela).
- Se o servidor cair no meio, o diário de efeitos garante que o que ficou pronto **não é refeito nem perdido**.

---

## 🔄 Processo 3 · Ciclo de vida de um pedido

Todo pedido é uma máquina de estados. Só as transições abaixo são aceitas (`app/core/contracts.py`); qualquer outra lança `TransicaoInvalida`.

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','primaryColor':'#e0f2fe','primaryBorderColor':'#0284c7','primaryTextColor':'#0c4a6e','lineColor':'#64748b'}}}%%
stateDiagram-v2
    [*] --> RECEIVED
    RECEIVED --> CLASSIFIED: o Python dá as permissões
    CLASSIFIED --> RUNNING: P0 · leitura
    CLASSIFIED --> QUEUED: P1 · operação autorizada
    CLASSIFIED --> PLANNED: P2 · restrito
    PLANNED --> AWAITING_APPROVAL
    AWAITING_APPROVAL --> QUEUED: aprovado
    QUEUED --> RUNNING
    RUNNING --> VERIFYING
    RUNNING --> COMPLETED: P0
    VERIFYING --> COMPLETED: evidência verificada
    INTERRUPTED --> QUEUED: retoma
    INTERRUPTED --> AWAITING_APPROVAL: pede ajuda
    COMPLETED --> [*]
    FAILED --> [*]

    note right of INTERRUPTED
        Qualquer estado não terminal
        vai para INTERRUPTED se o programa cair
        e para FAILED se houver erro.
    end note

    classDef ok fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef bad fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef wait fill:#fff7ed,stroke:#ea580c,color:#7c2d12
    class COMPLETED ok
    class FAILED bad
    class INTERRUPTED bad
    class AWAITING_APPROVAL wait
```

| Caminho | Sequência |
|---|---|
| **P0** leitura | `RECEIVED → CLASSIFIED → RUNNING → COMPLETED` |
| **P1** operação | `RECEIVED → CLASSIFIED → QUEUED → RUNNING → VERIFYING → COMPLETED` |
| **P2** restrito | `RECEIVED → CLASSIFIED → PLANNED → AWAITING_APPROVAL → QUEUED → RUNNING → VERIFYING → COMPLETED` |
| Negado ou vencido | `AWAITING_APPROVAL → FAILED` (com o motivo) |

O pedido é **imutável**: cada transição gera uma cópia nova, com uma linha a mais no histórico (`de`, `para`, `quando`, `motivo`).

---

## 🔐 Processo 4 · Permissões P0, P1 e P2

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','fontSize':'14px','lineColor':'#64748b'}}}%%
flowchart TD
    A["Pedido classificado<br/>tipo da lista fechada"]:::py --> B{"Nível do tipo<br/>na tabela REGRAS"}:::gate
    B -- "sem regra" --> Z(["❌ FAILED<br/>nada roda sem regra"]):::fail
    B -- "P0 · leitura" --> C["Executa já<br/><i>agenda, /hoje, /status</i>"]:::p0
    B -- "P1 · operação" --> D["Fila → executa → mostra o que fez<br/><i>lembrete, tarefa, rascunho, lista</i>"]:::p1
    B -- "P2 · restrito" --> E{"Escada de autonomia<br/>permite?"}:::gate
    E -- "sim (já aprovado N vezes)" --> D
    E -- "não" --> F["Pede aprovação no app<br/><i>enviar e-mail, rotina real, executar plano</i>"]:::p2
    F --> G{"Resposta"}:::gate
    G -- "aprovado, mesmo conteúdo, dentro do prazo" --> D
    G -- "negado · venceu · conteúdo mudou" --> Z
    C --> OK(["✅ COMPLETED com evidência"]):::ok
    D --> OK

    classDef py fill:#e0f2fe,stroke:#0284c7,stroke-width:1.5px,color:#0c4a6e
    classDef gate fill:#fff7ed,stroke:#ea580c,stroke-width:2px,color:#7c2d12
    classDef p0 fill:#dcfce7,stroke:#16a34a,stroke-width:1.5px,color:#14532d
    classDef p1 fill:#fef9c3,stroke:#ca8a04,stroke-width:1.5px,color:#713f12
    classDef p2 fill:#fee2e2,stroke:#dc2626,stroke-width:1.5px,color:#7f1d1d
    classDef ok fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef fail fill:#fee2e2,stroke:#dc2626,stroke-width:2px,color:#7f1d1d
```

| Nível | Regra | Tipos de ação no código |
|---|---|---|
| 🟢 **P0 Leitura** | Livre | `agenda_ler`, `lista_ver`, `autonomia_baixar`, `test_read` |
| 🟡 **P1 Operação autorizada** | Faz, mostra o que fez e oferece Desfazer quando é reversível | `create_reminder`, `email_rascunho`, `lista_*`, `claude_local`, `maestro_planejar`, `rotina_ensaio` |
| 🔴 **P2 Restrito** | Só com aprovação ligada ao `request_id`, ao conteúdo exato e a um prazo | `email_enviar`, `rotina_real`, `maestro_executar`, `autonomia_subir` |

Regras da aprovação (`app/core/permissions.py`):
- vale para **um** pedido e para o **hash do conteúdo** (tipo + payload);
- **expira em 7 dias**;
- a decisão é gravada uma vez só: **clique repetido não executa de novo**.

---

## 🪜 Processo 5 · Escada de autonomia

O sistema pode ganhar autonomia aos poucos, **mas nunca sobe sozinho**.

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','fontSize':'14px','lineColor':'#64748b'}}}%%
flowchart LR
    N0["Nível 0<br/><b>pergunta sempre</b>"]:::n0
    S{"N aprovações<br/>seguidas, sem recusa?"}:::gate
    P["Cria um pedido P2:<br/><i>posso fazer sem perguntar?</i>"]:::p2
    N1["Nível 1<br/><b>faz e avisa</b>"]:::n1

    N0 --> S
    S -- "sim" --> P
    S -- "não" --> N0
    P -- "usuário aprova" --> N1
    P -- "recusa ou vence" --> N0
    N1 -- "execução autônoma falhou" --> N0
    N1 -- "/autonomia baixar" --> N0

    classDef n0 fill:#e0f2fe,stroke:#0284c7,stroke-width:2px,color:#0c4a6e
    classDef n1 fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef gate fill:#fff7ed,stroke:#ea580c,stroke-width:2px,color:#7c2d12
    classDef p2 fill:#fee2e2,stroke:#dc2626,stroke-width:1.5px,color:#7f1d1d
```

- A contagem é **por chave**: no e-mail, por destinatário. Um destinatário novo sempre pergunta.
- Uma recusa zera a contagem. Uma falha autônoma devolve ao nível 0.
- Enviar dinheiro, apagar algo importante e mexer em credenciais **nunca** entram na escada.

---

## 🛟 Processo 6 · Recuperação após queda

Se o programa cair no meio de um pedido, ele retoma sem repetir efeitos (`app/workers/recovery.py`). O diagrama mostra o modo PC (Windows + supervisor). **Na nuvem** a ideia é a mesma, mas quem religa o processo é o Railway, e o estado está no Supabase (`app/servidor_nuvem.py`).

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','fontSize':'14px','lineColor':'#64748b'}}}%%
flowchart TD
    A(["💻 Windows inicia"]):::start --> B["Tarefa agendada liga o <b>supervisor</b>"]:::py
    B --> C["Supervisor liga o motor<br/>trava contra 2 cópias"]:::py
    C --> D["Pedidos em RUNNING ou VERIFYING<br/>viram <b>INTERRUPTED</b>"]:::py
    D --> E{"Para cada pedido interrompido"}:::gate
    E -- "efeito externo incerto" --> F["Pede ajuda no app<br/><i>não sei se terminou. Refaço?</i>"]:::p2
    E -- "caiu 3 vezes" --> F
    E -- "caso normal" --> G["Volta para a fila (QUEUED)"]:::py
    G --> H["Diário de efeitos pula<br/>o que já foi feito"]:::py
    H --> I(["✅ Concluído, efeito feito 1 vez só"]):::ok
    F --> J["📱 Resumo do que ficou pela metade"]:::user
    C -. "motor caiu" .-> K["Supervisor religa com espera crescente<br/>5 s até 5 min"]:::py
    K -.-> C

    classDef start fill:#f1f5f9,stroke:#475569,stroke-width:2px,color:#0f172a
    classDef py fill:#e0f2fe,stroke:#0284c7,stroke-width:1.5px,color:#0c4a6e
    classDef gate fill:#fff7ed,stroke:#ea580c,stroke-width:2px,color:#7c2d12
    classDef p2 fill:#fee2e2,stroke:#dc2626,stroke-width:1.5px,color:#7f1d1d
    classDef ok fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef user fill:#fce7f3,stroke:#db2777,stroke-width:2px,color:#831843
```

Teste real desta linha de chegada: o pedido `REQ-20261125-0001` foi iniciado pela tarefa do Windows, o processo foi **morto à força** no meio, e ao religar o pedido foi retomado e concluído com o efeito feito **uma única vez**. O mesmo cenário roda automaticamente em `tests/test_linha_de_chegada.py`.

---

## 💰 Gateway de IA e custo

A **única porta** por onde o sistema fala com a IA (`app/gateway/`). Secretário e Maestro nunca chamam o Claude direto.

| Regra | Como funciona |
|---|---|
| **Quem paga** | O admin (`ORQUESTRIA_ADMIN_ID`) usa a **assinatura** do Claude Code. Os outros usuários usam a **API paga**, que nasce **desligada**. A assinatura nunca atende outra pessoa. |
| **Custo de cada chamada** | Conta em micro-dólares inteiros pela tabela de preços oficial. Modelo sem preço na tabela: a chamada não sai. |
| **Cota do Maestro** | Mensal, por usuário; o usuário só vê **porcentagem**. Esgotou: oferece versão mais simples ou esperar o mês seguinte. |
| **Secretário** | Sem cota visível, com uma **trava invisível** por minuto e por dia contra robô e uso anormal. |
| **Alerta ao dono** | Uma vez por mês, quando o gasto do Secretário de todos passa do limite. |
| **Privacidade** | Nunca anota nem loga o texto do pedido, a resposta ou a chave da API. |

Detalhes em [`SECRETARIO_ENGINE/app/gateway/LEIA-ME.md`](../SECRETARIO_ENGINE/app/gateway/LEIA-ME.md) e na
[Etapa 6 do plano](../planning/06_GATEWAY_E_CUSTO.md).

---

## 🧠 Memória

| Onde | O que guarda | Situação |
|---|---|---|
| **Supabase + pgvector** (`nuvem/015_memoria.sql`, `app/memory/rag/`) | Memória de cada usuário com busca híbrida (texto + significado), **isolada por dono**; preferências; importador do Vault antigo | Construída (F8). Só liga com a variável `ORQUESTRIA_MEMORIA=ligada`; embeddings sem placa de vídeo (`fastembed`) |
| **Vault do Obsidian** (`modelo_biblioteca/`, `docs/vault/`) | Memória do modo PC (regras, projetos, histórico) | Legado. Importar ou não para a memória nova é pendência do dono |

---

## 📜 O contrato de tarefas (Secretary Task Contract 1.0)

Cada pedido é um JSON validado por Pydantic, com `extra="forbid"` (campo desconhecido é recusado) e `frozen=True` (imutável).

```json
{
  "protocol_version": "1.0",
  "request_id": "REQ-20261124-0001",
  "parent_id": null,
  "from": "app",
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

Garantias embutidas no modelo (`app/core/contracts.py`):
- `permissions` começa **tudo negado** e só muda uma vez, ao classificar, pelo controlador.
- `vault_refs` só aceita caminhos **relativos dentro do Vault** (nada de `..` ou caminho absoluto).
- `status` precisa bater com a última linha do histórico.
- `completed` exige `evidence.verified = true`; `failed` exige `error`.

---

## 🛡 Segurança

| Ameaça | Defesa |
|---|---|
| Estranho usando a API | Todo pedido precisa do login do Supabase; a API tira o `dono` do login, nunca do corpo do pedido |
| Um usuário ver dados de outro | Toda tabela tem `dono`; *row level security* no Supabase (`dono = auth.uid()`) |
| Modelo inventando uma ação | **Lista fechada** de tipos; o Pydantic recusa o resto |
| Modelo dando permissão a si mesmo | Permissões vêm só da tabela `REGRAS`, no código |
| Prompt injection em e-mail, arquivo ou entrega | Conteúdo vai "embrulhado" como **dado**, nunca como instrução (`app/core/quarentena.py`) |
| Vazamento de token do Google/Spotify | Cofre **cifrado por usuário** (Fernet); a chave fica só na variável `ORQUESTRIA_CHAVE_COFRE` do Railway |
| Custo inesperado de IA | Gateway com preço por modelo, cota do Maestro, trava do Secretário e API paga desligada por padrão |
| A nuvem mexer no PC de alguém | Mãos locais: o PC precisa ser do dono do login e estar **permitido no app**; para quem não é o admin, também a **chave geral** do painel (desligada por padrão). Apagar vai para a Lixeira |
| Clique duplo ou repetição | Aprovação presa ao hash do conteúdo; diário de efeitos por passo |
| Segredo no Git | `.gitignore` barra `.env`, tokens e credenciais; o app só recebe a URL e a chave **pública** do Supabase |

**Limite conhecido:** o `.exe` não tem certificado pago. Na primeira vez o Windows mostra "O Windows protegeu o
computador" → **Mais informações → Executar assim mesmo**. Certificado só na fase pública.

---

## 🗂 Estrutura do repositório

```text
OrquestrIA-v3/
├── README.md                  ← este documento
├── CLAUDE.md · LEIA-ME.md     ← instrução do Maestro (Claude Code) e guia rápido
├── Dockerfile · .dockerignore ← imagem do servidor para o Railway (só entra SECRETARIO_ENGINE/)
├── OrquestrIA-v3.bat          ← abre o Claude Code (Opus) nesta pasta
│
├── SECRETARIO_ENGINE/         ← servidor e motor Python (vai virar server/ na Leva 0)
│   ├── main.py                ← comandos: nuvem, porta, supervisor, diagnostico, status...
│   ├── requirements.txt       ← dependências do modo PC
│   ├── requirements-nuvem.txt ← dependências do servidor (Railway)
│   ├── nuvem/                 ← tabelas do Supabase (001 a 017 .sql) e guias
│   ├── app/
│   │   ├── servidor_nuvem.py  ← servidor da nuvem: API + laço do motor
│   │   ├── api/               ← rotas da API v1 (conversa, tarefas, metas, conexões, mãos locais...)
│   │   ├── core/              ← contrato, estado, permissões, idempotência, roteador, autonomia, quarentena
│   │   ├── workers/           ← fila, executor, recuperação, agendador e as tarefas
│   │   ├── secretario/        ← o Secretário (conversa e dia a dia)
│   │   ├── maestro/           ← o Maestro em equipe (plano, executores, revisor, entregas)
│   │   ├── gateway/           ← a única porta para a IA (custo, cota, trava)
│   │   ├── integrations/      ← Google (Agenda, Gmail), Spotify, cofre cifrado
│   │   ├── memory/            ← memória com RAG
│   │   ├── modulos/ · lista/ · metas/ · financas/ · humor/ · rotinas/ ...
│   │   └── telegram/          ← legado do modo PC (Telegram cancelado)
│   └── tests/                 ← testes do motor (pytest), com serviços falsos
│
├── APP/                       ← app Flutter, Android e Windows (vai virar client/ na Leva 0)
│   ├── lib/                   ← telas; lib/v1/ = modo nuvem; lib/visual/ = área de trabalho do PC
│   ├── test/                  ← testes do app
│   ├── nuvem.exemplo.json     ← modelo do nuvem.json (endereço do servidor e chave pública)
│   └── GERAR_APK_E_EXE.md     ← como gerar o .apk e o .exe
│
├── planning/                  ← plano multiusuário: etapas, Plano Mestre e as 8 frentes
├── scripts/                   ← scripts do Windows (gerar o .exe, painel, início automático, conectar contas)
├── docs/                      ← guias (Railway, Google/Spotify), contrato da API, agentes anonimizados
└── modelo_biblioteca/         ← modelo do Vault antigo (vai virar archive/ na Leva 0)
```

---

## 🚀 Como rodar

| Peça | Guia |
|---|---|
| **Servidor na nuvem** (Railway + Supabase) | [`docs/PUBLICAR_NO_RAILWAY.md`](PUBLICAR_NO_RAILWAY.md) e [`SECRETARIO_ENGINE/nuvem/LEIA-ME.md`](../SECRETARIO_ENGINE/nuvem/LEIA-ME.md) |
| **Conectar Google e Spotify** | [`docs/CONECTAR_GOOGLE_E_SPOTIFY.md`](CONECTAR_GOOGLE_E_SPOTIFY.md) |
| **App Windows (`.exe`)** | Dois cliques em `scripts\gerar_app_windows.bat` (na cópia fora do Drive). Gera sempre em `%USERPROFILE%\OrquestrIA-App`, atualiza o atalho e mostra a versão no topo do app. Detalhes em [`APP/GERAR_APK_E_EXE.md`](../APP/GERAR_APK_E_EXE.md) |
| **App Android (`.apk`)** | [`APP/GERAR_APK_E_EXE.md`](../APP/GERAR_APK_E_EXE.md) |
| **Aviso no celular (push)** | [`SECRETARIO_ENGINE/nuvem/AVISO_NO_CELULAR.md`](../SECRETARIO_ENGINE/nuvem/AVISO_NO_CELULAR.md) |
| **Motor no PC (modo legado)** | [`SECRETARIO_ENGINE/LEIA-ME.md`](../SECRETARIO_ENGINE/LEIA-ME.md) |

Servidor localmente, para desenvolver (precisa das variáveis do Supabase, ver o guia do Railway):

```bash
cd SECRETARIO_ENGINE
python -m pip install -r requirements-nuvem.txt
python main.py nuvem
```

---

## 🧪 Testes

```bash
cd SECRETARIO_ENGINE
python -m pip install -r requirements-nuvem.txt -r requirements.txt httpx
python -m pytest
# testes de banco (migrações e concorrência): aponte para um Postgres descartável com pgvector
# ORQUESTRIA_PG_TESTE="-h localhost -p 5432 -U postgres" python -m pytest tests/test_sql_*.py
```

| Medida (06/12/2026, rodado em Linux) | Valor |
|---|---|
| Testes do motor | **2.136 passando** com Postgres de verdade, 37 pulados (a maioria só roda no Windows), 0 falhando. Sem Postgres: 2.115 passando e 58 pulados |
| Conferência automática | A cada envio de código, o GitHub roda: servidor em Linux (como no Railway) **com um Postgres de verdade (pgvector)** para os testes de SQL, motor no Windows (como no PC), app Flutter e a imagem do Railway ([`.github/workflows/testes.yml`](../.github/workflows/testes.yml)) |
| Testes do app (Flutter 3.50) | **168 passando**; `flutter analyze` sem avisos |
| Linhas de Python (motor `app/`) | ~34 mil |
| Linhas de teste do motor | ~21 mil |
| Linhas de Dart (app `lib/`) | ~9 mil |

Os testes usam **serviços externos falsos** (`tests/fakes/`): rodam sem internet e sem gastar cota. Desde 05/12/2026
uma regra em `tests/conftest.py` garante que **nenhum teste toca o Google real** nem o cofre de senhas do PC (antes,
rodar os testes no PC com o Google conectado criava lembretes de verdade na Agenda). Destaques:

| Teste | O que prova |
|---|---|
| `test_linha_de_chegada.py` | Pedido morto à força no meio é recuperado e concluído com o efeito feito uma vez só |
| `test_contracts.py` | Transições inválidas, conclusão sem evidência e campos extras são recusados |
| `test_permissions.py` | Aprovação vencida, negada ou com conteúdo alterado não executa |
| `test_idempotency.py` | A mesma entrada vira o mesmo pedido; efeito não se repete |
| `test_autonomia.py` | A escada nunca sobe sozinha; recusa zera; destinatário novo pergunta |
| `test_sql_concorrencia.py` | 12 conexões no mesmo instante no Postgres: idempotência, clique duplo na aprovação, trava otimista do pedido e contador de números; exatamente uma vence |

---

## 🗺 Histórico e fases

**1ª etapa: v3 no PC do dono (24 a 29/11/2026).** Vault, motor Python, Telegram, Claude Code, Maestro e Haiku,
integrações Google, operação contínua e escada de autonomia. Funcionou, mas o cérebro morava no PC: PC desligado,
nada funcionava; e era feito para uma pessoa só.

**2ª etapa: plataforma multiusuário na nuvem (03/12/2026 em diante).** Plano em [`planning/`](../planning/00_INDICE.md),
construído em 8 frentes, 2 por vez:

| Leva | Frentes | Situação |
|---|---|---|
| 0 | Renomear pastas para inglês (`server/`, `client/`, `archive/`) | ⏳ Pendente (precisa ser testada no Windows) |
| 1 | **F1** Corpo (banco, fila, logs, login) · **F2** Gateway de IA | ✅ Entregue |
| 2 | **F3** Servidor e API · **F4** App (Android, Windows, mãos locais) | ✅ Entregue |
| 3 | **F5** Secretário · **F6** Maestro em equipe | ✅ Entregue |
| 4 | **F7** Integrações (Agenda, Gmail, Spotify) · **F8** Memória (RAG) | ✅ Entregue |
| — | Alfa com a família: visual novo do PC, Conexões, música, player do Spotify | 🧪 Em uso |

| Fase do produto | Quem usa | Situação |
|---|---|---|
| **A — Família** | Dono e família próxima | 🧪 Alfa |
| **B — Pública** | Qualquer pessoa | Futuro. Exige Play Store, certificado do Windows, verificação do Google, aprovação do Spotify, termos de uso e suporte |

---

## 📋 O que falta

Da [seção 13 do Plano Mestre](../planning/PLANO_MESTRE.md#13-pendências-consolidadas) e da revisão do alfa (05/12/2026):

| # | Pendência | Quem |
|---|---|---|
| 1 | Leva 0: renomear as pastas e atualizar as referências (testar no Windows) | Agente + dono testa |
| 2 | Destino do código do Telegram e do modo PC (desligar ou remover) | Dono decide |
| 3 | Importar ou não o Vault antigo para a memória nova | Dono decide |
| 4 | Calcular por script a cota do Maestro, o teto anti-abuso e o valor do alerta | Script + dono aprova |
| 5 | Retenção dos registros (quanto tempo guardar) | Dono, com recomendação |
| 6 | Conferir o limite de usuários do modo desenvolvedor do Spotify | Agente |
| 7 | Trocar o "About" do GitHub (texto aprovado na seção 12 do Plano Mestre) | Dono, à mão |
| 8 | Primeira tarefa de trabalho de verdade para o Maestro assumir de ponta a ponta (ex.: relatório semanal de vendas) | Dono escolhe |
