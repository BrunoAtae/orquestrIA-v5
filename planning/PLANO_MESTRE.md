---
titulo: OrquestrIA — Plano Mestre (multiusuário na nuvem)
status: aprovado pelo dono (ordem das levas confirmada em 04/12/2026)
data: 2026-12-04
versao: 1.0
projeto: OrquestrIA v3 → plataforma multiusuário
fontes: conversa de planejamento de 03–04/12/2026; ORQUESTRIA_DOCUMENTO_MESTRE_REQUISITOS.md; ORQUESTRIA_HANDOFF_ARQUITETURA.md; leitura do repositório em 03/12/2026
relacionados: [Índice](00_INDICE.md), [Frentes](11_FRENTES.md)
---

# OrquestrIA — Plano Mestre

> Documento único e completo do plano. Os arquivos de etapa (`01_` a `11_`) têm o detalhe de cada decisão; este documento junta tudo, na ordem em que deve ser lido por qualquer pessoa ou agente que for continuar o trabalho.

---

## Sumário

1. [Para quem é este documento](#1-para-quem-é-este-documento)
2. [O sonho, em uma página](#2-o-sonho-em-uma-página)
3. [Onde estamos hoje (fatos verificados)](#3-onde-estamos-hoje-fatos-verificados)
4. [Por que o sistema atual não aguenta vários usuários](#4-por-que-o-sistema-atual-não-aguenta-vários-usuários)
5. [Fases do produto](#5-fases-do-produto)
6. [Arquitetura final](#6-arquitetura-final)
7. [Caminho de um pedido, passo a passo](#7-caminho-de-um-pedido-passo-a-passo)
8. [Decisões por etapa](#8-decisões-por-etapa)
9. [Dinheiro: o que custa e quando](#9-dinheiro-o-que-custa-e-quando)
10. [Regras inegociáveis](#10-regras-inegociáveis)
11. [Como construir: frentes e levas](#11-como-construir-frentes-e-levas)
12. [Renomeação das pastas e atualização do projeto (Leva 0 — proposta)](#12-renomeação-das-pastas-e-atualização-do-projeto-leva-0--proposta)
13. [Pendências consolidadas](#13-pendências-consolidadas)
14. [Riscos e como estão cobertos](#14-riscos-e-como-estão-cobertos)
15. [O que fica para a Fase B (pública)](#15-o-que-fica-para-a-fase-b-pública)
16. [Glossário para leigo](#16-glossário-para-leigo)
17. [Histórico de decisões](#17-histórico-de-decisões)

---

## 1. Para quem é este documento

- **O dono** (empresário, **não programa**, tem as ideias e decide o produto). Tudo aqui está em português simples; termos técnicos estão no [glossário](#16-glossário-para-leigo).
- **Os agentes de IA** (Claude Code) que vão construir. Para eles, as seções 8, 10 e 11 são o contrato: o que construir, o que nunca fazer e em que ordem.
- **A equipe** (dono, primo, parceiro de engenharia de dados), para revisar e acompanhar.

**Como falar com o dono:** linguagem simples, uma pergunta de cada vez, sempre com uma recomendação. Nunca pedir que ele escolha bibliotecas ou padrões técnicos. Ele pensa visualmente: diagramas ajudam.

---

## 2. O sonho, em uma página

O OrquestrIA é um **assistente inteligente para a vida e o trabalho**, com dois papéis:

| Papel | O que faz | Quanto gasta |
|---|---|---|
| **Secretário** | O dia a dia: anotar, lembrar, rotinas, contas, aniversários, lista de compras, ler uma receita médica. É com ele que o usuário conversa. Toma iniciativa (avisa sozinho). | Quase nada: regras primeiro; IA leve (Haiku) só quando precisa. |
| **Maestro** | Trabalhos grandes: relatório e análise de vendas, planilhas grandes, sites, achar erro em código, organizar pastas. Trabalha como uma equipe (planejador, executores, revisor). | Modelo forte; gasta a cota mensal do usuário. |

Tudo roda **na nuvem**, com **conta própria para cada pessoa**, dados **isolados**, **app no Android e no Windows**, e uma **Central de Atividades** que mostra tudo o que foi feito.

**Princípio central:** *a IA interpreta e propõe; o motor Python valida, executa e prova.* A IA nunca dá permissão a si mesma.

**Objetivo financeiro:** **sem lucro por enquanto.** Cada usuário contribui com R$ 5–10/mês para pagar a nuvem e a IA que usar. Mesmo sem ninguém pagando, o sistema já tem usuários reais na família do dono.

---

## 3. Onde estamos hoje (fatos verificados)

Leitura do repositório `BrunoAtae/OrquestrIA-v3` em 03/12/2026:

| Item | Fato |
|---|---|
| Visibilidade | **Público** (decisão do dono: manter público e não publicar dados pessoais). |
| Segredos | Nenhuma chave real no código nem no histórico de commits. Só exemplos falsos (`1234567890:AA…`, `abcd….supabase.co`). Nenhum `.env`, `credentials.json` ou `token.json` enviado. |
| Testes | **1.338 passando, 3 falhando, 31 pulados** (Linux). As 3 falhas parecem de ambiente: caminhos do Windows (`C:/Program Files/...`) e ausência de cofre de senhas. O README diz 264 — **desatualizado**. |
| Tamanho do motor | ~23 mil linhas de Python em `SECRETARIO_ENGINE/app/`. |
| App | Flutter já existe em `APP/`, com `android/` e `windows/`. Avisos push no Android (FCM) já existem. |
| Nuvem atual | Supabase usado como **caixa de correio** celular ↔ PC (`SECRETARIO_ENGINE/nuvem/001..005*.sql`), já com separação por dono (`dono = auth.uid()` + row level security). |
| Memória | Vault do Obsidian no Google Drive (`Meu Drive/Biblioteca_v3`), modelo em `modelo_biblioteca/`. |
| Descrição no GitHub ("About") | "OrquestrIA v3: Secretário Executivo com IA. A IA interpreta; o Python decide, executa e prova." |

**Peças valiosas já prontas (preservar):** contratos Pydantic (`core/contracts.py`), permissões P0/P1/P2 (`core/permissions.py`), idempotência (`core/idempotency.py`), recuperação (`workers/recovery.py`), fila (`workers/queue.py`), quarentena e porteiro (`core/quarentena.py`, `core/porteiro.py`), exclusão com envio à Lixeira (`workers/apagador.py`), módulos de lista, compras, metas, finanças, humor, receitas, integrações Google (`integrations/calendar.py`, `gmail.py`, `google_auth.py`), aviso push (`nuvem/aviso_push.py`), tabela de aparelhos (`nuvem/005_dispositivos.sql`).

---

## 4. Por que o sistema atual não aguenta vários usuários

1. **O cérebro roda no PC do dono.** Se o PC desliga, nada funciona.
2. **O estado mora em arquivos.** Cada pedido é um `REQ-AAAAMMDD-NNNN.json` numa pasta sincronizada pelo Google Drive (`core/state_manager.py`). O código já precisa tratar "cópias de conflito do Drive".
3. **O motor foi feito para um dono só.** Os dados não têm "de quem é isto" em todo lugar.
4. **A memória é um Vault de arquivos pessoal**, sem isolamento entre pessoas.

**A solução não é reescrever.** É mudar **onde o estado mora** (arquivos → banco na nuvem), acrescentar **dono e espaço** em tudo, e levar o motor para um **servidor na nuvem**. O resto (contratos, permissões, fila, recuperação, módulos) é reaproveitado.

---

## 5. Fases do produto

| Fase | Quem usa | O que muda |
|---|---|---|
| **A — Família (agora)** | Dono, esposa e família próxima (poucas pessoas). | Arquitetura multiusuário completa, rodando no **mínimo**: Supabase gratuito, Railway barato, IA paga só por quem usa. |
| **B — Pública (futuro)** | Qualquer pessoa. | Só depois de provar valor. Exige: Play Store, certificado do Windows, verificação do Google, aprovação do Spotify, termos de uso, política de privacidade, suporte. |

O sistema **nasce preparado para a Fase B**, mas **ninguém paga custos da Fase B agora**.

---

## 6. Arquitetura final

```
 ┌──────────── APARELHOS (só tela) ────────────┐
 │  App Android (.apk)      App Windows (.exe)  │
 │                          └─ "mãos locais"    │
 └──────────────────────┬──────────────────────┘
                        │  (só fala com a API)
                        ▼
 ┌──────── RAILWAY — servidor Python, 24h ─────────┐
 │  API (porta de entrada)                          │
 │  Secretário  ── passa o difícil ──►  Maestro     │
 │      │ propõe                          │ propõe  │
 │      ▼                                 ▼         │
 │  MOTOR: confere permissão, pede OK, executa,     │
 │         fila, recuperação, registra tudo         │
 │      │                                           │
 │  GATEWAY DE IA: escolhe modelo, conta custo,     │
 │                 aplica cota e trava anti-abuso   │
 └──────┬───────────────────────┬───────────────────┘
        ▼                       ▼
 ┌──── SUPABASE (grátis) ───┐   Provedores de IA
 │ banco · login · arquivos │   (Claude Code do dono / API Anthropic)
 │ memória com RAG          │
 └──────────────────────────┘   Integrações: Google Agenda, Gmail, Spotify
```

### Quem faz o quê
| Peça | Onde | Faz | Nunca faz |
|---|---|---|---|
| App | Celular / PC | Mostra, recebe pedidos, pede aprovação, notifica | Regras de segurança; falar direto com banco ou IA |
| API | Railway | Porta de entrada; confere login | — |
| Secretário | Railway | Conversa, resolve o dia a dia, toma iniciativa, chama o Maestro | Mexer direto no banco ou em arquivos |
| Maestro | Railway | Planeja e executa trabalhos grandes em equipe | Mexer direto no banco; começar sem OK |
| Motor | Railway | Valida, executa, registra, recupera | Obedecer a texto de e-mail/documento como ordem |
| Gateway | Railway | Única porta para a IA; conta e limita | — |
| Supabase | Nuvem | Guarda dados, login, arquivos, memória | Mostrar dados de um usuário a outro |
| Mãos locais | App Windows | Executa no PC do próprio usuário | Atender outra pessoa |

### Módulo × integração
- **Módulo** = os dados moram no nosso banco: tarefas, lembretes, contas, aniversários, compras, metas, notas, finanças, humor, memória, Central de Atividades.
- **Integração** = os dados moram em outra empresa: Google Agenda, Gmail, Spotify (e GitHub no futuro).

---

## 7. Caminho de um pedido, passo a passo

**Pedido simples** — "me lembra de pagar a luz dia 10":
1. Usuário escreve no app → API confere o login.
2. Secretário entende **por regras** (sem IA).
3. Motor confere permissão, cria o lembrete com dono e espaço, registra na Central de Atividades.
4. No dia: aviso de conta (semana / amanhã / hoje), respeitando o silêncio das 22h às 6h.

**Pedido médio** — foto de receita médica:
1. Secretário vê que é imagem → Gateway chama o **Haiku** (não gasta cota).
2. Haiku **só transcreve**. Secretário mostra o que leu e **pede confirmação**.
3. Usuário confirma → motor cria os lembretes do remédio (15 min antes e na hora; furam o silêncio).

**Pedido grande** — "analise minhas vendas do mês e faça um relatório":
1. Secretário vê que é trabalho grande → passa ao **Maestro**.
2. Maestro (planejador) monta o plano e o Gateway estima o custo em **% da cota**.
3. Usuário vê o plano em linguagem simples e dá **OK**.
4. Executores trabalham numa área isolada; números **sempre por script**.
5. **Revisor** confere; se achar erro, devolve.
6. Arquivos vão para o Supabase; tudo registrado (etapas, tempo, consumo).
7. Secretário entrega o resultado e o resumo.

---

## 8. Decisões por etapa

### Etapa 1 — Infraestrutura · [detalhe](01_INFRAESTRUTURA.md)
- **Tudo na nuvem.** Secretário, Maestro e motor no **Railway** (plano Hobby: US$ 5/mês com US$ 5 de uso incluídos, mensal, sem fidelidade; conferir na página oficial antes de assinar).
- **Supabase gratuito**: banco, login, arquivos.
- PC do dono: só "mãos locais" opcionais; **nunca atende outro usuário**.
- Alternativas avaliadas e descartadas: Hostinger KVM 1 (R$ 29,99/mês só com contrato de 24 meses; renova pelo dobro; exige administrar servidor) e Hetzner (Europa, euro, preços confusos após reajuste de 2026).
- Configurar **limite de gasto** no Railway.

### Etapa 2 — Banco de dados e memória · [detalhe](02_BANCO_E_MEMORIA.md)
- Tudo no **Supabase (PostgreSQL)**, nesta ordem: (1) fila de pedidos + estados e logs; (2) tarefas, compras, metas, notas, finanças; (3) memória com RAG.
- **Todo registro nasce com `dono` e `espaco`**, isolamento por row level security no banco.
- **Vault do Obsidian descartado.** Substituto: memória pesquisável (RAG, `pgvector`) por usuário, incluindo **preferências** usadas pelo Secretário para tomar iniciativa. Importação única opcional do Vault atual do dono.

### Etapa 3 — Login e espaços · [detalhe](03_LOGIN_E_ESPACOS.md)
- Login pelo **Supabase Auth**. Agora: cada usuário tem **só o espaço pessoal**, onde só ele é dono.
- **Futuro — aba FAMÍLIA:** convite (cônjuge, mãe, pai…), módulos compartilhados **por escolha** (calendário, finanças, humor, kanban…), papéis **dono / membro / leitor**. Humor só é compartilhado se o próprio usuário ativar (dado de saúde, LGPD). A estrutura no banco já nasce pronta; as telas, não.

### Etapa 4 — Secretário · [detalhe](04_SECRETARIO.md)
- **Nível 1 — regras (custo zero):** anotar, lembrete, rotina, aniversário, lista de compras, contas (linha digitável do boleto lida por Python).
- **Nível 2 — Haiku (centavos):** frase que as regras não entenderam; **ler receita médica por foto** (só transcreve, pede confirmação, nunca interpreta dose, fica no espaço pessoal); boleto por foto.
- **Nível 3 — Maestro:** só trabalho grande.
- **Avisos automáticos:** conta (esta semana / amanhã / hoje); remédio (15 min antes / agora); aniversário (este mês / esta semana / hoje).
- **Silêncio das 22h às 6h.** Lembretes com hora marcada (ex.: remédio) **furam o silêncio**; avisos de antecedência esperam até as 6h (interpretação registrada; o dono pode corrigir).
- Sem repetir aviso; tudo configurável por usuário; tudo nos logs.
- Rastreio de entregas: **cancelado**.

### Etapa 5 — Maestro · [detalhe](05_MAESTRO.md)
- Equipe: **planejador → executores (2+ em paralelo quando fizer sentido) → revisor obrigatório → entrega.**
- Trabalhos: relatório/análise de vendas, planilhas grandes, website, achar erro em código grande, integrar app a um produto, organizar diretório de pastas.
- Área **isolada e temporária** por trabalho; **limite de agentes** por trabalho.
- **Plano mostrado sempre**, em linguagem simples, e espera o OK.
- Usuário vê custo como **% da cota do mês**; o dono vê tokens e reais no painel de administração.
- Cota insuficiente: oferece versão mais simples ou esperar o próximo mês; nunca passa do limite sozinho.
- Publicar site e mexer em código (GitHub) são passos separados, com OK.

### Etapa 6 — Gateway de IA e custo · [detalhe](06_GATEWAY_E_CUSTO.md)
- Única porta para a IA. Tomadas: **Claude Code** (assinatura do dono, **só o dono**, testes e construção) e **API Anthropic** (para os demais, pronta e desligada até haver uso). Estrutura permite outros provedores no futuro.
- **Plano único** de contribuição (R$ 5–10/mês, sem lucro).
- **Secretário por regras e Haiku: ilimitados para o usuário**, sem cota e sem contador. Haiku tem só uma **trava invisível anti-abuso** (limite por minuto + teto diário alto) e **alerta ao dono** quando o gasto total passa de um valor.
- **Cota mensal só para o Maestro.**
- Todos os valores (cota, teto, alerta) **calculados por script** com preços oficiais.
- **A assinatura do dono não atende outras pessoas** (nem familiares): seria compartilhar a conta, com risco de bloqueio da ferramenta principal de construção.

### Etapa 7 — Logs e Central de Atividades · [detalhe](07_LOGS_E_ATIVIDADES.md)
- Central de Atividades em **linguagem simples** com botão **"ver detalhes"**.
- Falhas **sempre** aparecem como falhas, com o que fazer a seguir.
- Secretário explica ("o que o Maestro fez?", "por que falhou?", "por que me avisou?") **lendo os registros**, sem inventar.
- Por baixo: registro de **operação**, de **auditoria** (só inserção, protegido) e de **custo**; identificador único por operação; dono e espaço em tudo; nunca segredos; nunca conversa/documento inteiro.
- Painel de administração só do dono.

### Etapa 8 — Aplicativo · [detalhe](08_APP.md)
- Flutter existente. **Android (`.apk`, principal)** + **Windows (`.exe`, pela customização)**. **Sem iPhone. Sem web por agora.**
- App é **só tela**; fala só com a API. Avisos push do Android saem do servidor.
- `.exe` sem certificado (aviso "o Windows protegeu seu computador" → "Executar assim mesmo"). Atualização automática no app.
- Play Store e certificado: só na Fase B.

### Etapa 9 — Mãos locais · [detalhe](09_MAOS_LOCAIS.md)
- **O próprio app Windows é as mãos locais.** A nuvem manda o pedido; o app executa naquele PC.
- Construído **para todos** (cada PC pertence a um usuário), mas com **chave geral no painel de administração desligada**. Hoje só o PC do dono.
- Futuro: chave geral ligada **e** botão do usuário "permitir que o OrquestrIA use este PC".
- Cada um só comanda o próprio PC; ações perigosas pedem OK; apagar = Lixeira; pastas protegidas e limite de quantidade preservados.

### Etapa 10 — Integrações · [detalhe](10_INTEGRACOES.md)
- **1ª leva:** Google Agenda, Gmail, **Spotify** (API oficial, controlado pela nuvem — saiu das mãos locais; exige Premium).
- **Depois:** GitHub (para o Maestro mexer em código).
- **Cancelados:** Google Drive, Telegram, rastreio de entregas.
- Cada usuário conecta a **própria** conta, só com as permissões necessárias, e pode desconectar. Tokens protegidos no servidor.
- **Gmail:** e-mail é dado, nunca ordem; começa só lendo; enviar sempre pede OK.
- Google em modo de teste e app de desenvolvedor do Spotify: **grátis** e suficientes para a família.

---

## 9. Dinheiro: o que custa e quando

| Item | Agora (Fase A) | Observação |
|---|---|---|
| **Railway** | **Sim** — US$ 5/mês (com US$ 5 de uso incluídos) | Único gasto novo fixo. Limite de gasto configurado. |
| Supabase | Grátis | Plano gratuito basta para a família. |
| Assinatura Claude do dono | Já paga | Usada para construir e testar; não atende outros usuários. |
| API de IA (Haiku/Maestro dos outros usuários) | Só quando outros usarem IA | Coberta pela contribuição; Haiku sem cota, com trava; Maestro com cota. |
| App de teste Google (Agenda/Gmail) | Grátis | |
| App de desenvolvedor Spotify | Grátis | |
| Play Store | **Não** | Só Fase B (taxa única). |
| Certificado do Windows | **Não** | Só Fase B. |
| Verificação do Google / aprovação Spotify | **Não** | Só Fase B. |

**Rateio:** cada usuário contribui com R$ 5–10/mês; sem lucro por enquanto. **Números exatos de cota só por script**, com preços oficiais do dia.

---

## 10. Regras inegociáveis

1. **A IA propõe; o motor valida e executa.** A IA nunca aprova a própria ação nem muda as próprias permissões.
2. **Isolamento:** um usuário nunca vê dados de outro. Conferido no banco/servidor, **nunca só no app**.
3. **Todo registro tem dono e espaço.**
4. **Números só por script**, nunca de cabeça.
5. **Nada é concluído sem evidência.** Falhas nunca são escondidas.
6. **Conteúdo de e-mail, documento ou foto é dado, não ordem.**
7. **Segredos fora do código** (o repositório é público): chaves só em variáveis de ambiente do Railway/Supabase. Nunca nos logs.
8. **Ações sensíveis pedem OK**: enviar e-mail, publicar site, apagar/mover muitos arquivos, começar trabalho do Maestro.
9. **Apagar = Lixeira.**
10. **Assinatura do dono só para o dono.**
11. **Não reconstruir por reconstruir:** aproveitar o v3; preservar P0/P1/P2 sem mudar o significado sem análise.
12. **O sistema atual continua funcionando** enquanto o novo é construído ao lado.
13. **Saúde (receita, humor) é dado sensível (LGPD):** fica no espaço pessoal; compartilhar só por escolha do usuário; nunca interpretar dose nem diagnosticar.

---

## 11. Como construir: frentes e levas · [detalhe com pedidos prontos](11_FRENTES.md)

**Ferramenta:** só Claude Code. **Máximo 2 frentes ao mesmo tempo** (limite do plano Pro e capacidade de revisão do dono).

| Leva | Frente A | Frente B | Depende de |
|---|---|---|---|
| **0** | Renomeação para inglês + atualização do projeto (seção 12) | — | — |
| **1** | **F1 Corpo** (banco, fila, logs, login) | **F2 Gateway** (IA e cotas) | Leva 0 |
| **2** | **F3 Servidor e API** (Railway) | **F4 App** (Android e Windows) | F1 (F4 começa com API simulada) |
| **3** | **F5 Secretário** (regras, Haiku, avisos) | **F6 Maestro** (equipe com revisor) | F1, F2, F3 |
| **4** | **F7 Integrações** (Agenda, Gmail, Spotify) | **F8 Memória** (RAG) | F1, F3 (F8 também F5) |

**Regras das frentes:** cada uma na sua pasta e no seu ramo (`frente/<nome>`); não mexe fora; testes atuais não podem quebrar; tudo novo com teste; sem chaves no código; resumo final em português simples. A **F1 começa só lendo** e espera o OK do dono antes de alterar. **Entre levas, o dono revisa e junta os ramos.**

**Rotina em casa:** abrir duas sessões do Claude Code, colar os dois pedidos da leva, esperar terminarem, revisar, juntar, passar para a próxima leva.

---

## 12. Renomeação das pastas e atualização do projeto (Leva 0 — proposta)

Pedido do dono em 04/12/2026: trocar o nome das pastas **para inglês** (visão internacional) e atualizar o projeto inteiro (README, "About" do GitHub, tudo), **no que for possível**. Nomes aprovados.

### Nomes aprovados (pastas de primeiro nível, em inglês)
| Hoje | Novo | Motivo |
|---|---|---|
| `SECRETARIO_ENGINE/` | `server/` | Abriga Secretário **e** Maestro, Gateway e API; vai para o Railway. |
| `APP/` | `client/` | App Flutter (Android e Windows); evita confusão com a pasta interna `app/` do Python. |
| `modelo_biblioteca/` | `archive/` (até a F8 importar a memória) | Vault descartado. |
| `scripts/` | `scripts/` (já em inglês) | Remover scripts do Telegram (cancelado). |
| `docs/` | `docs/` (já em inglês) | |
| `planejamento/` | `planning/` | **Já feito em 04/12/2026.** |
| `OrquestrIA-v3.bat` | mantém | Atalho do dono. |

**Fica em português (por enquanto):** as subpastas internas do Python (`app/modulos`, `app/financas`, `app/lista`…) e os nomes dos arquivos. Renomeá-las mexe em centenas de importações dentro do código e não muda a vitrine do projeto; pode virar tarefa própria depois.

### Tamanho do trabalho (medido em 04/12/2026)
- `SECRETARIO_ENGINE` é citado em **248 arquivos**; `APP` em **122**; `scripts` em **42**; `modelo_biblioteca` em **3**.
- Scripts que **ligam o sistema no Windows** (`scripts/inicio_automatico.ps1`, `bandeja.ps1`, `painel.ps1`) usam esses caminhos. Errar aqui **para o sistema que a família já usa**.

### Por que fazer em casa, como Leva 0, antes da F1
- Todas as frentes dependem dos caminhos; renomear no meio delas gera conflito.
- Precisa ser testado **no Windows** (os scripts `.ps1` e o início automático não rodam neste servidor Linux).
- Depois de renomear, o dono precisa **atualizar a cópia do PC** e conferir se o sistema liga.

### O que a Leva 0 atualiza
- Pastas e **todas** as referências (código, testes, scripts, `.claude/settings.json`, `CLAUDE.md`, `LEIA-ME.md`).
- **README:** números reais de testes, nova arquitetura (nuvem, multiusuário), link para este plano; remover o que foi cancelado (Telegram, Vault como memória).
- **"About" do GitHub** (texto aprovado): *"OrquestrIA: Secretário e Maestro com IA, na nuvem, para família e pequenas equipes. A IA propõe; o Python decide, executa e prova."* **O dono troca à mão** (a sessão na nuvem não tem permissão para mudar configurações do repositório): na página do repositório, engrenagem ⚙️ ao lado de "About" → colar o texto → "Save changes".
- Pedidos das frentes (`11_FRENTES.md`) com os caminhos novos.
- O pedido pronto da Leva 0 está em [11_FRENTES.md](11_FRENTES.md#leva-0--renomeação-e-atualização-do-projeto).

---

## 13. Pendências consolidadas

| # | Pendência | Etapa | Quem decide |
|---|---|---|---|
| 1 | Trocar o "About" do GitHub à mão (texto aprovado na seção 12) | 12 | Dono |
| 2 | Confirmar preço do Railway no dia de assinar | 1 | Dono |
| 3 | Calcular por script: cota do Maestro, teto anti-abuso do Haiku, valor do alerta | 6 | F2 (script) + dono (aprova) |
| 4 | Confirmar interpretação do silêncio (lembretes com hora furam; antecedência espera às 6h) | 4 | Dono |
| 5 | Importar ou não o Vault atual para a memória do dono | 2 | Dono |
| 6 | Escolher modelo de embeddings gratuito | 2 | F8 |
| 7 | Retenção dos registros (quanto tempo guardar) | 7 | Dono, com recomendação |
| 8 | Mecanismo de atualização automática do `.apk` e `.exe` | 8 | F4 |
| 9 | Listar ações locais atuais que migram para o app Windows | 9 | F4 / F3 |
| 10 | Conferir limite de usuários do modo desenvolvedor do Spotify | 10 | F7 |
| 11 | Destino do código do Telegram (desligar ou remover) | 10 | Leva 0 / F1 |
| 12 | Corrigir as 3 falhas de teste de ambiente (confirmar no Windows) | 3 | Leva 0 |

---

## 14. Riscos e como estão cobertos

| Risco | Cobertura |
|---|---|
| Esgotar o limite do plano Pro com muitas frentes | Máximo 2 frentes por vez. |
| Quebrar o sistema que a família já usa | Novo construído ao lado; troca só quando pronto; Leva 0 testada no Windows. |
| Gasto de IA fora de controle | Gateway: cota do Maestro, trava anti-abuso do Haiku, alerta ao dono, limite no Railway e na API. |
| Vazamento entre usuários | Dono/espaço em tudo; row level security no banco; checagem no servidor. |
| Chave vazada (repositório público) | Segredos só em variáveis de ambiente; nunca no código nem nos logs. |
| E-mail ou documento "mandando" a IA fazer algo | Conteúdo é dado, não ordem; ações sensíveis pedem OK. |
| Bloqueio da conta Claude do dono | Assinatura só para o dono; outros usam API. |
| Dado de saúde exposto | Espaço pessoal; compartilhar só por escolha; sem interpretação médica. |
| Agentes se atropelando | Cada frente numa pasta e num ramo; revisão do dono entre levas. |

---

## 15. O que fica para a Fase B (pública)

Play Store; certificado do Windows; verificação de segurança do Google (Gmail); aprovação do Spotify; termos de uso e política de privacidade (LGPD); cadastro e recuperação de conta; suporte; planos diferentes de contribuição; aba FAMÍLIA com telas de convite; mãos locais para todos (ligar a chave geral); integração com GitHub; outros provedores de IA; personalização visual completa com IA (temas como configurações validadas, nunca código gerado); testes de carga e de segurança.

---

## 16. Glossário para leigo

| Termo | O que é |
|---|---|
| **API** | A "porta de entrada" do servidor: a lista de pedidos que o app pode fazer. |
| **Banco de dados** | O "arquivo" organizado onde ficam os dados. |
| **Supabase** | Serviço que dá banco de dados, login e armazenamento de arquivos prontos. |
| **Railway** | Serviço que aluga um computador na nuvem e publica o código direto do GitHub. |
| **Nuvem** | Computadores de empresas, ligados 24h, acessados pela internet. |
| **Gateway de IA** | A única porta por onde o sistema fala com a IA; conta e limita o gasto. |
| **Token** | A "unidade de cobrança" da IA (pedaços de texto). |
| **Cota** | Quanto de IA (Maestro) cada usuário pode usar no mês. |
| **Haiku / Opus** | Modelos de IA da Anthropic: Haiku é leve e barato; Opus é forte e caro. |
| **RAG** | Memória pesquisável: a IA recebe só os trechos que importam, não tudo. |
| **Row level security** | Regra dentro do banco que impede um usuário de ler linhas de outro. |
| **Ramo (branch)** | Uma cópia paralela do código onde uma frente trabalha sem atrapalhar as outras. |
| **Frente / leva** | Frente = um pedaço do trabalho para um agente; leva = grupo de frentes que rodam juntas. |
| **`.apk` / `.exe`** | Arquivo de instalação do app no Android / no Windows. |
| **Push** | Notificação que aparece no celular. |
| **Mãos locais** | O app Windows executando ações no próprio PC do usuário. |
| **P0/P1/P2** | Níveis de permissão do OrquestrIA (o que pode ser feito sozinho e o que pede OK). |
| **LGPD** | Lei brasileira de proteção de dados pessoais. |

---

## 17. Histórico de decisões

| Data | Decisão |
|---|---|
| 03/12/2026 | Tudo na nuvem; Railway + Supabase gratuito; PC vira mãos locais opcionais. |
| 03/12/2026 | Assinatura Claude só para o dono; demais usam API com teto. |
| 03/12/2026 | Banco no Supabase; dono e espaço em tudo; Vault descartado; memória com RAG. |
| 03/12/2026 | Login Supabase; só espaço pessoal agora; aba FAMÍLIA futura (dono/membro/leitor). |
| 03/12/2026 | Secretário em três níveis; avisos de conta, remédio e aniversário; silêncio 22h–6h. |
| 04/12/2026 | Maestro como equipe com revisor obrigatório; plano sempre com OK; custo em % da cota. |
| 04/12/2026 | Plano único; Secretário e Haiku ilimitados (trava invisível); cota só para o Maestro. |
| 04/12/2026 | Central de Atividades simples com "ver detalhes". |
| 04/12/2026 | App Android + Windows; sem iPhone e sem web por agora. |
| 04/12/2026 | Mãos locais no app Windows, construídas para todos, chave geral desligada. |
| 04/12/2026 | Integrações: Agenda, Gmail, Spotify; Drive, Telegram e rastreio cancelados. |
| 04/12/2026 | Frentes: só Claude Code, 2 por vez, 4 levas; ordem aprovada. |
| 04/12/2026 | Pastas em inglês (server, client, archive, planning); "About" novo; renomeação grande vira Leva 0 em casa. |
