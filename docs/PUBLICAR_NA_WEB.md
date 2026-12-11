# OrquestrIA no navegador (versão web) — passo a passo

Ramo: `versao-web`. Preços conferidos nos sites oficiais em 11/12/2026 (confira de novo no dia de pagar).

## O que este ramo muda

O servidor que vai para o Railway já existia (`docs/PUBLICAR_NO_RAILWAY.md`), mas só falava com o app (Android e
Windows) e com o painel que roda no seu PC. Faltava uma tela que abrisse **em qualquer navegador**.

Agora o próprio servidor entrega a página:

| Endereço | O que é |
|---|---|
| `https://SEU-ENDERECO.up.railway.app/` | leva para `/web` |
| `https://SEU-ENDERECO.up.railway.app/web` | a página: **Conversa**, **Aprovações** e, só para você (administrador), **Saúde** |

- É a mesma conversa do app: o que ela escrever vira pedido para o Secretário, com o mesmo login e as mesmas
  permissões. Pedido que precisa de OK mostra os botões Aprovar/Recusar.
- A senha vai do navegador **direto para o login do Supabase**; o servidor nunca vê a senha.
- A página só recebe a chave **pública** do Supabase (a mesma que já vai dentro do app). A chave secreta nunca sai do
  Railway.
- Não precisa de hospedagem a mais: a página sai do mesmo servidor, no mesmo endereço.
- Para tirar a página do ar sem mexer no código: variável `ORQUESTRIA_WEB` = `desligado` no Railway.

Arquivos: `SECRETARIO_ENGINE/app/api/web_nuvem.py` (as rotas), `SECRETARIO_ENGINE/app/api/web/` (a página),
`SECRETARIO_ENGINE/tests/test_web_nuvem.py` (os testes), e 3 linhas em `app/servidor_nuvem.py` (liga a página).

## Quanto custa (o mínimo)

| O quê | Plano | Preço | Fonte |
|---|---|---|---|
| Servidor | Railway **Hobby** | US$ 5 por mês, que já incluem US$ 5 de uso | https://railway.com/pricing |
| Banco e login | Supabase **Free** | US$ 0 (pausa se o projeto ficar 7 dias parado; o servidor ligado conta como uso) | https://supabase.com/pricing |
| IA para a sua esposa | API da Anthropic | por uso; crédito mínimo de US$ 5; Haiku 5.5 = US$ 0,10 por milhão de tokens de entrada e US$ 0,50 de saída | https://platform.claude.com/docs/en/about-claude/pricing |

- **Por que Hobby e não o plano grátis do Railway:** no grátis o servidor "dorme" quando ninguém usa e só acorda com
  um pedido. Dormindo, os lembretes e avisos no horário não disparam. Para só testar, o grátis serve.
- **Memória (`ORQUESTRIA_MEMORIA`) desligada** no começo: ela gasta uns 300 MB de RAM a mais, e RAM é o que mais
  pesa na conta do Railway.
- **IA (estimativa, não cálculo):** uma conversa simples com o Haiku fica perto de US$ 0,0005. Cem mensagens por dia
  dão cerca de US$ 1,50 por mês. O Maestro (planos grandes com Opus/Sonnet) custa bem mais por pedido. Para o número
  certo, use o script do projeto: `python -m app.gateway.calcular_cota --entrada parametros_cota.json`.

### Por que a sua esposa precisa da API (e não da sua assinatura Claude Pro)

A Anthropic não permite usar o login de uma assinatura (Pro, Max) para atender outras pessoas num serviço. A regra
está em https://code.claude.com/docs/en/legal-and-compliance ("Anthropic does not permit ... to route requests through
Free, Pro, Max, or Ultra plan credentials on behalf of their users") e em
https://code.claude.com/docs/en/agent-sdk/overview (usar "API key authentication").
O código já respeita isso: o `CLAUDE_CODE_OAUTH_TOKEN` atende **só você** (o `ORQUESTRIA_ADMIN_ID`). Para ela, ligue a
API paga (`api_ligada = true` + `ANTHROPIC_API_KEY`). O mais simples e seguro é usar a API para os dois.

## 1. Baixar o ramo para o seu PC (Windows)

Abra o **PowerShell** e digite:

```powershell
cd C:\Users\Arcano\Desktop\OrquestrIA-v5
git fetch origin
git switch versao-web
git pull
```

Para voltar para a versão de antes: `git switch main`.

## 2. (Opcional) Conferir no seu PC

Precisa do Python 3.12. Na mesma janela:

```powershell
cd SECRETARIO_ENGINE
py -3.12 -m venv .venv-web
.\.venv-web\Scripts\Activate.ps1
pip install -r requirements-nuvem.txt httpx pytest
python -m pytest tests/test_web_nuvem.py -q
```

Tem que terminar com `passed`. (O GitHub também roda todos os testes sozinho a cada envio: veja o ✅ ou ❌ ao lado do
ramo, na aba **Actions** do repositório.)

## 3. Supabase: criar o login da sua esposa (e fechar o cadastro aberto)

A página é pública (qualquer um acha o endereço), então só quem você criar pode entrar:

1. Supabase > **Authentication > Sign In / Providers**: desligue **Allow new users to sign up**.
2. **Authentication > Users > Add user > Create new user**: e-mail e senha dela, marque **Auto Confirm User**.
3. O banco cria o espaço pessoal dela sozinho (gatilho do `010_corpo.sql`).

Se o Supabase ainda não foi preparado, faça antes a Parte 1 de `docs/PUBLICAR_NO_RAILWAY.md`.

## 4. Railway: publicar

Siga as Partes 3, 3b e 4 de `docs/PUBLICAR_NO_RAILWAY.md`, com estas diferenças:

- **Ramo:** no serviço, **Settings > Source**, escolha o ramo `versao-web` no lugar de `main` (ou junte o ramo na
  `main` pelo GitHub, com um Pull Request, quando estiver satisfeito).
- **Plano:** Hobby, e já ponha o **limite rígido de gasto** (Usage > Set Usage Limits).
- **IA (Parte 3b):** no `gateway.toml`, `api_ligada = true` e, em `[modelos_api]`, `haiku = "claude-haiku-5-5"`,
  `sonnet = "claude-sonnet-5-5"`, `opus = "claude-opus-5-5"`. Os números da cota saem do script `calcular_cota`.
- **`ANTHROPIC_API_KEY`:** crie em https://platform.claude.com (Settings > API Keys), compre o crédito mínimo e ponha
  um limite de gasto mensal lá também. Cole a chave **só** na aba Variables do Railway. O repositório é público:
  chave nenhuma vai para o GitHub.

Depois do deploy, abra `https://SEU-ENDERECO.up.railway.app/web`, entre com o seu e-mail e mande "oi". Depois
mande o endereço para a sua esposa e o e-mail e a senha que você criou para ela (pessoalmente ou por um canal seguro).

## Quem faz o quê

| Passo | Quem |
|---|---|
| Código da página, testes e este guia | pronto no ramo `versao-web` |
| Criar contas (Railway, Supabase, Console da Anthropic) e aceitar os termos | você |
| Pagar o Railway Hobby e o crédito da API | você |
| Criar a chave da API e colar nas variáveis do Railway | você |
| Criar o login da sua esposa no Supabase | você |
