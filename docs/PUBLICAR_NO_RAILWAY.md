---
titulo: Publicar o servidor do OrquestrIA no Railway
tipo: passo-a-passo
frente: F3
atualizado: 2026-12-06
---

# Publicar o servidor do OrquestrIA no Railway (passo a passo para quem não programa)

O servidor é o "cérebro na nuvem": recebe as mensagens do app, roda o Secretário, guarda tudo no Supabase e manda o
aviso no celular. Ele fica ligado 24 horas, mesmo com o seu PC desligado.

> **Antes de começar, leia:**
> - Os nomes dos botões do Railway e do Supabase mudam de vez em quando. Se um nome não bater, procure o mais
>   parecido na mesma tela.
> - **Preço:** o Railway cobra por uso. Confira o preço do plano **Hobby** na página de preços no dia
>   (railway.com/pricing). Este documento não traz valor porque o preço muda.
> - **Nenhuma chave vai para o GitHub nem para o Vault.** As chaves ficam só nas "Variables" do Railway.

---

## Parte 1 — Preparar o Supabase (fazer ANTES do Railway)

No site do Supabase, abra o seu projeto e vá em **SQL Editor > New query**. Para cada arquivo abaixo, abra o
arquivo da pasta `SECRETARIO_ENGINE/nuvem/`, copie **tudo**, cole e clique em **Run**. Nesta ordem:

1. `005_dispositivos.sql` (se ainda não rodou: é a tabela dos celulares para o aviso)
2. `010_corpo.sql`
3. `011_maos_locais.sql`
4. `012_secretario.sql` (lembretes, contas, compras, aniversários, notas e avisos)
5. `013_integracoes.sql` (contas Google e Spotify de cada pessoa, cifradas)
6. `014_maestro_entregas.sql`, `015_memoria.sql` e `017_custo_por_papel.sql` (custo de IA por papel, para a cota)
7. `018_aprendizado.sql`, `019_licoes_maestro.sql` e `020_iniciativas.sql` (aprendizado da noite, lições do Maestro
   e iniciativas no horário; rode depois do `015`)
8. `016_permissoes.sql` (**sempre por último**: libera as tabelas para o servidor e o app; sem ele o Railway mostra `permission denied for table pedidos`)

Cada um pode rodar de novo sem estragar nada. Se aparecer erro vermelho, pare e mande o print.

### Anote 4 informações do Supabase (vão para o Railway)

| O que | Onde achar no Supabase | Nome da variável no Railway |
|---|---|---|
| Endereço do projeto | **Project Settings > API** (ou **Data API**): "Project URL", começa com `https://` e termina em `.supabase.co` | `SUPABASE_URL` |
| Chave pública | **Project Settings > API Keys**: a chave `anon`/`public` (nas versões novas, "publishable") | `SUPABASE_CHAVE_PUBLICA` |
| Chave secreta | Mesma tela: a chave `service_role` (nas versões novas, "secret"). **É segredo: nunca mande por mensagem nem cole em arquivo.** | `SUPABASE_CHAVE_SERVICO` |
| O seu número de usuário (você é o administrador) | **Authentication > Users**: clique no seu e-mail e copie o **User UID** (formato `xxxxxxxx-xxxx-...`) | `ORQUESTRIA_ADMIN_ID` |

## Parte 2 — (Opcional) Aviso no celular: a conta do Firebase

Sem isto o servidor funciona, só não manda aviso no celular (o log diz "aviso no celular: desligado").

1. No console do Firebase, abra o projeto do app > engrenagem **Configurações do projeto > Contas de serviço** >
   **Gerar nova chave privada**. Baixa um arquivo `.json`. Guarde em `C:/Users/SeuUsuario/.orquestria/` (fora do Drive).
2. Transforme o arquivo em texto "base64". No Windows, abra o **PowerShell** e cole (trocando o caminho):

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\Users\SeuUsuario\.orquestria\conta-firebase.json")) | Set-Clipboard
```

3. O texto foi para a área de transferência. Ele vai na variável `FIREBASE_CONTA_JSON_B64` (Parte 3). Não cole em
   nenhum outro lugar.

## Parte 3 — Criar o servidor no Railway

1. Entre em **railway.com** e crie a conta (pode entrar com o GitHub).
2. Escolha o plano **Hobby** (confira o preço no dia).
3. **Ligue o limite de gasto agora, antes de tudo:** no menu da sua área de trabalho (workspace), abra **Usage** e
   clique em **Set Usage Limits**. Ponha um **alerta por e-mail** e um **limite rígido (hard limit)** de "Compute".
   Ao bater o limite rígido, o Railway desliga o servidor sozinho, e a conta não passa disso.
4. Clique em **New Project > Deploy from GitHub repo** e escolha o repositório do OrquestrIA. Se pedir, autorize o
   Railway a ver o repositório.
5. Clique no serviço criado > **Settings**:
   - **Root Directory** (em "Source"): escreva `SECRETARIO_ENGINE`. O Railway acha o `Dockerfile` sozinho ali.
   - **Healthcheck Path** (em "Deploy"): escreva `/vivo`.
   - **Restart Policy** (em "Deploy"): escolha **On Failure** (religar se cair).
   - O arquivo `SECRETARIO_ENGINE/railway.json` já traz essas mesmas escolhas. Se o Railway pedir o caminho dele
     ("Config file" / "Railway Config File"), use `/SECRETARIO_ENGINE/railway.json`. Se não pedir, as escolhas
     feitas à mão acima valem do mesmo jeito.
6. Aba **Variables** > **New Variable**. Crie uma por uma (nome à esquerda, valor à direita):

| Nome | Valor |
|---|---|
| `SUPABASE_URL` | o "Project URL" da Parte 1 |
| `SUPABASE_CHAVE_PUBLICA` | a chave pública da Parte 1 |
| `SUPABASE_CHAVE_SERVICO` | a chave secreta da Parte 1 |
| `ORQUESTRIA_ADMIN_ID` | o seu User UID da Parte 1 |
| `FIREBASE_CONTA_JSON_B64` | (opcional) o texto da Parte 2 |
| `ORQUESTRIA_CHAVE_COFRE`, `ORQUESTRIA_URL_PUBLICA`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` | (opcional) Google e Spotify: ver `docs/CONECTAR_GOOGLE_E_SPOTIFY.md` |

   A `PORT` **não** precisa criar: o Railway põe sozinho. Ao salvar, o Railway publica de novo.
7. **Settings > Networking > Generate Domain**. Aparece um endereço tipo `https://algumacoisa.up.railway.app`.
   Esse endereço vai no app (o parceiro da F4 coloca).

## Parte 3b — Ligar a IA, o Maestro e a memória (junção da Frente B)

Sem esta parte o servidor funciona do mesmo jeito, só com as regras do Secretário. Com ela, ligam: frase difícil e
leitura de foto pelo Haiku (F5 pelo Gateway, F2), o **Maestro em equipe** (F6) e, se quiser, a **memória** (F8).

1. **Os números da cota (nunca de cabeça):** no PC, na pasta `SECRETARIO_ENGINE`, copie
   `app/gateway/parametros_cota.exemplo.json` para `parametros_cota.json`, preencha com os preços oficiais do dia e
   rode `python -m app.gateway.calcular_cota --entrada parametros_cota.json`. Ele imprime o trecho pronto.
2. Copie `app/gateway/gateway.exemplo.toml`, cole o trecho do script no lugar dos zeros e, para ligar a API paga,
   troque `api_ligada = false` por `true` e preencha os nomes dos modelos (`[modelos_api]`) com os da documentação.
3. Copie `app/gateway/precos.exemplo.json` e ponha os preços oficiais do dia.
4. No Railway, aba **Variables**, crie:

| Nome | Valor |
|---|---|
| `ORQUESTRIA_GATEWAY_TOML` | o **texto inteiro** do `gateway.toml` do passo 2 (cole tudo) |
| `ORQUESTRIA_PRECOS_JSON` | o **texto inteiro** do `precos.json` do passo 3 |
| `CLAUDE_CODE_OAUTH_TOKEN` | o token da sua **assinatura** (ver "Sem API paga" abaixo). Atende **só você** |
| `ANTHROPIC_API_KEY` | a chave da API da Anthropic (só se `api_ligada = true`) |
| `ORQUESTRIA_MEMORIA` | (opcional) `ligada` para ligar a memória com RAG |

   - **Sem API paga (só a assinatura):** no seu PC, abra o terminal e rode `claude setup-token`. Abre o navegador,
     você entra na sua conta do Claude e aparece um token (começa com `sk-ant-oat01-`; vale 1 ano). Cole esse token na
     variável `CLAUDE_CODE_OAUTH_TOKEN` do Railway. Não mande o token por chat para ninguém, nem para o Claude.
     A imagem do servidor já traz o programa `claude`.
   - **A assinatura atende só você** (o `ORQUESTRIA_ADMIN_ID`). Os outros usuários continuam recebendo "a IA ainda não
     está liberada" até a API paga ser ligada (`api_ligada = true` e `ANTHROPIC_API_KEY`).
   - O uso pelo servidor gasta o mesmo limite da sua assinatura que você usa no PC.
   - **Memória:** na primeira vez, o servidor baixa o modelo de embeddings (alguns minutos e uns 300 MB de RAM a
     mais). Se o Railway reclamar do healthcheck nesse primeiro deploy, aumente o tempo do healthcheck ou ligue a
     memória depois que o resto estiver estável.
5. No log, procure: sem estas variáveis aparece `Gateway de IA desligado`; com variável errada o deploy falha com
   `Configuração inválida: Gateway de IA: …` (a frase diz o que falta).
6. **Usar o Maestro pelo app:** mande `/maestro monte o checklist de abertura da loja` (ou "Maestro, …"). O plano
   aparece em **Aprovações** com "~N% da sua cota". Executar sempre pede o seu OK. Os arquivos prontos saem em
   `GET /v1/pedidos/{id}/entregas` (link que vale 10 minutos).

## Parte 3c — Aprendizado da noite (06/12/2026)

Não precisa de variável nova: liga sozinho quando a IA está ligada (Parte 3b). Às 23:30 (Brasília) o servidor lê as
conversas do dia de cada pessoa, aprende o jeito dela e faz sugestões, que aparecem no app (lâmpada no topo).
Confira só três coisas:
- **`ORQUESTRIA_PRECOS_JSON`** tem o `sonnet` com os preços oficiais do dia (com zero, o Gateway recusa).
- Com a API paga ligada, o `[modelos_api]` do `ORQUESTRIA_GATEWAY_TOML` tem o `sonnet` preenchido.
- **`ORQUESTRIA_MEMORIA=ligada`**: sem ela, os fatos aprendidos e as lições do Maestro ficam de fora (o resto
  funciona).

Para mudar o padrão (opcional): `ORQUESTRIA_APRENDIZADO_HORA` (ex.: `23:30`), `ORQUESTRIA_APRENDIZADO_FUSO`
(ex.: `America/Sao_Paulo`), `ORQUESTRIA_APRENDIZADO_MODELO` (ex.: `sonnet`; precisa ter preço) e
`ORQUESTRIA_APRENDIZADO=desligado` para desligar.

## Lista completa das variáveis do Railway

As variáveis ficam guardadas no Railway: código novo **não** muda nem apaga nenhuma. Só crie as que ainda não
estão lá. Nenhum valor desta lista vai para o GitHub nem para o Vault.

| Variável | Precisa? | O que é / onde achar |
|---|---|---|
| `SUPABASE_URL` | sim | Parte 1 |
| `SUPABASE_CHAVE_PUBLICA` | sim | Parte 1 |
| `SUPABASE_CHAVE_SERVICO` | sim (segredo) | Parte 1 |
| `ORQUESTRIA_ADMIN_ID` | sim | Parte 1 (o seu User UID) |
| `FIREBASE_CONTA_JSON_B64` | aviso no celular | Parte 2 (segredo) |
| `ORQUESTRIA_URL_PUBLICA` | Google e Spotify | o endereço do servidor, sem `/` no fim |
| `ORQUESTRIA_CHAVE_COFRE` | Google e Spotify | segredo; `docs/CONECTAR_GOOGLE_E_SPOTIFY.md`, Parte 1 |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google | mesmo documento, Parte 2 (o "secret" é segredo) |
| `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` | Spotify | mesmo documento, Parte 3 (o "secret" é segredo) |
| `ORQUESTRIA_GATEWAY_TOML` | IA ligada | Parte 3b (o texto inteiro do `gateway.toml`) |
| `ORQUESTRIA_PRECOS_JSON` | IA ligada | Parte 3b (o texto inteiro do `precos.json`, com o `sonnet`) |
| `CLAUDE_CODE_OAUTH_TOKEN` | IA pela assinatura | Parte 3b (segredo; atende só você) |
| `ANTHROPIC_API_KEY` | IA pela API paga | Parte 3b (segredo; só com `api_ligada = true`) |
| `ORQUESTRIA_MEMORIA` | memória e lições | `ligada` |
| `ORQUESTRIA_MEMORIA_MODELO` | não | troca o modelo da memória (deixe sem) |
| `ORQUESTRIA_CLAUDE_TIMEOUT_S` | não | tempo máximo da assinatura por chamada, em segundos (padrão 300) |
| `ORQUESTRIA_APRENDIZADO`, `_HORA`, `_FUSO`, `_MODELO` | não | Parte 3c |
| `ORQUESTRIA_CONFIG_NUVEM`, `ORQUESTRIA_GATEWAY_ARQUIVO`, `ORQUESTRIA_PASTA_TMP` | não | caminhos de arquivo; o padrão já serve |
| `PORT` | não criar | o Railway põe sozinho |

As variáveis `SUPABASE_EMAIL`, `SUPABASE_SENHA`, `SUPABASE_SECRET_KEY` e `FIREBASE_CONTA_SERVICO` são do PC (arquivo
`.env`), não do Railway.

## Parte 4 — Conferir que está vivo

1. No navegador, abra `https://SEU-ENDERECO/vivo`. Tem que aparecer: `{"ok":true,"versao":"..."}`.
2. Abra `https://SEU-ENDERECO/v1/eu`. Tem que aparecer `"codigo":"sem_login"`. Isso é **bom**: sem login, ninguém
   entra.
3. No Railway, aba **Deployments > View Logs**. Procure:
   - `laço do motor na nuvem ligado` → o motor está rodando.
   - `aviso no celular: ligado` (ou `desligado (falta FIREBASE_CONTA_JSON_B64…)`, se pulou a Parte 2).
   - Se aparecer `Banco indisponível`, confira `SUPABASE_URL` e `SUPABASE_CHAVE_SERVICO`.
   - Se aparecer `faltam variáveis de ambiente: …`, falta criar a variável com aquele nome.

## Parte 5 — Usar pelo PC enquanto o app não fica pronto (painel)

1. Na pasta `scripts`, dois cliques em **`Painel_Nuvem.bat`**. Abre uma página no navegador.
2. Só na primeira vez: endereço do servidor (Railway), endereço do Supabase, chave **pública**, e-mail e senha do
   app. A senha vai direto para o Supabase e não fica guardada; fica só a sessão renovável em
   `~/.orquestria/painel_nuvem.json` (no seu usuário do Windows, fora do Vault). Das próximas vezes abre direto.
3. Abas: **Conversa** (fala com o Secretário; pedido que precisa de OK mostra os botões), **Aprovações** (o número
   vermelho = quantos esperam o seu OK; planos do Maestro com "~N% da sua cota"; depois de aprovar, o resultado e os
   arquivos aparecem em "Acompanhando") e **Saúde**.
4. **Saúde** (só o administrador): mostra o que está ligado no servidor e tem o botão **Testar o Haiku**, que faz
   uma chamada curta de verdade. Resposta "✅ O Haiku respondeu ok" = IA funcionando. Assim você confere sem abrir o
   log do Railway. (Rotas novas: `GET /v1/admin/saude` e `POST /v1/admin/testar_ia`, no máximo 5 testes por minuto.)
5. A página só atende este PC e só fala com as rotas do app (lista fechada no `painel_nuvem.py`). "Sair" apaga a sessão.

## O que já funciona na nuvem e o que ainda não

- **Já funciona:** mandar mensagem pelo app e receber resposta, aprovar ou recusar pedido, Central de Atividades,
  aviso no celular, cadastro do PC e fila de trabalho do PC (o app Windows busca o trabalho; a nuvem nunca chama o PC);
  lembretes, remédios, contas (com linha digitável), compras, aniversários, notas e os avisos no horário (F5);
  Google Agenda, Gmail só leitura e Spotify de cada pessoa (F7, se as variáveis do Google/Spotify estiverem criadas).
- **Com a Parte 3b:** leitura de foto e "entender frase difícil" (Gateway, F2), o Maestro em equipe com revisor e
  entregas (F6) e a memória das notas como contexto do Maestro (F8).
- **No navegador:** a página `/web` do próprio servidor (Conversa, Aprovações, Saúde). Ver `docs/PUBLICAR_NA_WEB.md`.
- **Ainda não:** rotinas; telas de ver/apagar a memória e as preferências; botão de baixar entregas no app.

## Se der errado

- **Deploy falhou no "healthcheck":** abra os logs. Quase sempre é variável faltando ou com espaço sobrando.
- **Desligar tudo:** no serviço, no fim da página **Settings**, a opção de apagar o serviço remove o servidor (os dados ficam no
  Supabase). Para só pausar, baixe o limite de gasto.
- **Trocar uma chave (vazou, por exemplo):** gere outra no Supabase/Firebase, troque na aba **Variables**. O
  Railway publica de novo sozinho.
