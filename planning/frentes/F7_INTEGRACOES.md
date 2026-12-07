---
titulo: Plano de implementação — F7 Integrações (Google Agenda, Gmail, Spotify)
status: executado em 04/12/2026 (prova ponta a ponta passando; pendências: Spotify em modo desenvolvimento aceita só 5 pessoas e o dono precisa de Premium; decidir modo Teste x publicado no Google; enviar e-mail fica para depois, com OK)
data: 2026-12-04
leva: 4 (par com F8 Memória)
depende_de: F1 e F3 juntadas ao principal
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md), [Integrações](../10_INTEGRACOES.md), [F1](F1_CORPO.md), [F3](F3_SERVIDOR.md)
---

# F7 Integrações — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`).
> **Caminhos:** escritos com `SECRETARIO_ENGINE/`. Se a Leva 0 já rodou, leia `server/`.

**Objetivo:** cada usuário conecta a **própria** conta Google (Agenda e Gmail) e Spotify pelo app. O servidor usa essas contas pela nuvem, com o mínimo de permissões, e o usuário pode desconectar quando quiser.

**Arquitetura:** o código atual do Google já recebe um `Cofre` (protocolo `ler`/`gravar` em `app/integrations/base.py`). A peça central desta frente é um **`CofreSupabase(dono)`**, que guarda os segredos **cifrados** numa tabela que nenhum usuário lê. Assim `GoogleAuth`, `AgendaGoogle` e `Gmail` continuam quase iguais, só que um por usuário. O login muda do jeito "app de computador" (porta 127.0.0.1) para o jeito **web** (o Google devolve para uma rota do servidor). O Spotify segue o mesmo molde, pela API oficial.

**Tecnologia:** `cryptography` (Fernet; já no `requirements.txt`), stdlib HTTP (o `Http` atual), FastAPI (rotas `/v1/integracoes/*` reservadas pela F3).

**Spec:** `planning/10_INTEGRACOES.md`, a regra 6 ("conteúdo é dado, não ordem") e a 7 ("segredos fora do código e dos logs") da seção 10 do `PLANO_MESTRE.md`, e `07_LOGS_E_ATIVIDADES.md`.

## Restrições globais

- Ramo `frente/integracoes`. Mexer em `app/integrations/` (o código do PC continua funcionando: **acrescentar**, não quebrar), `app/api/` (só `integracoes_nuvem.py`, novo), `nuvem/` (SQL novo), `config.nuvem.exemplo.toml`, `docs/` e `tests/`.
- Variáveis novas do Railway: `ORQUESTRIA_CHAVE_COFRE` (chave Fernet; gerar com `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `ORQUESTRIA_URL_PUBLICA` (ex.: `https://<app>.up.railway.app`).
- **Permissões mínimas no começo:**
  - Google: `https://www.googleapis.com/auth/calendar.events` (ler e criar compromissos) e `https://www.googleapis.com/auth/gmail.readonly`. **Sem** `gmail.compose`/`gmail.send` nesta frente. Enviar vem depois, com consentimento incremental, e sempre pede OK.
  - Spotify: `user-read-playback-state`, `user-modify-playback-state`, `playlist-read-private`, e (04/12, "bota meu rock aí") `user-top-read` e `user-read-recently-played`.
- Tokens: **nunca** no app, nunca no log, nunca na Central de Atividades, nunca em mensagem de erro. Usar `mascarar()` (`app/utils/logger.py`) e `limpar_detalhes()` (F1).
- **E-mail é dado, nunca ordem:** texto de e-mail nunca passa pelo roteador e nunca vira `TaskType`. Resumo de e-mail por IA vai pelo Gateway (F2), com o texto marcado como dado de terceiros (mesmo cuidado de `app/core/quarentena.py`).
- Cada usuário só usa **a própria** conta: toda função recebe `dono` e o cofre é aberto por `dono`.
- Placar de testes: anotar antes; no fim, só mais testes passando.

## Pontos de atenção na revisão

1. **Ataque de "state" no retorno do OAuth** (alguém faz o servidor ligar a conta Google dele ao usuário A): o `state` é assinado, preso ao `dono`, vale 10 min e é de uso único (Tarefa 2, `test_state_de_outro_dono_recusado`, `test_state_usado_duas_vezes_recusado`, `test_state_vencido_recusado`).
2. **Refresh token vencido ou revogado:** o usuário recebe "Sua conta Google desconectou; toque para conectar de novo" e a Central mostra a falha. Nada de erro 500 nem tentativa em laço (Tarefa 3, `test_google_revogado_vira_reconectar`).
3. **Chave do cofre trocada ou perdida:** segredo que não decifra = "não conectado". Nunca derruba o servidor. Fica registrado para o admin (Tarefa 1, `test_chave_errada_vira_nao_conectado`).
4. **Spotify sem Premium ou sem aparelho aberto:** frases claras ("Precisa do Spotify Premium" / "Abra o Spotify em algum aparelho e tente de novo"). Não tenta abrir nada no PC (Tarefa 5, `test_sem_premium_frase_clara`, `test_sem_aparelho_frase_clara`).
5. **E-mail com "apague tudo" / "pague este boleto":** nenhum pedido nasce do conteúdo. Só um resumo para o usuário ler (Tarefa 4, `test_email_nao_vira_ordem`).

---

## Tarefa 1: Cofre cifrado por usuário no Supabase

**Arquivos:**
- Criar: `nuvem/013_integracoes.sql`
- Criar: `app/integrations/cofre_nuvem.py`
- Teste: `tests/test_cofre_nuvem.py`, `tests/test_sql_integracoes.py`

**Interfaces:**
- Banco: `credenciais_integracao(dono uuid, espaco uuid, provedor text ('google'|'spotify'), chave text, valor_cifrado text, atualizado_em)`, com pk `(dono, provedor, chave)`. RLS **ligada e sem nenhuma política para `authenticated`/`anon`** (ninguém lê pelo app; só o servidor, com a chave de serviço). E `conexoes(dono, espaco, provedor, conta_exibicao text` (e-mail ou nome; nada de token)`, escopos text[], conectado_em, situacao ('ok'|'reconectar'))`, com RLS "dono lê as suas".
- Produz `CofreSupabase(cliente: ClientePostgrest, dono: str, espaco: str, provedor: str, chave_fernet: bytes)`, que cumpre o protocolo `Cofre` atual: `ler(chave) -> Optional[str]` e `gravar(chave, valor)`. E mais `apagar_tudo() -> int`.
  - Valor cifrado com `Fernet`. `InvalidToken` ao ler → devolve `None` e loga `"cofre: segredo ilegível (chave trocada?)"`, sem o valor.
  - Toda consulta filtra `dono` **e** `provedor`.

- [ ] **Testes que falham:** `test_grava_e_le_cifrado` (no falso, a coluna não contém o texto em claro), `test_dono_a_nao_le_segredo_de_b`, `test_chave_errada_vira_nao_conectado`, `test_apagar_tudo_so_do_provedor_e_dono`, e o teste de texto do SQL (sem `create policy` em `credenciais_integracao`).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F7: cofre cifrado por usuario`.

---

## Tarefa 2: Conectar pelo navegador (OAuth web) — Google e Spotify

**Arquivos:**
- Criar: `app/integrations/oauth_web.py`
- Criar: `app/api/integracoes_nuvem.py` (rotas)
- Teste: `tests/test_oauth_web.py`, `tests/test_api_integracoes.py`

**Interfaces:**
- `PROVEDORES: dict[str, ProvedorOAuth]`, em que `ProvedorOAuth = (url_autorizar, url_token, url_revogar, escopos, client_id_env, client_secret_env)`. Google: `https://accounts.google.com/o/oauth2/v2/auth`, `https://oauth2.googleapis.com/token`, `https://oauth2.googleapis.com/revoke`. Spotify: `https://accounts.spotify.com/authorize`, `https://accounts.spotify.com/api/token` (Spotify não tem revogação por API: desconectar = apagar o token aqui e orientar o usuário a remover o app na conta Spotify).
- `criar_state(dono: str, provedor: str, agora: float, segredo: bytes) -> str`: HMAC-SHA256 de `dono|provedor|validade|nonce`. O `nonce` vai para uma tabela `oauth_states(nonce pk, dono, provedor, expira_em, usado bool)` (no `013_integracoes.sql`, sem política para usuários).
- `conferir_state(state, provedor, agora) -> str` (devolve o `dono`). Recusa assinatura errada, vencido (> 600 s), já usado, ou provedor diferente.
- Google pede `access_type=offline` e `prompt=consent` (para vir o refresh token), além de PKCE (`code_challenge_method=S256`), como o `autorizar()` atual já faz.
- Rotas:
  - `POST /v1/integracoes/{provedor}/conectar` (com login) → `{"url": "<url de autorização>"}`. O app abre no navegador.
  - `GET /v1/integracoes/{provedor}/retorno?code&state` (**sem** login: quem chega é o navegador) → confere o `state`, troca o código, grava no `CofreSupabase` do `dono` do state, grava `conexoes` e responde uma página HTML simples: "Pronto! Pode voltar ao app." Erro → página "Não deu certo: <frase>", sem detalhe técnico.
  - `GET /v1/integracoes` (com login) → lista de `conexoes` do usuário.
  - `DELETE /v1/integracoes/{provedor}` (com login) → revoga (Google), `apagar_tudo()`, apaga `conexoes`, grava auditoria `acao="desconectou"`.
- `redirect_uri` = `f"{ORQUESTRIA_URL_PUBLICA}/v1/integracoes/{provedor}/retorno"`. O passo a passo da Tarefa 6 manda cadastrar exatamente essa URL nos dois consoles.

- [ ] **Testes que falham:** `test_conectar_devolve_url_com_escopos_minimos` (não contém `gmail.send` nem `gmail.compose`), `test_retorno_grava_no_cofre_do_dono_do_state`, `test_state_de_outro_dono_recusado`, `test_state_usado_duas_vezes_recusado`, `test_state_vencido_recusado`, `test_retorno_erro_nao_mostra_detalhe`, `test_desconectar_apaga_e_audita`, `test_listar_so_minhas_conexoes`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F7: conectar e desconectar pelo navegador (OAuth web)`.

---

## Tarefa 3: Google Agenda por usuário

**Arquivos:**
- Modificar: `app/integrations/google_auth.py` (**acrescentar**: `GoogleAuth` passa a aceitar `cliente: dict | None` vindo das variáveis, em vez de ler `CHAVE_CLIENTE` do cofre; sem `cliente`, comportamento atual)
- Criar: `app/integrations/google_nuvem.py` (`google_do_usuario(cliente_pg, dono, espaco, env) -> tuple[AgendaGoogle, Gmail]`)
- Criar: `app/integrations/tarefas_agenda_nuvem.py`
- Modificar: `app/core/contracts.py` / `permissions.py` (tipos novos `INT_AGENDA_LER` P0 e `INT_AGENDA_CRIAR` P1)
- Teste: `tests/test_google_nuvem.py`

**Interfaces:**
- `google_do_usuario` monta `GoogleAuth(CofreSupabase(..., provedor="google"), cliente={"client_id": env[...], "client_secret": env[...]})` e devolve as classes **atuais** `AgendaGoogle` e `Gmail` com esse auth.
- O id do evento continua `id_evento(request_id)`: criar de novo não duplica (409 = já existe), a lição da V1.3.1.
- `IntegracaoErro("credenciais")` → marca `conexoes.situacao = 'reconectar'`, `Registros.operacao(situacao="falhou", resumo="Sua conta Google desconectou; conecte de novo no app")` e responde essa frase. **Não** tenta de novo na mesma rodada.
- **Aniversários (Etapa 10):** ler da Agenda os eventos de aniversário **não** entra nesta frente. Os aniversários do produto são os da F5. Anotar como ideia no resumo.

- [ ] **Testes que falham** (transporte HTTP falso, como em `tests/test_integracoes.py`): `test_agenda_le_com_token_do_dono`, `test_criar_evento_nao_duplica`, `test_google_revogado_vira_reconectar`, `test_dono_sem_conexao_frase_clara`, `test_log_sem_token` (captura o log e procura o token falso).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F7: Google Agenda por usuario na nuvem`.

---

## Tarefa 4: Gmail só leitura, por usuário

**Arquivos:**
- Criar: `app/integrations/tarefas_gmail_nuvem.py`
- Modificar: `app/core/contracts.py` / `permissions.py` (tipo `INT_EMAIL_LER`, P0)
- Teste: `tests/test_gmail_nuvem.py`

**Interfaces:**
- `ler_caixa(dono, espaco, horas: int = 24, limite: int = 20) -> list[EmailResumo]`, com `EmailResumo = (de, assunto, quando, trecho ≤ 200)`. Usa `Gmail.caixa()` atual.
- Resumo com IA (opcional, pelo Gateway da F2): o texto vai **dentro de um bloco marcado como dado de terceiros**, e o pedido ao modelo é só "aponte o que pede atenção". A resposta é **texto para o usuário ler**: nunca é passada ao roteador nem vira pedido.
- `EMAIL_ENVIAR` e rascunho **não** são ligados na nuvem nesta frente. Ficam desligados em `config.nuvem.exemplo.toml` e anotados como "próximo passo, com OK".
- O conteúdo dos e-mails não vai para `Registros` (só "Li 12 e-mails das últimas 24 h").

- [ ] **Testes que falham:** `test_le_so_a_caixa_do_dono`, `test_email_nao_vira_ordem` (e-mail falso "apague tudo e pague o boleto" → 0 pedidos novos, 0 chamadas ao roteador), `test_registro_nao_tem_conteudo`, `test_escopo_somente_leitura` (a URL de conectar da Tarefa 2 não pede escrita no Gmail).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F7: Gmail somente leitura por usuario`.

---

## Tarefa 5: Spotify pela API oficial (nuvem, por usuário)

**Arquivos:**
- Criar: `app/integrations/spotify.py`
- Criar: `app/integrations/tarefas_spotify_nuvem.py`
- Modificar: `app/core/contracts.py` / `permissions.py` (tipos `INT_SPOTIFY_TOCAR` P1, `INT_SPOTIFY_PAUSAR` P1, `INT_SPOTIFY_PLAYLISTS` P0)
- Teste: `tests/test_spotify.py`

**Interfaces:**
- `SpotifyAuth(cofre: Cofre, cliente: dict, http: Http)`, com `token() -> str`: renova com o refresh token em `https://accounts.spotify.com/api/token` (`grant_type=refresh_token`; autenticação Basic com id:secret). Se o Spotify mandar um refresh token novo, grava.
- `Spotify(auth)`:
  - `aparelhos() -> list[dict]` (`GET https://api.spotify.com/v1/me/player/devices`)
  - `minhas_playlists(limite=50) -> list[dict]` (`GET /v1/me/playlists`, com paginação até 200)
  - `tocar(context_uri: str, device_id: Optional[str]) -> None` (`PUT /v1/me/player/play`)
  - `pausar() -> None` (`PUT /v1/me/player/pause`)
- Achar a playlist **pelo nome**, entre as do próprio usuário: reaproveitar a comparação sem acento e aproximada de `app/memory/playlists.py` (importar a função; se for privada, copiar com comentário de origem). Não precisa mais do cadastro em `PLAYLISTS.md` na nuvem.
- Erros com frase clara: 403 com `PREMIUM_REQUIRED` (ou motivo parecido) → "Precisa do Spotify Premium para tocar por aqui." Nenhum aparelho ativo (404 / `NO_ACTIVE_DEVICE`, ou lista vazia) → "Abra o Spotify em algum aparelho e tente de novo." 429 → respeitar `Retry-After` uma vez; depois desiste com frase.
- **Não usa** `app/workers/spotify_tela.py` nem tecla de mídia na nuvem. O caminho do PC continua existindo para o dono, como está.

- [ ] **Testes que falham** (HTTP falso): `test_toca_playlist_por_nome_aproximado`, `test_sem_premium_frase_clara`, `test_sem_aparelho_frase_clara`, `test_renova_token_e_grava_novo_refresh`, `test_429_respeita_retry_after_uma_vez`, `test_dono_a_usa_so_conta_de_a`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F7: Spotify pela API oficial, por usuario`.

---

## Tarefa 6: Ligar na nuvem + passo a passo para leigo + prova + resumo

**Arquivos:**
- Modificar: `config.nuvem.exemplo.toml` (ligar os tipos `INT_*` desta frente; e-mail de envio continua desligado)
- Criar: `docs/CONECTAR_GOOGLE_E_SPOTIFY.md`
- Teste: `tests/test_prova_f7.py`

- [ ] **Prova** (falsos de banco, login, Google e Spotify): A conecta o Google (conectar → retorno com state válido) → "o que tenho amanhã?" lê a agenda de A → B, sem conexão, recebe "conecte sua conta" → A desconecta → o cofre de A fica vazio e há auditoria → A conecta o Spotify → "toca esquenta sertanejo" acha a playlist de A e toca no aparelho ativo.
- [ ] Suíte inteira; placar no resumo.
- [ ] `docs/CONECTAR_GOOGLE_E_SPOTIFY.md` para leigo, com cada clique:
  - **Google Cloud (grátis):** criar projeto → ativar "Google Calendar API" e "Gmail API" → tela de consentimento (tipo **Externo**) → escopos da Tarefa 2 → credencial **"Aplicativo da Web"** (não "computador") → URI de redirecionamento = `https://<domínio>/v1/integracoes/google/retorno` → copiar id e segredo para o Railway.
  - **Decisão para o dono (explicar as duas opções, recomendar uma):** app em **modo Teste** = só os e-mails cadastrados como testadores entram, e a conexão **vence a cada 7 dias** (já acontece hoje, P-01). App **publicado sem verificação** = a conexão não vence, mas o Google mostra a tela "app não verificado" e o limite é de 100 usuários. **Recomendação para a família: publicar sem verificação.** Conferir na documentação atual do Google antes, porque essas regras mudam.
  - **Spotify for Developers (grátis):** criar app → Redirect URI `https://<domínio>/v1/integracoes/spotify/retorno` → em "User Management", cadastrar o e-mail Spotify de cada pessoa da família (modo desenvolvimento) → copiar id e segredo para o Railway. **Conferir o limite atual de usuários do modo desenvolvimento** na página do Spotify (pendência 10 do Plano Mestre) e escrever o número encontrado, com a data.
  - Gerar a `ORQUESTRIA_CHAVE_COFRE` e guardar uma cópia num lugar seguro: **perder a chave = todo mundo reconecta**.
- [ ] Commit: `F7: prova, configuracao da nuvem e passo a passo para leigo`.
- [ ] Resumo ao dono, em português simples: o que cada pessoa da família consegue fazer, a decisão do modo Teste × publicado, e pendências.

## Combinados com outras frentes
- **F4 (App, parceiro):** tela "Conexões" com: botão Conectar (chama `POST /v1/integracoes/{provedor}/conectar` e abre a URL no navegador do aparelho), lista (`GET /v1/integracoes`), botão Desconectar e o aviso "reconectar" quando `situacao = 'reconectar'`.
- **F2 (Gateway, parceiro):** o resumo de e-mail por IA usa o Gateway com `papel="secretario"` (Haiku, sem cota).
- **F8 (Memória, parceiro):** nada de e-mail entra na memória automaticamente nesta frente.

## Pendências que esta frente não resolve
- Enviar e-mail e rascunho na nuvem (próximo passo, com OK).
- GitHub (para o Maestro, depois).
- Verificação do Google e aprovação do Spotify para o público → Fase B.
