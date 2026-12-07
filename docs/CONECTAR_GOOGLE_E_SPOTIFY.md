---
titulo: Conectar Google (Agenda e Gmail) e Spotify no servidor
data: 2026-12-04
relacionados: [Publicar no Railway](PUBLICAR_NO_RAILWAY.md), [Contrato da API](api/CONTRATO.md), [Plano F7](../planning/frentes/F7_INTEGRACOES.md)
---

# Conectar Google e Spotify — passo a passo para quem não é programador

Depois disto, **cada pessoa da família** toca em "Conectar" no app e liga a **própria** conta Google e Spotify.
O servidor guarda a conexão **cifrada**; ninguém (nem o app) consegue ler. Você faz isto **uma vez só**.

Tudo aqui é **grátis**. Você vai criar 6 variáveis no Railway (aba **Variables** do serviço):

| Variável | De onde vem |
|---|---|
| `ORQUESTRIA_URL_PUBLICA` | o endereço do servidor, ex.: `https://algumacoisa.up.railway.app` (sem `/` no fim) |
| `ORQUESTRIA_CHAVE_COFRE` | Parte 1 |
| `GOOGLE_CLIENT_ID` e `GOOGLE_CLIENT_SECRET` | Parte 2 |
| `SPOTIFY_CLIENT_ID` e `SPOTIFY_CLIENT_SECRET` | Parte 3 |

Pode fazer só o Google, ou só o Spotify: o que não tiver variável fica desligado, e o app avisa "ainda não foi
configurado".

---

## Parte 1 — A chave do cofre (`ORQUESTRIA_CHAVE_COFRE`)

1. No PC, abra o "Prompt de Comando" e rode (uma linha):
   `python -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`
   (não precisa instalar nada; gera o mesmo tipo de chave do cofre)
2. Aparece um texto de uns 44 caracteres terminando em `=`. Ele é a variável `ORQUESTRIA_CHAVE_COFRE`.
3. **Guarde uma cópia num lugar seguro** (gerenciador de senhas). **Perder ou trocar essa chave = todo mundo precisa
   conectar de novo** (o servidor não quebra: só mostra "desconectado").
4. Nunca cole essa chave no chat, no Vault, no GitHub ou em print.

## Parte 2 — Google Cloud (Agenda e Gmail)

1. Entre em `console.cloud.google.com` com a sua conta Google. No topo, **Selecionar projeto > Novo projeto** →
   nome `OrquestrIA` → **Criar**.
2. Menu ☰ > **APIs e serviços > Biblioteca**. Procure e clique **Ativar** em:
   **Google Calendar API** e **Gmail API**.
3. Menu ☰ > **APIs e serviços > Tela de consentimento OAuth** (pode aparecer como "Google Auth Platform"):
   - Tipo de usuário: **Externo** → Criar.
   - Nome do app: `OrquestrIA`; e-mail de suporte: o seu. Salvar.
   - **Escopos** (Data access): adicione **só** estes dois:
     - `https://www.googleapis.com/auth/calendar.events`
     - `https://www.googleapis.com/auth/gmail.readonly`
     (O servidor **não** pede permissão de enviar e-mail. Isso fica para depois, sempre com o seu OK.)
4. Menu ☰ > **APIs e serviços > Credenciais > Criar credenciais > ID do cliente OAuth**:
   - Tipo: **Aplicativo da Web** (não é "App para computador").
   - Em **URIs de redirecionamento autorizados**, adicione exatamente:
     `https://SEU-ENDERECO/v1/integracoes/google/retorno` (troque SEU-ENDERECO pelo do Railway).
   - Criar. Copie o **ID do cliente** → `GOOGLE_CLIENT_ID` e a **Chave secreta** → `GOOGLE_CLIENT_SECRET`.

### Decisão sua: modo Teste ou publicado (sem verificação)?

| | Modo **Teste** | **Publicado** sem verificação |
|---|---|---|
| Quem entra | só os e-mails que você cadastrar como "usuários de teste" | qualquer conta Google (você controla quem tem o app) |
| A conexão | **vence a cada 7 dias**: cada pessoa reconecta toda semana | não vence sozinha |
| O que a pessoa vê | tela normal | aviso "o Google não verificou este app" → **Avançado > Ir para OrquestrIA** |
| Limite | 100 usuários de teste | 100 usuários (enquanto não verificado) |

**Recomendação para a família: publicar sem verificação** (na Tela de consentimento, **Publicar app**). A conexão para
de vencer toda semana, e o aviso é só um clique a mais na primeira vez. Antes, **confira na documentação atual do
Google**: essas regras mudam e o Gmail é um escopo "restrito" (dados sensíveis). A regra dos 7 dias no modo Teste foi
conferida em fóruns oficiais do Google em 04/12/2026; o limite de 100 não foi confirmado em fonte oficial nesta data.

## Parte 3 — Spotify for Developers

1. Entre em `developer.spotify.com/dashboard` com a conta Spotify **de quem vai ser o dono do app**.
   **Esta conta precisa ser Premium** (regra do Spotify desde fevereiro de 2026).
2. **Create app**: nome `OrquestrIA`, descrição qualquer.
   - **Redirect URI**: `https://SEU-ENDERECO/v1/integracoes/spotify/retorno` (exatamente assim).
   - Marque **Web API**. Aceite os termos. Salvar.
3. Em **Settings**, copie o **Client ID** → `SPOTIFY_CLIENT_ID` e clique em "View client secret" →
   `SPOTIFY_CLIENT_SECRET`.
4. Em **User Management**, cadastre o nome e o **e-mail da conta Spotify** de cada pessoa que vai usar.
   - **Limite atual: 5 pessoas por app** no modo de desenvolvimento (era 25; o Spotify reduziu em fevereiro de 2026 —
     conferido em 04/12/2026 no guia de migração do Spotify e na imprensa). Para mais pessoas, o Spotify só libera
     para empresas ("Extended quota"). **Confira o número de novo antes**, porque o Spotify muda essas regras.
   - Para tocar, cada pessoa precisa de **Spotify Premium** e do Spotify **aberto em algum aparelho**.

## Parte 4 — Conferir

1. Crie as 6 variáveis no Railway e espere publicar de novo.
2. No app, aba **Conexões** (a do ícone de corrente): no cartão do Google, toque **Conectar**. Abre o navegador; escolha a conta e permita.
   Tem que aparecer **"Pronto! Sua conta Google está conectada."**
3. No app, mande: "o que tenho amanhã?". Tem que vir a sua agenda.
4. Spotify: no cartão do Spotify, **Conectar** → permitir → "Pronto!" → volte ao app (o cartão mostra a conta).
   Abra o Spotify no celular e mande "toca <nome da playlist>" ou, solto, "bota meu rock aí" (procura o estilo
   nas suas playlists, depois no que você mais ouve e por último na busca do Spotify).
   Quem conectou antes de 04/12/2026 precisa **desconectar e conectar de novo** para o "bota meu rock aí" usar o que
   a pessoa mais ouve (permissões novas: `user-top-read` e `user-read-recently-played`).

## Se der errado

- **"redirect_uri_mismatch" (Google) ou "INVALID_CLIENT: Invalid redirect URI" (Spotify):** o endereço na Parte 2/3
  não é igual ao do Railway. Copie de novo, sem `/` sobrando.
- **"Sua conta Google desconectou; conecte de novo no app":** a conexão venceu (modo Teste: 7 dias) ou a pessoa tirou
  o acesso. Basta tocar Conectar de novo.
- **"Precisa do Spotify Premium" / "Abra o Spotify em algum aparelho":** é a regra do Spotify; não é defeito.
- **Desconectar:** no app, **Conexões > Desconectar**. O servidor apaga a conexão (no Google, também revoga). No
  Spotify, para tirar de vez, a pessoa entra em spotify.com > Conta > **Apps** e remove o OrquestrIA.
