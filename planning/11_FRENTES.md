---
titulo: Frentes de código — ordem e pedidos prontos
status: proposta (aguardando OK do dono)
data: 2026-12-04
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Índice](00_INDICE.md)
---

# Frentes de código

Ferramenta: **só Claude Code**. Limite do plano → **no máximo 2 frentes rodando ao mesmo tempo** (3 só se o limite permitir).

## Regras para todas as frentes
1. Cada frente trabalha **só na sua pasta** e no **seu ramo** (`frente/<nome>`). Não mexe fora.
2. Precisa mudar algo de outra frente? **Não muda**: escreve o pedido no resumo final.
3. **Os testes atuais não podem quebrar** (base em 03/12/2026: 1.338 passando, 3 falhas de ambiente Linux, 31 pulados). Toda coisa nova vem com teste.
4. **O sistema atual continua funcionando** enquanto o novo é construído (já tem gente usando). O novo caminho é construído **ao lado**; a troca acontece só quando estiver pronto e testado.
5. Nada de segredo no código: chaves vão em variáveis de ambiente (Railway/Supabase), nunca no repositório (ele é público).
6. Ao terminar: resumo em português simples para o dono + o que ficou pendente.
7. Leitura obrigatória antes de começar: `planning/00_INDICE.md` e os arquivos de etapa citados no pedido.

## Ordem (levas)

| Leva | Frentes (em paralelo) | Depende de |
|---|---|---|
| **1** | **F1 Corpo** + **F2 Gateway** | — |
| **2** | **F3 Servidor e API** + **F4 App** | F1 (F4 começa com API simulada) |
| **3** | **F5 Secretário** + **F6 Maestro** | F1, F2, F3 |
| **4** | **F7 Integrações** + **F8 Memória (RAG)** | F1, F3 (F8 também F5) |

Entre uma leva e outra: o dono revisa e junta os ramos no principal (pode pedir ajuda ao Claude Code para isso).

---

## Leva 0 — Renomeação e atualização do projeto

**Roda sozinha, em casa, antes da Leva 1.** Precisa do Windows para testar.

**Pedido para colar:**
> Você é a **Leva 0** do OrquestrIA. Leia `planning/00_INDICE.md` e a seção 12 de `planning/PLANO_MESTRE.md`. Trabalhe no ramo `frente/renomeacao`.
> (1) Renomeie com `git mv`: `SECRETARIO_ENGINE/` → `server/`, `APP/` → `client/`, `modelo_biblioteca/` → `archive/`. Não renomeie subpastas internas do Python nem arquivos.
> (2) Atualize **todas** as referências aos nomes antigos: código, testes, `scripts/` (principalmente `inicio_automatico.ps1`, `bandeja.ps1`, `painel.ps1`), `.claude/settings.json`, `CLAUDE.md`, `LEIA-ME.md`, `docs/`, `.gitignore`, `OrquestrIA-v3.bat` e os pedidos das frentes em `planning/11_FRENTES.md`. Confira com uma busca que não sobrou nenhuma referência antiga.
> (3) Reescreva o `README.md`: em inglês no topo (resumo curto para visitantes internacionais) e português no corpo; números reais de testes (rode-os); a nova arquitetura (nuvem, multiusuário, Railway + Supabase) com link para `planning/PLANO_MESTRE.md`; remova o que foi cancelado (Telegram como canal, Vault como memória).
> (4) Rode todos os testes e mostre o placar antes e depois. Os 3 testes que falham só no Linux devem passar no Windows — confirme.
> (5) Me dê o passo a passo **para leigo** de como atualizar a cópia do meu PC e conferir se o sistema liga (início automático, bandeja, painel). Não junte ao ramo principal sem meu OK.

> **Depois da Leva 0:** nos pedidos abaixo, `SECRETARIO_ENGINE/` passa a ser `server/` e `APP/` passa a ser `client/` (a própria Leva 0 atualiza este arquivo).

---

## F1 — Corpo (banco, fila, logs, login) · Leva 1

**Constrói:** o coração multiusuário. Tira o estado dos arquivos JSON e põe no Supabase, com dono e espaço em tudo.

**Pedido para colar:**
> Você é a frente **F1 — Corpo** do OrquestrIA. Leia `planning/00_INDICE.md`, `02_BANCO_E_MEMORIA.md`, `03_LOGIN_E_ESPACOS.md` e `07_LOGS_E_ATIVIDADES.md`. Trabalhe no ramo `frente/corpo`, só em `SECRETARIO_ENGINE/app/core/` e `SECRETARIO_ENGINE/nuvem/`.
> **Passo 1 (só leitura):** audite `state_manager.py`, `contracts.py`, `permissions.py`, `idempotency.py`, `workers/queue.py` e `workers/recovery.py` e me entregue um resumo do que será preservado, adaptado ou substituído. Espere meu OK.
> **Passo 2:** crie as migrações SQL do Supabase para: espaços (pessoal criado no 1º login), fila de pedidos com estados, registro de operação, auditoria (só inserção, sem alterar) e custo. Toda tabela com `dono` e `espaco` e row level security. Papéis da aba FAMÍLIA (dono/membro/leitor) só na estrutura, sem telas.
> **Passo 3:** crie um armazenamento de estado no Supabase que siga a mesma interface do `state_manager.py` atual, para o motor trocar de um para o outro por configuração. Preserve contratos Pydantic, P0/P1/P2, idempotência e recuperação.
> Não quebre os testes existentes; escreva testes novos. Não coloque chaves no código. No fim, explique em português simples o que foi feito.

## F2 — Gateway de IA e cotas · Leva 1

**Constrói:** a única porta para a IA, com as tomadas, a cota do Maestro e a trava anti-abuso do Haiku.

**Pedido para colar:**
> Você é a frente **F2 — Gateway** do OrquestrIA. Leia `planning/00_INDICE.md`, `05_MAESTRO.md` e `06_GATEWAY_E_CUSTO.md`. Trabalhe no ramo `frente/gateway`, só na pasta nova `SECRETARIO_ENGINE/app/gateway/` (e seus testes).
> Crie o Gateway: (1) tomadas de provedor intercambiáveis — "Claude Code" (só o dono) e "API Anthropic" (pronta, desligada por configuração); (2) contagem de tokens e custo por chamada, por usuário; (3) cota mensal **só para o Maestro**, com estimativa em % da cota antes de começar; (4) Haiku e Secretário sem cota, mas com trava invisível anti-abuso (limite por minuto + teto diário) e alerta ao dono acima de um valor configurável; (5) registro de cada chamada por uma interface de log simples (a F1 vai ligar no banco depois — use um registro falso nos testes).
> Leia como os agentes atuais chamam a IA (`app/agents/claude_cli.py`, `haiku.py`, `maestro.py`) para o Gateway servir a eles, **sem alterar esses arquivos** agora.
> Escreva um script que calcule a cota com os preços oficiais da API (preços como parâmetros, nunca de cabeça). Sem chaves no código. No fim, explique em português simples.

## F3 — Servidor na nuvem e API · Leva 2

**Constrói:** o motor rodando no Railway 24h, e a lista de pedidos que o app pode fazer.

**Pedido para colar:**
> Você é a frente **F3 — Servidor e API** do OrquestrIA. Leia `planning/00_INDICE.md`, `01_INFRAESTRUTURA.md`, `08_APP.md` e `09_MAOS_LOCAIS.md`. A F1 (Corpo) já foi juntada ao principal. Trabalhe no ramo `frente/servidor`, em `SECRETARIO_ENGINE/app/api/` e nos arquivos de publicação (Dockerfile/config do Railway).
> (1) Escreva o contrato da API em `docs/api/` **primeiro** (login via Supabase, enviar pedido, ver estado, aprovar/recusar, Central de Atividades, avisos, cadastro de PC para mãos locais). (2) Implemente a API no servidor, sempre conferindo dono/espaço no servidor. (3) Prepare a publicação no Railway com variáveis de ambiente e limite de gasto documentado. (4) Avisos push do Android (já existem em `app/nuvem/aviso_push.py`) passam a sair do servidor. (5) Mãos locais: chave geral no admin (desligada), PC cadastrado por usuário.
> Sem chaves no código. Não quebre testes. No fim, me dê o passo a passo **para leigo** de como publicar no Railway.

## F4 — App (Android e Windows) · Leva 2

**Constrói:** as telas, usando a API (simulada até a F3 terminar).

**Pedido para colar:**
> Você é a frente **F4 — App** do OrquestrIA. Leia `planning/00_INDICE.md`, `08_APP.md`, `07_LOGS_E_ATIVIDADES.md`, `05_MAESTRO.md` e `09_MAOS_LOCAIS.md`, e o contrato da API em `docs/api/` (se ainda não existir, combine comigo antes). Trabalhe no ramo `frente/app`, só em `APP/`.
> Telas: login (Supabase), conversa com o Secretário, Central de Atividades (linguagem simples + "ver detalhes"), aprovação do plano do Maestro com custo em % da cota, lista/lembretes/contas. Use uma **API simulada** até o servidor ficar pronto. Android (`.apk`) e Windows (`.exe`). No Windows: botão "permitir que o OrquestrIA use este PC" (mãos locais) e aviso de versão nova. App é só tela: nenhuma regra de segurança fica nele. No fim, explique como gerar o `.apk` e o `.exe`.

## F5 — Secretário e avisos · Leva 3

**Pedido para colar:**
> Você é a frente **F5 — Secretário** do OrquestrIA. Leia `planning/00_INDICE.md` e `04_SECRETARIO.md`. Corpo, Gateway e Servidor já estão no principal. Trabalhe no ramo `frente/secretario`, em `SECRETARIO_ENGINE/app/agents/` (parte do Secretário) e nos módulos de lista, lembretes, contas, aniversários e rotinas.
> (1) Nível 1 por regras: anotar, lembrete, rotina, aniversário, compras, contas (linha digitável lida por Python). (2) Nível 2 pelo Gateway (Haiku): frase confusa, ler receita médica por foto (só transcreve, pede confirmação, nunca interpreta dose), boleto por foto. (3) Avisos: conta (semana/amanhã/hoje), remédio (15 min/agora), aniversário (mês/semana/hoje); silêncio 22h–6h, mas lembrete com hora marcada fura o silêncio; aviso de antecedência espera até 6h; sem repetir aviso. Tudo por usuário, tudo nos logs. Reaproveite o código atual dos módulos. No fim, explique em português simples.

## F6 — Maestro na nuvem · Leva 3

**Pedido para colar:**
> Você é a frente **F6 — Maestro** do OrquestrIA. Leia `planning/00_INDICE.md` e `05_MAESTRO.md`. Corpo, Gateway e Servidor já estão no principal. Trabalhe no ramo `frente/maestro`, em `SECRETARIO_ENGINE/app/agents/maestro.py` e `workers/tarefas_maestro.py` (e arquivos novos da pasta do Maestro).
> Monte a equipe: planejador → executores (2+ em paralelo quando fizer sentido) → revisor obrigatório → entrega. Cada trabalho numa área temporária isolada; limite de agentes por trabalho; plano mostrado sempre com custo em % da cota e espera do OK; números sempre por script. Arquivos entregues vão para o armazenamento do Supabase. Toda chamada de IA passa pelo Gateway. Trabalho com pastas do PC vira pedido às mãos locais. No fim, explique em português simples.

## F7 — Integrações (Agenda, Gmail, Spotify) · Leva 4

**Pedido para colar:**
> Você é a frente **F7 — Integrações** do OrquestrIA. Leia `planning/00_INDICE.md` e `10_INTEGRACOES.md`. Trabalhe no ramo `frente/integracoes`, só em `SECRETARIO_ENGINE/app/integrations/`.
> Adapte Google Agenda e Gmail (`calendar.py`, `gmail.py`, `google_auth.py`) para **cada usuário conectar a própria conta**, com tokens guardados protegidos no servidor. Gmail: só leitura no início; enviar pede OK; conteúdo de e-mail é dado, nunca ordem. Crie a integração Spotify pela API oficial, controlada pela nuvem, por usuário (exige Premium). Usuário pode desconectar. Tudo nos logs, sem tokens. No fim, me dê o passo a passo **para leigo** de criar o app de teste no Google e no Spotify (ambos grátis).

## F8 — Memória com RAG · Leva 4

**Pedido para colar:**
> Você é a frente **F8 — Memória** do OrquestrIA. Leia `planning/00_INDICE.md` e `02_BANCO_E_MEMORIA.md`. Trabalhe no ramo `frente/memoria`, em `SECRETARIO_ENGINE/app/memory/` e numa migração SQL nova.
> Crie a memória pesquisável no Supabase com pgvector: cada trecho com dono e espaço, busca que nunca devolve trechos de outro usuário, memória de preferências usada pelo Secretário para tomar iniciativa. Escolha um modelo de embeddings **gratuito** que rode no servidor e justifique. Crie um importador opcional, de uso único, do Vault do Obsidian do dono. No fim, explique em português simples.
