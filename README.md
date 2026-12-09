<div align="center">

# 🎼 OrquestrIA

### Um secretário com Inteligência Artificial que não inventa: a IA propõe, o Python decide, executa e prova.

**Português** · [English](README.en.md)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Flutter](https://img.shields.io/badge/app-Flutter%20(Android%20·%20Windows)-02569B?logo=flutter&logoColor=white)
![Supabase](https://img.shields.io/badge/banco-Supabase-3FCF8E?logo=supabase&logoColor=white)
![Railway](https://img.shields.io/badge/servidor-Railway-0B0D0E?logo=railway&logoColor=white)
[![Testes](https://github.com/BrunoAtae/orquestrIA-v5/actions/workflows/testes.yml/badge.svg)](https://github.com/BrunoAtae/orquestrIA-v5/actions/workflows/testes.yml)
![Status](https://img.shields.io/badge/status-encerrado%20·%20dez%2F2026-lightgrey)
![Licença](https://img.shields.io/badge/licença-MIT-blue)

<img src="docs/img/app/01_inicio.png" alt="Tela inicial do app no Windows: tarefas do dia, agenda, metas e conversa" width="900">

<sub>Imagens geradas com dados de exemplo (nenhum dado real).</sub>

</div>

---

## ⏱ Em 30 segundos

O OrquestrIA cuida do dia a dia de quem toca várias frentes: tarefas, agenda, metas, contas, compras, lembretes,
música. Você pede em português normal ("me lembra de pagar a luz sexta às 9h") e ele faz.

A diferença está **por baixo**. Assistentes de IA comuns às vezes dizem "feito" sem ter feito, ou fazem o que
não deviam. Aqui a IA **só traduz** o pedido para uma ação de uma lista fechada. Quem decide se pode, executa
e confere é um motor em Python, testado e previsível. Nada é dado como concluído sem **prova**.

Para trabalhos grandes (um relatório, uma análise de planilha, um site) entra o **Maestro**, que planeja,
divide entre executores e revisa antes de entregar, sempre com o OK do usuário.

---

## 🧪 Modo demo: rode com um comando

Sem conta no Supabase, Railway, Google ou de IA. Só precisa do Docker (com o Compose v2):

```bash
./demo.sh
```

(ou `make demo`, ou `docker compose up -d --build --wait` e depois `./demo.sh roteiro`.)

Sobem três containers: Postgres 16 com pgvector (a mesma imagem do CI) com as mesmas migrações da produção, o
PostgREST (a API que o Supabase usa por baixo) e o **servidor de verdade** do OrquestrIA. Login, Google e IA são
falsos; motor, permissões P0/P1/P2, contrato de evidência, quarentena e banco são os reais. Um roteiro guiado
conversa com o servidor pela API e confere cada garantia, passo a passo. Depois abra o painel em
**http://localhost:8080/demo** (pessoas fictícias: `demo-alex` e `demo-renata`).

Tudo sobre o demo (o que é real e o que é falso, o roteiro, a API, problemas comuns): **[`docs/DEMO.md`](docs/DEMO.md)**.

---

## 📸 Telas

<table>
<tr>
<td width="50%"><img src="docs/img/app/02_agenda_semana.png" alt="Agenda da semana"><br><b>Agenda da semana</b>: Google Agenda, tarefas com hora e prazos de metas juntos.</td>
<td width="50%"><img src="docs/img/app/03_agenda_mes.png" alt="Agenda do mês"><br><b>Agenda do mês</b>: "Novo compromisso" marca no Google, com alarme.</td>
</tr>
<tr>
<td><img src="docs/img/app/04_tarefas.png" alt="Quadro de tarefas"><br><b>Tarefas</b>: a fazer, em espera e feito, arrastando o cartão.</td>
<td><img src="docs/img/app/05_meu_dia.png" alt="Meu dia"><br><b>Meu dia</b>: humor com médias e metas com progresso e prazo.</td>
</tr>
<tr>
<td colspan="2" align="center"><img src="docs/img/app/06_conversa.png" alt="Conversa com o Secretário" width="70%"><br><b>Conversa</b>: texto livre; o Secretário resolve ou chama o Maestro.</td>
</tr>
</table>

---

## ✨ O que ele faz

| Área | O que dá para fazer |
|---|---|
| **Conversa** | Pedir em texto livre; o Secretário entende e age |
| **Tarefas e agenda** | Quadro de tarefas; agenda da semana e do mês junto com o Google Agenda; compromissos com alarme |
| **Meu dia** | Humor de 1 a 5 com médias de 7 e 30 dias; metas com progresso e prazo |
| **Casa e dinheiro** | Lista de compras, contas, finanças, aniversários, lembretes, notas |
| **Aprovações** | O que é sensível espera o "sim" do usuário, mostrando o custo |
| **Central de Atividades** | Tudo o que foi feito, em linguagem simples, com os detalhes |
| **Maestro** | Trabalhos grandes em equipe (planejador, executores, revisor), com os arquivos para baixar |
| **Conexões** | Google (Agenda, Gmail) e Spotify, cada pessoa com a própria conta |
| **Música** | "Toca X" acha música, banda, playlist ou podcast, até com nome escrito errado |
| **Avisos e PC** | Notificação no celular; o app do PC executa trabalhos que só dá para fazer nele |

---

## 🧠 O que faz dele diferente

| Ideia | Como funciona |
|---|---|
| **A IA só traduz** | O modelo devolve uma ação de uma **lista fechada de 78 tipos**. Fora dela, o Pydantic recusa. |
| **Permissão no código** | Cada ação tem nível fixo: **P0** (só lê), **P1** (age e avisa), **P2** (pede aprovação). A IA não muda isso. |
| **Contrato com prova** | Toda ação passa por um contrato validado e só fecha com **evidência verificável** (ex.: o id do evento criado). |
| **Não repete, não perde** | Chave de idempotência em cada pedido; se o servidor cair no meio, ele retoma sem duplicar. |
| **Conteúdo é dado, não ordem** | Texto de e-mail, arquivo ou mensagem vai "em quarentena" como dado; nunca vira instrução para a IA. |
| **Custo sob controle** | Uma única porta para a IA: escolhe o modelo, conta o custo, aplica cota e trava contra abuso. Regras primeiro, IA leve só quando precisa. |
| **Dados isolados** | Cada pessoa tem a própria conta, com dados separados das outras. |

---

## ❓ Perguntas que um avaliador faria

<details open>
<summary><b>Por que a IA não executa nada direto?</b></summary>

Porque modelo de linguagem erra com confiança. Se a IA pudesse chamar a Agenda ou o e-mail sozinha, um erro de
interpretação (ou um texto malicioso dentro de um e-mail) viraria uma ação real. Aqui a IA só devolve um JSON com
uma das 78 ações da lista fechada; o Pydantic recusa campo desconhecido (`extra="forbid"`) e o motor em Python é
quem confere permissão, executa e registra.
</details>

<details>
<summary><b>Como funciona a aprovação P2?</b></summary>

Ações sensíveis (pagar, enviar, apagar) ficam paradas mostrando o que vai acontecer e quanto custa. A aprovação:
- **vence em 7 dias**; vencida, nada é executado;
- é presa ao **conteúdo**: se o pedido mudou depois que a aprovação foi pedida, ela não vale;
- **não executa duas vezes**: a decisão é uma linha com chave única no banco
  (`request_id, rodada, tipo`); um segundo clique só lê a decisão que já existe.
</details>

<details>
<summary><b>O que é a "prova" de uma ação?</b></summary>

Um pedido só pode ir para "concluído" com **evidência verificável** anexada: o id do evento criado no Google,
o id da mensagem, o arquivo gerado. O contrato (Pydantic, imutável) recusa a transição sem evidência. Assim o
sistema nunca diz "feito" sem ter feito.
</details>

<details>
<summary><b>E se o servidor cair no meio de uma ação?</b></summary>

Cada passo com efeito fora do sistema é anotado num **diário de efeitos**: "iniciado" *antes* e "confirmado"
*depois*. Na volta, um passo confirmado não roda de novo. Um passo só "iniciado" é **conferido lá fora** antes de
qualquer repetição (o evento já existe na Agenda?); se não dá para conferir, o sistema para e pergunta ao usuário
em vez de arriscar duplicar. O pedido repetido pela rede também não duplica: cada entrada tem uma **chave de
idempotência** gravada com `insert ... on conflict do nothing`.
</details>

<details>
<summary><b>E se dois pedidos chegarem no mesmo instante?</b></summary>

O banco decide, não o código. A gravação do pedido usa **trava otimista** (`update ... where versao = <a lida>`):
de vários trabalhadores, só um avança. O número do pedido sai de um contador atômico, e a fila usa
`for update skip locked`. Isso é testado num **Postgres de verdade no CI**, com 12 conexões disparadas no mesmo
instante ([`test_sql_concorrencia.py`](SECRETARIO_ENGINE/tests/test_sql_concorrencia.py)): exatamente uma vence.
Sem a trava, o mesmo teste mostra as 12 "vencendo".
</details>

<details>
<summary><b>Quanto custa rodar e como isso é controlado?</b></summary>

Toda chamada à IA passa por **uma única porta** (o gateway), que escolhe o modelo, calcula o custo em
micro-dólares pela tabela de preços oficial e grava por pessoa (`registro_custo`). Modelo sem preço na tabela não é
chamado. Regras simples resolvem sem IA; a IA leve só entra quando precisa. O Maestro tem cota mensal por pessoa e o
Secretário uma trava contra uso anormal. O valor exato da cota ainda não foi calculado por script (ver
"Limitações conhecidas", abaixo).
</details>

---

## 🏗 Arquitetura

```mermaid
%%{init: {'theme':'base','themeVariables':{'fontFamily':'Segoe UI, Helvetica, Arial','fontSize':'14px','lineColor':'#64748b'}}}%%
flowchart TD
    subgraph AP["📱 Aparelhos (só tela)"]
        AND["App Android"]:::app
        WIN["App Windows<br/>também é as 'mãos locais'"]:::app
    end
    subgraph RW["☁️ Servidor Python (Railway)"]
        SEC["Secretário"]:::py
        MAE["Maestro em equipe"]:::py
        MOT["Motor: permissões, aprovação,<br/>fila, execução, prova, recuperação"]:::py
        GW["Gateway de IA: modelo, custo, cota"]:::py
    end
    DB["🗄 Supabase<br/>banco, login, memória (pgvector)"]:::db
    IA["🧠 Claude"]:::ia
    INT["🔌 Google · Spotify · avisos push"]:::int

    AND --> SEC
    WIN --> SEC
    SEC -- "passa o difícil" --> MAE
    SEC --> MOT
    MAE --> MOT
    SEC --> GW
    MAE --> GW --> IA
    MOT --> DB
    MOT --> INT
    MOT -. "trabalho no PC" .-> WIN

    classDef app fill:#fce7f3,stroke:#db2777,stroke-width:2px,color:#831843
    classDef py fill:#e0f2fe,stroke:#0284c7,stroke-width:1.5px,color:#0c4a6e
    classDef db fill:#dcfce7,stroke:#16a34a,stroke-width:2px,color:#14532d
    classDef ia fill:#ede9fe,stroke:#7c3aed,stroke-width:1.5px,color:#3b0764
    classDef int fill:#fef3c7,stroke:#d97706,stroke-width:1.5px,color:#78350f
```

**Tecnologias:** Python 3.12, FastAPI, Pydantic v2 · Flutter (Android e Windows) · Supabase (Postgres, login,
arquivos, pgvector) · Railway · Claude (por um gateway próprio) · Google Agenda, Gmail, Spotify, Firebase.

---

## 📊 Em números

<sub>Contados por script em 06/12/2026.</sub>

| | |
|---|---|
| Testes do motor | **2.136** passando com Postgres de verdade (37 pulados: a maioria só roda no Windows) |
| Testes de concorrência no banco | **4** cenários, 12 conexões simultâneas cada |
| Testes do app | **168** |
| Tipos de ação na lista fechada | **78** |
| Código Python (sem testes) | ~**34 mil** linhas |
| Código de testes | ~**21 mil** linhas |
| Código do app (Dart) | ~**9 mil** linhas |
| Migrações do banco | **16** |
| Commits | **264** no `main` do repositório de desenvolvimento em 07/12/2026 (187 sem contar os merges de PR) |

---

## 🧭 Como foi construído

Este é meu primeiro projeto de software, e **eu não escrevi o código à mão**. Atuei como dono do produto e
arquiteto das regras: defini o problema, os princípios de segurança (a IA só propõe; o Python decide, executa e
prova), os níveis de permissão, as prioridades e o que entrava ou saía do escopo. Testei o sistema no uso real da
minha família e operei a infraestrutura (Supabase, Railway, Google, Spotify, app Android e Windows).

**Todo o código foi escrito pelo [Claude Code](https://claude.com/claude-code)** (Anthropic), trabalhando sob essas
regras. As instruções que o agente seguia estão em [`CLAUDE.md`](CLAUDE.md). Cada mudança passou por um pull request
revisado e aprovado por mim e pela conferência automática de testes.

---

## 🏁 Status: projeto encerrado (dez/2026)

O OrquestrIA foi usado no dia a dia pela família durante a fase alfa. Em dezembro de 2026 passei a usar um
assistente comercial pronto, que atende melhor ao meu uso pessoal, e encerrei o desenvolvimento. O repositório fica
como portfólio.

**O que aprendi:**
- **Especificar bem vale mais que digitar código.** Regra escrita e verificável ("nada é concluído sem prova")
  segura um agente de IA melhor que qualquer revisão no olho.
- **Conferência automática paga cedo.** Em 04/12/2026 uma biblioteca mudou e o servidor passou a dar erro 500 em
  produção; no dia seguinte entrou o CI, e esse tipo de quebra passou a aparecer antes de chegar ao servidor.
- **Teste não pode tocar o mundo real.** Rodar os testes no PC com o Google conectado chegou a criar lembretes de
  verdade na Agenda; hoje uma regra global proíbe teste de tocar serviço real.
- **Cortar escopo também é decisão.** O canal pelo Telegram e o motor rodando no PC foram abandonados em favor do
  app com servidor na nuvem e uma conta por pessoa.
- **O usuário é o melhor teste de tela.** Um .exe montado com o visual errado só foi barrado por quem usa; o script de montagem foi corrigido e a tela passou a mostrar a versão e o commit da montagem.

---

## ⚠️ Limitações conhecidas

- **Produção depende de contas próprias.** O uso de verdade precisa de Supabase, Railway e chaves próprias (IA,
  Google, Spotify). Para avaliar, há o [modo demo](docs/DEMO.md) (`./demo.sh`), que roda tudo local e sem conta,
  mas com login, Google e IA falsos (o Secretário entende só pelas regras e o Maestro fica desligado).
- **Sem fila dedicada.** A fila é uma tabela no Postgres (`for update skip locked`) atendida por um único servidor.
  Serve para uma família; para muitos usuários, o próximo passo seria uma fila própria (Redis ou RabbitMQ) e vários
  trabalhadores.
- **Uso real pequeno.** Testado no dia a dia por poucas pessoas; sem teste de carga.
- **Migrações aplicadas à mão.** Os arquivos `SECRETARIO_ENGINE/nuvem/0xx.sql` são numerados e podem rodar de novo
  sem erro, mas são colados no SQL Editor do Supabase, sem ferramenta de migração.
- **Sem checagem de tipos no CI** (mypy).
- **Código legado.** O canal Telegram e o modo "motor no PC" ainda estão no código, desligados.
- **Pendências de produto** em aberto (cota do Maestro calculada por script, tempo de retenção dos registros,
  limite de usuários do Spotify em modo desenvolvedor): ver [`docs/TECNICO.md`](docs/TECNICO.md#-o-que-falta).

---

## 📚 Documentação técnica

Os detalhes de engenharia estão em **[`docs/TECNICO.md`](docs/TECNICO.md)**: princípios de projeto, arquitetura
completa, os processos (pedido simples, Maestro em equipe, ciclo de vida, permissões, escada de autonomia,
recuperação após queda), gateway de IA, memória, o contrato de tarefas, segurança, estrutura do repositório,
como rodar, testes, histórico e o que falta.

---

## 🔒 Sobre a versão pública

Este repositório é uma cópia limpa, publicada num único commit e gerada por
[`scripts/gerar_versao_publica.py`](scripts/gerar_versao_publica.py). O histórico de desenvolvimento (os commits e
pull requests contados acima) ficou num repositório privado, porque tem os nomes reais.

Os nomes reais de pessoas, empresas e pastas do computador foram trocados por fictícios (por exemplo *Alex*,
*Renata*, *Vitale* e *Brisa*; os agentes das empresas viraram *Empresa A* e *Empresa B*). As imagens usam dados de
exemplo. Dados dos usuários (no Supabase), `.env`, tokens e credenciais ficam fora daqui. O
[gitleaks](https://github.com/gitleaks/gitleaks) roda limpo nos arquivos e no histórico; os poucos falsos positivos
(listas de nomes de migrações) estão explicados em [`.gitleaksignore`](.gitleaksignore).

---

<div align="center">

Ideia, regras e direção por **Massayuki** · código pelo Claude Code · Portfólio — IA aplicada / Dados · 2026 · [Licença MIT](LICENSE)

</div>
