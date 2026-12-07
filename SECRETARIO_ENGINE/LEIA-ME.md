# SECRETARIO_ENGINE: mapa do motor

Esta pasta guarda o controlador Python do Secretário. **Fases 2 a 8 construídas e testadas (25/11/2026). Jarvis partes 1 a 4 em 26/11/2026, mais apagar/desinstalar e limpeza semanal do cache. Encaixe de módulos em 29/11/2026 (com horários e o vigia) e, no mesmo dia, tudo virou módulo. Ainda em 29/11/2026: Todoist retirado, menu e ajuda só com o que está ligado (P-47) e navegador do Secretário instalado (P-41).**
- Fase 2: linha de chegada real feita (REQ-20261124-0001).
- Fases 4, 5 e 7: linha de chegada real feita (REQ-20261124-0002, REQ-20261124-0003 a 0005, REQ-20261125-0001).
- Fases 3 (Telegram) e 6 (Google): ligadas. O Todoist foi retirado em 29/11/2026 (decisão do usuário).

## Como usar (de dentro desta pasta)
```
set PY=C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe
%PY% main.py rodar                 liga o motor (Ctrl+C para parar); recupera o que ficou pela metade
%PY% main.py supervisor            liga o motor e o religa se cair (é o que o início automático usa)
%PY% main.py parar                 desliga o motor (e o supervisor) com calma
%PY% main.py diagnostico           saúde: motor, sinal de vida, Claude, Telegram, Google, backup
%PY% main.py backup                backup do Vault agora (o motor já faz 1 por dia)
%PY% main.py criar --tipo test_echo --payload "{\"texto\": \"oi\"}"
%PY% main.py status [REQ-...]      contagem geral ou um pedido
%PY% main.py aprovar REQ-... | negar REQ-...
%PY% main.py anomalias             cópias de conflito do Drive e arquivos estranhos no estado
%PY% main.py arquivar              arquiva agora (o motor já faz sozinho a cada 7 dias)
%PY% main.py porta                 porta do motor para os apps (lê; mover cartão, registrar humor e metas viram pedido): http://127.0.0.1:8766/docs
%PY% -m pytest                     todos os testes
```
Saídas: 0 ok; 1 erro; 2 configuração inválida; 3 já existe outra cópia rodando.

Scripts que **você** roda (ficam em `../scripts/`). Eles mexem em credencial, e credencial é P2:
- `configurar_telegram.py`: grava o token do bot. A v3 usa o mesmo bot da v2 (decisão de 25/11/2026; a v2 está desligada).
- `conectar_google.py`: autoriza a Agenda e o Gmail pelo navegador. O segredo fica no cofre do Windows.
- `navegador_login.py [site ...]`: abre o navegador do Secretário (Playwright + Chromium, perfil em `~/.orquestria/navegador/perfil`) para você fazer login uma vez no Mercado Livre, na Shopee e no TikTok Shop. Ele nunca digita senha nem paga. Ainda não há módulo que use os sites.
- `Painel_Nuvem.bat` / `painel_nuvem.py` (04/12/2026): painel no navegador do PC para usar o servidor do Railway (Conversa, Aprovações e Saúde com "Testar o Haiku") enquanto o app não fica pronto. Lembra a sessão em `~/.orquestria/painel_nuvem.json`; a senha nunca é guardada. Guia: `docs/PUBLICAR_NO_RAILWAY.md`, Parte 5.
- `inicio_automatico.ps1 -Instalar | -Remover`: cria ou remove a tarefa "SecretarioV3" do Windows, que liga 1 minuto depois de você entrar no Windows.

## Comandos no Telegram
Não precisa de barra. Tem um menu fixo de botões (📋 Hoje, 📊 Status, 🔁 Rotinas, ❓ Ajuda), e as palavras soltas "hoje", "o que falta", "status", "rotinas", "agenda" e "ajuda" funcionam sem passar pelo Haiku (lista em `ATALHOS`, em `app/core/router.py`). Qualquer outra frase ou áudio vai para o Haiku.
- `/ajuda`, `/status [REQ]`, `/pedidos`
- `/claude <instrução>`: trabalho local numa pasta da tarefa (P1)
- `/maestro <pedido>`: o Opus faz um plano, você aprova, o Haiku executa e o Opus revisa
- `/agenda`: lê a agenda (P0)
- `/lembrete 25/11 9h texto`: cria um lembrete (P1). Sem data não cria, porque não invento data.
- `/rascunho` e `/email para | assunto | texto`: o rascunho é P1; o envio é P2 e sempre mostra o texto exato antes de sair.
- `/autonomia`: mostra a escada. `/autonomia baixar <chave>` volta a perguntar sempre.
- Lista do dia: `/hoje` (ver, P0), `/lista a; b` (anotar, P1), `/fiz pix` (P1; "fiz tudo" só pergunta quais), `/naofiz pix`, `/adiar pix [| 28/11]` (padrão: amanhã).
- Rotinas: `/rotinas` (lista e próximo horário), `/rodar <id>` (ensaio, P1), `/rodar <id> real` (P2: pede o seu OK).
- E-mail (P0, só lê): `/emails [horas]` (padrão 24 h; também "emails", "o que chegou"). O Haiku, sem ferramentas, aponta o que pede atenção.
- Resumo do dia (P0): `/resumo` ou "bom dia". Chega sozinho às 05:00 (`resumo_manha_hora`); com o PC ligado tarde, vem até 6 h depois. Na segunda, pega os e-mails do fim de semana.
- Pesquisa (P0): `/pesquisa <pergunta>` ou "pesquisa ...". Claude (`pesquisa_modelo`, padrão sonnet) só com WebSearch e WebFetch, sem arquivo nem Bash; responde com fontes.
- Memória (`01_MEMORIA/APRENDIDO.md`): "guarda que ..." ou `/guarda` (P1) grava um fato; `/memoria [palavra]` (P0) mostra. Recusa senha e código. O tradutor recebe os fatos como dado.
- Bloco de notas (`01_MEMORIA/BLOCO_DE_NOTAS.md`, 01/12/2026): áudio ou texto começando com "bloco de notas", depois o assunto, depois o texto; ou `/nota Assunto: texto` (P1). Agrupa por assunto e devolve o texto anotado. `/notas [palavra]` mostra. Recusa senha. A conversa lê o arquivo como dado.
- Anexos (01/12/2026, módulo `anexos`, P0, vale sem acesso ao PC): foto ou arquivo mandado no Telegram (também encaminhado) é baixado para `<pasta_privada>/trabalho/anexos/` (nome gerado pelo bot, apagado em 7 dias) e lido em quarentena (só a ferramenta de ler, modelo sonnet): tipo, valor, vencimento e quem, com aviso de conferir. A sua legenda é a pergunta; a de encaminhada é dado. Planilha (.xlsx/.csv): `planilha_perfil.py` mede por script e o leitor só lê o perfil.
- Playlists do Spotify (02/12/2026, módulo `playlists`, P1): o sistema não vê a tela, então a playlist é cadastrada uma vez em `01_MEMORIA/PLAYLISTS.md` (`- Nome | spotify:playlist:ID`). `/salvar_playlist nome link` ou "salva playlist esquenta sertanejo <link>" (aceita link open.spotify.com, com ou sem `?si=`, ou URI); `/playlists` lista; `/apagar_playlist nome` tira só do cadastro; `/tocar nome`, "toca esquenta sertanejo", "coloca a playlist X" ou "abre X no spotify" acham o nome sem maiúscula nem acento, com correspondência aproximada. Toca assim: abre a URI com o Windows, espera carregar, olha o título da janela do Spotify (`tasklist /V`: "Spotify"/"Spotify Premium" = parado; "Artista - Música" = tocando) e só então manda a tecla de mídia Play/Pause (`keybd_event`) uma vez, conferindo depois. **Já tocando, ou título impossível de conferir: abre a playlist, NÃO aperta play (a tecla liga e desliga, pausaria) e avisa.** Nome não salvo: não abre a busca; explica como copiar o link. Sem login, senha nem API web. Código: `app/memory/playlists.py`, `app/workers/tarefas_playlist.py`.
- Humor (02/12/2026, módulo `humor`, P1, vale sem acesso ao PC): `/humor 4 dormi bem` ou "humor 4" anota uma nota de 1 a 5 (com carinha) e uma frase opcional; `/humor` sozinho mostra os últimos 7 dias e a média. Estado em `07_SISTEMA_DADOS/humor.json` (escrito só pelo motor). Recusa senha. Pelo app: `GET /humor` lê (30 dias, médias de 7 e 30) e `POST /humor` vira pedido de origem "app".
- Metas (02/12/2026, módulo `metas`, P1, vale sem acesso ao PC; só por comando de barra): `/meta nova Ler livros | 12 livros | até 31/12/2026` cria (alvo e prazo opcionais, em qualquer ordem; sem alvo = meta de "feita ou não"); `/meta 2 +3 frase` soma (negativo corrige, o total nunca fica abaixo de zero); `/meta 2 feita`, `arquivar`, `reabrir`; `/meta 2` mostra; `/metas` lista as ativas. Números em português lidos por script, de forma estrita ("1.500,50", "2 mil", "R$ 300"; "1.5" é recusado). Nada é apagado. Estado em `07_SISTEMA_DADOS/metas.json` (progresso = soma dos avanços, em Decimal; cada mudança guarda o número do pedido e não se repete). Pelo app: `GET /metas`, `POST /metas`, `POST /metas/{id}/avancar`, `POST /metas/{id}/situacao`.
- Vigia (`vigia_ligado`, módulo `app/modulos/vigia.py`): sem você perguntar, avisa e-mail importante novo (das 7h às 22h) e compromisso 30 min antes. Estado em `07_SISTEMA_DADOS/vigia.json`.
- Mãos no PC (P2; automático quando VOCÊ pede): `/pc <instrução>` ou texto livre ("organiza meus downloads"). Claude (`pc_modelo`) com Bash e arquivos do PC todo, sem internet; bloqueios fixos de apagar, formatar, desligar, registro, rede, `.env`, `~/.orquestria` e `07_SISTEMA_DADOS` (`BLOQUEIOS_PC` em `claude_cli.py`). O Claude não apaga nem desinstala direto (rm, del, Remove-Item, winget uninstall e msiexec bloqueados): ele só lista em `apagar` a pasta principal ou o nome do aplicativo, e quem apaga é `app/workers/apagador.py`, mandando pasta e arquivo para a Lixeira do Windows e desinstalando aplicativo pelo winget. Recusa o protegido (raiz do disco, Windows, pastas principais do usuário, Vault, motor, `~/.orquestria`, `.claude`, `.ssh` e aplicativos de que o Secretário depende). Cada vez abre uma janela na tela e manda UM aviso 🗑️ no Telegram, só com as pastas principais. O Python confere os arquivos que ele diz ter criado. Caiu no meio: pede a sua ajuda, não refaz.
- Abrir jogo da Riot (`abrir_jogo`, P1, 28/11/2026): `/jogo tft|lol|valorant|runeterra|2xko`. A Riot desligou a abertura automática (`autoLaunch.disabled`), então o Python abre o Riot Client na página do jogo e aperta "Jogar" pela acessibilidade do Windows (UI Automation; sem senha, sem chave, o mouse não se mexe). Só conclui com o processo do jogo rodando (pelo nome: o anti-cheat esconde o caminho). Se no lugar de Jogar aparecer Atualizar/Instalar/Retomar, aperta e responde na hora; um vigia (linha própria, até 3 h, para quando o motor desliga) aperta Jogar quando aparecer e avisa no Telegram. Listas de jogos e de botões fechadas (`app/workers/jogos.py`).
- Limpeza do cache (`limpar_cache`, P1): toda semana (`limpeza_cache_dia` + `limpeza_cache_hora`, padrão segunda 10:00; PC desligado = faz ao ligar, na mesma semana) ou `/limpar`. Apaga de vez os temporários parados há mais de 2 dias em `%LOCALAPPDATA%/Temp` e `C:/Windows/Temp`; pula o que está em uso e a pasta `Temp/claude`. MB e quantidade contados pelo Python (`app/workers/limpeza.py`). Janela na tela + mensagem no Telegram.
- Áudio (`responder_em_audio`): se você mandou áudio, a resposta vem em texto e também em áudio (voz Maria do Windows, convertida pelo PyAV; nada baixado).
- Ícone na bandeja: `../scripts/bandeja.ps1` (verde = ligado, vermelho = parado; menu com saúde, registros, ligar e parar). Liga sozinho ao entrar no Windows (`-Instalar` / `-Remover`).
- Freio (`freio_p2`): mesmo com o P2 automático, pedem ✅/❌ o e-mail para outra pessoa (fora de `enderecos_proprios`), a rotina de verdade, subir autonomia e todo P2 que não foi digitado por você.
- Áudio: o Whisper transcreve no PC (placa de vídeo, cai para o processador), responde "🎤 Entendi: ..." e segue como texto. O áudio é apagado depois.
- Texto livre (Maestro único, 27/11/2026, `conversa_ligada`): vai para UMA conversa com memória, a mesma no Telegram e no painel (`app/agents/conversa.py`). O Claude da conversa (`conversa_modelo`, padrão sonnet) roda no Vault e só lê; para agir, devolve comandos da lista acima, que o motor confere e executa com as regras de sempre. `/novaconversa` esquece o papo. Com a conversa desligada, volta o Haiku tradutor (lendo o `01_MEMORIA/COMO_EU_FALO.md`). Nada fora da lista é executado.
- Programar o próprio sistema: `/programar <o que mudar>` (P1) muda o código numa cópia isolada (git worktree em `~/.orquestria/programar/<pedido>/`, sem a pasta `.claude/`), o Python roda os testes (até 2 chances de corrigir) e grava um commit no ramo `maestro/<pedido>`. Depois vem `programar_aplicar` (P2, SEMPRE pede ✅): sobe o ramo para o GitHub e abre um pedido de revisão (só ramos `maestro/req-*`, nunca o main, nunca à força); **não junta no main** (02/12/2026: código só entra pelo Merge do usuário). Depois do Merge, `/atualizar` = `programar_atualizar` (P2, SEMPRE pede ✅): só avança o main do motor até o do GitHub, roda os testes (falhou = volta) e religa (arquivo `RELIGAR` → saída 4 → o supervisor religa na hora). Recusa pasta com mudança não salva, fora do main ou com salvamento que o GitHub não tem.

## Superior, diário e ponte (30/11/2026, `app/agents/superior.py`)
- A conversa (Sonnet) recebe as listas de agora em cada mensagem e não usa jargão ("motor", "comando") com a pessoa. Quando trava, ela marca `situacao` (`nao_sei`, `nao_consigo`, `reclamacao`) e só diz que vai verificar.
- Travou: o tropeço vai para `07_SISTEMA_DADOS/diario_tropecos.jsonl` (mensagem, resposta, motivo) e o **superior** (`superior_modelo`, Opus, só lê) tenta resolver com os comandos que existem. Se falta função no programa, ele avisa a pessoa e manda o pedido pela **ponte** (`ponte`, pasta comum às instalações). O teto é de `superior_limite_dia` chamadas por dia.
- O bot com `administrador = true` mostra cada pedido com 🛠️ Preparar / ❌ Deixar como está. Preparar vira um `/programar` normal (cópia, testes, ✅ para aplicar). A decisão volta pela ponte e o bot de quem pediu avisa a pessoa. O texto de quem pediu só é mostrado; ele nunca entra no roteador.
- O `/programar` parte do último commit: o que não tiver commit não entra na cópia.

## Maestro em equipe (F6, 04/12/2026, `app/maestro/`)
- Desligado por padrão (`maestro_equipe = false`): o `/maestro` de sempre não muda. Ligado (`maestro_equipe = true` + `gateway_arquivo` = caminho do `gateway.toml` da F2 + variável `ORQUESTRIA_ADMIN_ID`): **planejador → executores em paralelo (até 4) → revisor obrigatório → entrega**, tudo pelo Gateway (`app/gateway/`).
- O plano mostra **"deve usar ~N% da sua cota"** antes do OK. Não cabe: não pede OK e oferece `/maestro simples REQ-…` (versão mais barata, ainda pede OK) ou esperar o mês.
- Tipos de parte (lista fechada): `texto`, `calculo` (a IA dá uma receita de operações fixas e o pandas calcula; nunca roda código da IA), `site` (só gera os arquivos) e `pc` (vira trabalho das mãos locais, na nuvem).
- Revisor: outro papel; para aprovar, copia um trecho da entrega e o Python confere. Reprovou: 1 devolução. Cota acabou no meio: para e entrega o parcial como falha.
- Entregas: no PC, em `<pasta_privada>/maestro/entregas/<dono>/<pedido>/`; o CSV de entrada vai em `<pasta_privada>/maestro/entradas/<dono>/`. Na nuvem, Supabase Storage (`nuvem/014_maestro_entregas.sql`).

## Complementos isolados e receitas (Fase 6 do ROTEIRO_APP, 02/12/2026)
- **Complemento** = pasta com `complemento.json` (`nome`, `versao`, `descricao`, `principal`, `pede`) e só `.py`/`.json`/`.txt`/`.md` (binário e arquivo sem extensão, como `.env`, são recusados). Exemplo: `complementos_exemplo/conta_palavras/`.
- `/complemento ver <pasta>` mostra a ficha; `/complemento instalar <pasta>` (`complemento_instalar`, P2, **sempre ✅**) mostra de onde veio, o resumo sha256 de todos os arquivos, o que pede (lista fechada `ACESSOS`; rede, senha, cofre, .env e PC são recusados sempre) e alertas de nome parecido com instalado ou com função do sistema (caso "ClawHavoc"; nome igual com outro código = TROCA). O hash é conferido de novo depois do ✅ e a cada execução. Registro em `07_SISTEMA_DADOS/complementos.json`; código aprovado em `<pasta_privada>/complementos/<nome>/codigo/`.
- `/complemento rodar <nome> <texto>` (`complemento_rodar`, P1) roda na **caixa** (`app/complementos/caixa.py` + `guarda.py`): processo próprio com o python base `-I -S -B`, ambiente só com `SystemRoot`, pasta atual = trabalho dele, **Job Object do Windows** (1 processo só, 256 MB, sem área de transferência, morre ao fechar, 20 s). Dentro, um gancho de auditoria do Python com **lista de permitidos** para eventos E para módulos (`MODULOS_OK`: re, json, collections, math, statistics, decimal, datetime, csv, hashlib...): ler só código dele, trabalho dele e a biblioteca do Python (sem o site-packages); escrever só no trabalho (nada de executável); rede, processo, registro e ctypes = barrado e o processo morre. O gancho usa só cópias próprias feitas antes do complemento existir (trocar `os._exit`, as listas ou a conferência de pasta não fura mais), mede caminho pelo Windows (`nt._getfullpathname`) e o guarda arranca do `_imp` as funções que criariam módulo nativo novo (`_winapi`, `_socket`, `_msi` não nascem). Ataques testados em `test_complementos_caixa.py`. A **porta estreita**: JSON por linha, lista fechada (`resultado`, `aviso`, `pedido`, `barrado`, `erro`), com limites; pedido só passa se estiver em `ACOES_PORTA` (hoje só `avisar_usuario`) E declarado no ✅. O que volta é dado.
- **Honestidade:** o Windows garante processo separado, ambiente vazio, sem processo filho, memória e tempo. Ler arquivo e abrir rede são barrados só pelo Python (segura descuido e golpe comum, não um atacante que ache furo no interpretador): o processo ainda roda com o seu usuário do Windows. Caixa do sistema (AppContainer/usuário separado) é pendência. Contra complemento malicioso a trava que vale é o ✅ com o hash.
- **Receitas** (`app/receitas/livro.py`, módulo `receitas`): plano do Maestro (`maestro_executar`) que terminou com prova vira RASCUNHO em `07_SISTEMA_DADOS/receitas.json` (a rodada olha a cada 30 s e avisa). `/receita aprovar N` (`receita_aprovar`, P2, **sempre ✅**, preso ao hash dos passos) libera para ser oferecida. `/maestro` parecido (palavras em comum ≥ 60%, por script) com uma aprovada responde com a oferta: `/receita usar N` (cria o `maestro_executar` de sempre, que ainda pede ✅) ou `/receita nova`. Aprovada que falha volta para REVISÃO; plano diferente para pedido parecido vira rascunho que substitui a antiga só depois do ✅. `/receitas`, `/receita N`, `/receita arquivar N` (P1; nada é apagado). Pedido com palavra de segredo não vira receita.
- Testes: `test_complementos_caixa.py`, `test_complementos.py`, `test_receitas.py` e a prova `test_prova_fase6.py` (espião `tests/dados_complementos/conta_pa1avras` tenta o `.env` isca, a rede e um pedido fora da lista; tudo barrado).

## Memória com RAG (F8, 04/12/2026, `app/memory/rag/`)
- Memória pesquisável por usuário no Supabase (pgvector, `nuvem/015_memoria.sql`): trechos das notas (tabela `notas` da F5) e preferências (lista fechada). A busca é híbrida (sentido + palavras) e **nunca** devolve trecho de outro usuário (código, função SQL e RLS).
- Embeddings grátis no próprio servidor (`fastembed`); escolha do modelo por medição: `planning/frentes/F8_ESCOLHA_DO_MODELO.md`.
- `contexto_para(dono, espaco, pedido, ...)`: o bloco que o Secretário e o Maestro recebem, com cada trecho embrulhado como dado. `RodadaMemoria.uma_volta()`: indexa notas novas e esquece as apagadas (quem chama é o laço da nuvem, F3).
- Importador do Vault (opcional, uso único, só com o OK do dono): `python -m app.memory.rag.importar_vault --dono <uuid> --espaco <uuid> --pasta "<Vault>"` simula; com `--confirmar`, grava.
- Os arquivos de memória do PC (`APRENDIDO.md` etc.) não mudam.

## Aprendizado da noite (05/12/2026, `app/aprendizado/`, só na nuvem)
- **Uma conversa, o Secretário decide:** no PC, a porta não pergunta mais "Secretário ou Code?". O Sonnet resolve e,
  pelo próprio julgamento, passa ao Code (Opus) o trabalho de chefe (`situacao` "chefe", `conversa.Escalada`, teto
  `chefe_limite_dia`). "Maestro: ..." vai direto. `porta_perguntar = true` volta o botão.
- **Na nuvem, a escada:** regras → **preset aprovado** (sem IA) → Haiku. O resultado de cada mensagem guarda `nivel`
  e `acao`.
- **Toda noite** (`RodadaAprendizado`, padrão 23:30 de Brasília, uma vez por pessoa por dia, marca em
  `aprendizado_feito`), para quem conversou no dia:
  1. o **Sonnet** (Gateway, papel `secretario`, modelo `sonnet`) lê o dia e devolve perfil, preferências (lista
     fechada, fonte "aprendida", nunca passa por cima da pessoa), fatos (memória com RAG, origem `aprendido`) e ideias
     de iniciativa. O Python confere tudo: segredo e saúde ficam de fora; mensagem com segredo nem vai para a IA;
     as conversas vão embrulhadas como dado;
  2. o **Python conta** a semana: a mesma frase, resolvida pelo Haiku 3 vezes na mesma ação (lista fechada:
     ver, compras, agenda de hoje/amanhã, e-mails, Spotify) vira **proposta de preset**;
  3. a Central mostra só a contagem ("Aprendi com o nosso dia: ...").
- **A pessoa decide** (`/v1/aprendizado`, contrato em `docs/api/CONTRATO.md`): preset e iniciativa ficam PENDENTES
  até o OK; perfil e atalhos podem ser vistos e apagados. O perfil vai, como dado, para o Haiku (entender o jeito de
  falar) e, com as iniciativas aprovadas, para o contexto do Maestro.
- **Iniciativa com horário** (`iniciativas.RodadaIniciativas`, a cada minuto): o Sonnet pode sugerir hora, dias e o
  que mostrar (lista fechada, a mesma do "ver": hoje, lembretes, contas, compras, aniversários, notas); o Python
  confere. Aprovada, o servidor manda o aviso no celular sozinho, no horário da pessoa, fora do silêncio, uma vez por
  dia (grava em `avisos_enviados` antes do push; janela de 60 min). Só lê e avisa: não grava nem manda nada em nome
  dela. `POST /v1/aprendizado/{id}/parar` desliga. Banco: `nuvem/020_iniciativas.sql`.
- **Lições do Maestro, compartilhadas** (`licoes.py`, `nuvem/019_licoes_maestro.sql`): depois dos trabalhos do
  Maestro, o Sonnet da noite escreve até 3 lições genéricas (o problema, o que funcionou, o que deu errado). O Python
  barra o que parece pessoal (e-mail, link, telefone, documento, valor, número comprido, segredo, saúde). Como valem
  para todos, ficam pendentes até o **administrador** aprovar (`/v1/aprendizado/licoes`). O Maestro busca as
  aprovadas (busca híbrida, `buscar_licoes`) antes de planejar. Precisa de `ORQUESTRIA_MEMORIA=ligada`.
- **Variáveis (Railway):** `ORQUESTRIA_APRENDIZADO=desligado` desliga; `ORQUESTRIA_APRENDIZADO_HORA` (HH:MM),
  `ORQUESTRIA_APRENDIZADO_FUSO` e `ORQUESTRIA_APRENDIZADO_MODELO` (precisa ter preço no `precos.json`). Sem o
  Gateway, desligado. Banco: `018_aprendizado.sql`, `019_licoes_maestro.sql` e `020_iniciativas.sql` (depois do
  015; e o 016 de novo no fim).
- **Pendência (06/12/2026, o usuário decidiu deixar para depois):** o visual novo do PC (`APP/lib/visual/`, o padrão
  do `.exe`) não tem a tela "O que aprendi"; a lâmpada ao lado de "Sugestões:" é só enfeite. A tela existe só no modo
  nuvem (`gerar_app_windows.bat -Modo nuvem`). No PC, por enquanto: `/aprendi`.
- **No app:** a lâmpada no topo abre "O que aprendi" (`APP/lib/v1/aprendizado_v1.dart`): sugestões (Aprovar /
  Agora não), o que faço sozinho (Parar), atalhos (Desfazer), o perfil (Esquecer) e, só para o admin, as lições.
- **No PC (Telegram e painel)** (`app/aprendizado/pc.py`, módulo `aprendizado`): cada conversa vai para o caderno do
  dia, na pasta privada (fora do Vault e do Drive; mensagem com segredo não entra). Às 23:30 (`aprendizado_hora`;
  "" desliga; `aprendizado_modelo`, padrão sonnet) o Sonnet, pela assinatura e sem ferramenta, lê o caderno como
  dado; o Python grava o perfil em `01_MEMORIA/PERFIL_APRENDIDO.md` e os fatos em `01_MEMORIA/APRENDIDO.md` (fato
  igual não repete). O perfil entra como dado no tradutor e em cada mensagem da conversa. As ideias vão na mensagem
  da noite e só viram algo se você pedir. `/aprendi` mostra; `/aprendi esquecer` limpa. PC desligado às 23:30:
  aprende ao ligar (até 6 h depois), com o dia anterior. Sem Supabase, o PC não tem atalhos nem lições.

## Segunda instalação (PLANTA, seção 14, 29/11/2026)
O mesmo código roda duas vezes no PC (ex.: o Secretário da esposa), cada uma com o seu `config.toml`:
- **Qual config:** `main.py --config C:/.../config.toml <comando>` ou a variável `ORQUESTRIA_CONFIG` (sem nenhum dos dois: o `config.toml` desta pasta). O supervisor repassa o `--config` ao motor.
- **Chaves por instalação:** `vault`, `pasta_privada` (o `.env`, a trava, o Telegram e o painel ficam nela), `cofre` (nome no Cofre do Windows; padrão `secretario_v3`), `painel_porta` (outra porta) e `modulos_desligados` (lista de nomes; nome desconhecido = configuração inválida).
- **`acesso_ao_pc = false`:** desliga todo módulo com `mexe_no_pc = True` na ficha. Sobem só Claude local e Maestro (presos à pasta do pedido, sem Bash nem rede), agenda, lista, e-mail, resumo, pesquisa, memória e vigia. Módulo novo nasce com `mexe_no_pc = True` (padrão seguro) e só fica de fora se declarar `False`; o `tests/test_segunda_instalacao.py` confere.
- **`main.py caminhos`:** mostra Biblioteca, pasta privada, status, registros, porta, cofre e módulos ligados (JSON). Os scripts do Windows leem daqui, nunca de caminho escrito à mão.
- **Scripts:** `inicio_automatico.ps1` e `bandeja.ps1` aceitam `-Nome SecretarioCasa -Config C:/.../config.toml`; `painel.ps1` aceita `-Config` e `-Atalho`; `conectar_google.py` e `configurar_telegram.py` aceitam `--config`. Na segunda instalação, o Telegram recusa o mesmo bot da primeira e nunca oferece o seu ID de usuário.
- **Criar uma instalação nova:** `scripts/nova_instalacao.py --pessoa "Nome" [--nome casa]` copia a Biblioteca modelo (`../modelo_biblioteca/`, sem nenhum dado da primeira instalação), cria a pasta privada e o `config.toml` (sem PC, P2 sempre pede ✅, cofre e porta próprios), confere tudo e imprime os próximos passos. Recusa pasta com conteúdo e cofre ou pastas da primeira instalação (`tests/test_nova_instalacao.py`).
- **Instalação da Renata (29/11/2026):** Biblioteca `Meu Drive/Biblioteca_renata`, pasta privada `~/.orquestria-renata`, cofre `secretario_renata`, painel 8766, tarefa `SecretarioRenata`. Falta o bot, o Google e o primeiro contato (P-50).
- **Não muda:** as rotinas leem o cofre `secretario_v3` (elas mexem no PC e não sobem sem acesso ao PC); o login do Claude é um só (a cota é dividida).

## Etapas 3 a 7 da planta (29/11/2026)
- **Abrir aplicativos:** `/abrir excel` ou "abre o navegador" (`app/modulos/aplicativos.py`, trabalho em `app/workers/aplicativos.py`). Mais programas: `aplicativos_extras = { spotify = "C:/.../Spotify.exe" }` no config.
- **Andamento:** `app/core/andamento.py`; diário em `07_SISTEMA_DADOS/andamento/`. O Maestro avisa começo, cada tarefa e fim.
- **Painel com 6 áreas:** `coletar()` em `app/painel/servidor.py` (Esperando você, Agora, Conversa, Feito, Aprendido, Saúde). O retrato do app do Claude usa o mesmo `coletar`.
- **Tomadas:** `app/integrations/tomadas.py`. Integração nova = uma `Tomada` (ações, nível, prova, desfazer, segredo, saúde) + o módulo. `tests/test_tomadas.py` confere o nível contra `permissions.py`.
- **Versão pública:** `python ../scripts/gerar_versao_publica.py --testar` (mapa privado em `~/.orquestria/mascara.toml`; saída em `../../OrquestrIA-v3-publico`).
- **Religar com código novo:** criar o arquivo `~/.orquestria/RELIGAR`; o motor sai com calma e o supervisor liga de novo.

## Como criar um módulo (29/11/2026)
Toda função nova (integração, aplicativo, rotina nova) entra assim. Exemplos prontos: `app/modulos/jogos.py` e `app/modulos/limpeza.py`.
1. **Tipo e nível** (lista fechada, de propósito num lugar só): o tipo em `app/core/contracts.py` (`TaskType`) e o nível P0/P1/P2 em `app/core/permissions.py` (`REGRAS`).
2. **O trabalho**: a tarefa, com `executar` (faz) e `verificar` (devolve a prova; sem prova, não conclui). Pode ficar em `app/workers/` ou no próprio módulo.
3. **A ficha** num arquivo de `app/modulos/` (molde em `app/modulos/base.py`): `tipos` (nome que você lê e se a resposta é curta), `comandos` (comando, linha do /ajuda e palavras soltas), `montar(servicos)` (recebe configuração, Claude, integrações e apagador), `tarefas()` e, se precisar: `horarios()` (o Agendador cria o pedido sozinho, todo dia ou 1 vez por semana), `frases` (texto solto entendido por regra fixa), `ajustar(decisao)` (muda a decisão de qualquer origem), `ligar(ligacoes)` (avisar no Telegram) e `rodada()` (algo a cada volta do motor, como o vigia; só lê e avisa).
4. **A classe no `CATALOGO`** de `app/modulos/__init__.py`. Só roda o que está nessa lista.
5. **Chave nova de configuração**: em `PADRAO`, no `app/config.py` (ele recusa chave desconhecida). Horário automático: declare em `horarios()` com a hora vinda da configuração (veja a limpeza).
6. Rodar `-m pytest`. O `tests/test_modulos.py` recusa tipo sem tarefa, sem nível ou sem nome; comando ou palavra repetidos; comando que a conversa não aceitaria; horário de tipo que não é do módulo ou com chave repetida.

Desde 29/11/2026 **toda função é módulo** (o jeito antigo, `app/core/comandos.py` e as listas no roteador, foi apagado). Frase solta entendida por regra fixa entra pela ficha (`frases = (Frase(ordem, entender),)`; ordem 10 = repetição, 20 = pesquisa/memória, 30 = lista) e um ajuste que vale para qualquer origem, até o Haiku, entra por `ajustar(decisao)` (ex.: a lista transforma lembrete sem hora em item do dia).

**Núcleo (o que sobra com o `CATALOGO` vazio, testado):** `/status`, `/pedidos`, `/ajuda`, `/teste`, `/teste_aprovacao`, `/autonomia` e `/novaconversa`; aprovação, freio e escada de autonomia; conversa, porta única e `/triagem`; tradutor Haiku; Agendador; porteiro e quarentena; e os serviços que os módulos recebem pelo `Servicos` (lista do dia, integrações, apagador, Claude). Todo texto livre vai para a conversa (com `porta_unica` ligada, passa antes pela porta: Secretário ou Code). Pedido de um tipo sem módulo ligado (ex.: o Haiku escolheu a lista e ela está desligada) responde "Essa função não está ligada neste PC. Nada foi feito." e não vira pedido.

## Pronto (com teste)
| Módulo | O que faz |
|---|---|
| `main.py` | Linha de comando (acima) |
| `app/motor.py` | Monta as peças. Roda o laço (parada a pedido, sinal de vida a cada 60 s, backup diário, arquivamento) e grava `07_SISTEMA_DADOS/system_status.json` |
| `app/supervisor.py` | Religa o motor se ele cair, com espera crescente de 5 s até 5 min. Avisa no Telegram. Não religa se você pediu parada, se a configuração estiver errada ou se já houver outra cópia rodando |
| `app/diagnostico.py` | Saúde numa tela, sem gastar cota |
| `app/config.py` | Lê o `config.toml` (opcional). Recusa chave desconhecida, segredo no config e `.env` dentro do Vault |
| `app/lifecycle.py` | Trava contra duas cópias rodando. A trava é do Windows e some sozinha se o processo morrer |
| `app/core/contracts.py` | Secretary Task Contract 1.0: lista fechada de tipos e as transições do FLUXO. Nada é concluído sem evidência |
| `app/core/state_manager.py` | Um JSON por pedido em `07_SISTEMA_DADOS/requests/`, com gravação atômica. Aponta cópias de conflito do Drive e arquiva o que é antigo |
| `app/core/idempotency.py` | Mesma entrada vira o mesmo pedido. O diário de efeitos confere antes de repetir algo que pode já ter acontecido |
| `app/core/permissions.py` | P0/P1/P2 por tipo. A aprovação fica presa ao pedido, à rodada e ao conteúdo, e vale 7 dias |
| `app/core/quarentena.py` | Texto de terceiros é dado, nunca ordem: marca a origem do texto de fora e só deixa o agente do PC apagar o que o usuário citou no pedido. Item só dentro da pasta citada e fora do critério ("os zips", "as fotos", "tudo") vira um pedido `apagar_confirmar` (P2, sempre pede ✅; `TarefaApagarConfirmado`). Mensagem encaminhada no Telegram (`origem_encaminhada` em `app/telegram/handlers.py`) nunca passa pelo roteador: vira `encaminhada_ler` (P0, `TarefaEncaminhadaLer`, Haiku sem ferramenta nenhuma). Arquivo de terceiros se lê pelo `/ler` (`TarefaLer`: cópia isolada, só a ferramenta de ler) |
| `app/core/autonomia.py` | Escada (Fase 8): depois de N aprovações seguidas, o sistema pergunta se pode subir, e o pedido de subir é P2. Hoje só sobem o e-mail (por destinatário) e o teste. Recusa zera a contagem; falha autônoma volta para "pergunta sempre" |
| `app/core/orchestrator.py` | Leva cada pedido pelo caminho P0, P1 ou P2, consultando a escada |
| `app/core/router.py` | Comandos do núcleo (lista fechada). Os dos módulos entram pelo `Roteador.registrar` (comando, ajuda, palavras soltas), `registrar_frase` e `registrar_ajuste`. Nunca importa `app.modulos` |
| `app/modulos/` | Encaixe de módulos (29/11/2026): ficha em `base.py`, `CATALOGO`, `instalar`, `horarios` e `rodadas` em `__init__.py`. Hoje (na ordem da ajuda): Claude local, Maestro, agenda, lista do dia, e-mail, rotinas, resumo da manhã, pesquisa, memória, mãos no PC, leitor, programar, jogos, limpeza e vigia |
| `app/telegram/` | Bot (long polling), dono único com pareamento, botões presos ao conteúdo, avisos de andamento |
| `app/agents/claude_cli.py` | Chama o `claude -p` pela assinatura (sem chave de API), com ferramentas limitadas e pasta da tarefa |
| `app/painel/servidor.py` | Painel do Maestro (etapa 4): página local só de leitura (`main.py painel`, aberta por `scripts/painel.ps1` no Edge em modo app). Só 127.0.0.1, confere Host e Origin, senha de sessão em `<pasta_privada>/painel/senha`, só GET. Não aprova, não cria pedido, não escreve no estado e não mexe na trava do motor |
| `app/api/porta.py` | Porta do motor (P-56, Fase 0): FastAPI para os apps (`main.py porta`, porta 8766 = `api_porta`). `GET /vivo` sem senha; `GET /tarefas` (lista do dia nas colunas do kanban) com senha em `<pasta_privada>/api/senha`, nova a cada vez que liga; `/docs` para testar. Mesmas proteções do painel: só 127.0.0.1, confere Host e Origin, sem CORS. **Fase 1 (02/12/2026):** `POST /tarefas/{id}/mover` (`{coluna, chave, motivo}`, JSON, campos fechados) NÃO mexe na lista: cria um pedido P1 de origem `app` (concluir, reabrir, pôr em espera ou retomar, pelo número do item; a porta escolhe o tipo, nunca o app), espera o motor até 10 s e devolve a frase. Motor desligado = 503 e nenhum pedido. "Feito → Em espera" é recusado (seriam dois pedidos). A mesma `chave` (uma por gesto) devolve o mesmo pedido. Pedido do app que o motor só pega depois de 60 s falha sem mexer (`PRAZO_POR_ORIGEM_S` no orquestrador) |
| `app/painel/retrato.py` + `app/painel/app_claude/painel_app.html` | Painel do Maestro como app do Claude (27/11/2026): o motor grava, numa linha de execução própria, o retrato do painel em `<pasta_privada>/painel/estado.json` a cada `painel_retrato_s` (10 s; 0 = desligado). A página do app tem acesso total, mas só lê o retrato e a conversa e só grava na caixa de entrada do chat (um teste garante). Nunca derruba o motor |
| `app/agents/conversa.py` | Maestro único (27/11/2026): `Conversa` (sessão do Claude Code continuada com `--resume`, guardada em `<pasta_privada>/conversa/sessao.json`; Vault como pasta, só Read/Glob/Grep; resposta em JSON com `resposta` e até 3 `comandos` com barra, filtrados pela lista do roteador) e `ServicoConversa` (fila única numa linha própria; entrega a resposta ao canal e espelha o Telegram no painel) |
| `app/core/porta.py` | Porta única (PLANTA, etapa 2, 27/11/2026, `porta_unica`): texto livre vai para o Secretário (a conversa) ou para o Code. Desde 28/11/2026 o Code é uma conversa própria com o Opus (`code_modelo`, sessão em `<pasta_privada>/conversa_code/`, fila separada, só lê o Vault): responde direto e, só quando o pedido precisa criar ou mudar arquivos, devolve `/maestro ...` (plano + seu ✅). `/novaconversa` esquece as duas. Ordem: "code:"/"secretário:" no começo → já aprendido → palpite do Haiku (sem ferramentas, só com certeza ≥ `porta_certeza`) → botão "Secretário ou Code?" no Telegram e no painel. 3 escolhas iguais (`porta_repeticoes`) para o mesmo jeito de pedir (as 2 primeiras palavras que importam) = vai sozinho, com botão "↪️ Era para o outro" (correção pesa 2). `/triagem` mostra o aprendido; `/triagem esquecer <palavras>` desfaz. Aprendido em `07_SISTEMA_DADOS/triagem.json`; texto esperando botão em `<pasta_privada>/triagem/pendentes.json` (vence em 24 h). Comando sugerido pela IA da conversa sai com a etiqueta `telegram_ia`/`painel_ia` ("sugerido pela IA"): `telegram_ia` roda como se fosse seu (decisão "tudo liberado") |
| `app/workers/tarefa_programar.py` | `/programar` (cópia isolada + testes pelo Python + commit no ramo) , `programar_aplicar` (P2 sempre: sobe o ramo e abre o pedido de revisão no GitHub) e `programar_atualizar` (`/atualizar`, P2 sempre: avança o main até o do GitHub, testa, volta se falhar, religa) |
| `app/painel/chat.py` | Chat do Painel do Maestro (27/11/2026, `painel_chat`): a página grava só a sua mensagem em `<pasta_privada>/painel/entrada/<id>.json`; uma linha de execução própria passa o texto pelo MESMO roteador do Telegram e responde em `<pasta_privada>/painel/conversa.json` (só o Python escreve), acompanhando o pedido até o fim. Origem `painel` fica fora de `ORIGENS_DO_DONO`: todo P2 vindo do chat pede o seu ✅ no Telegram. Arquivo estranho na caixa é descartado; mensagem repetida não vira pedido dobrado |
| `app/core/porteiro.py` | Porteiro do modo PC (P-42): o Claude CLI o chama antes de cada ferramenta; abre o comando por dentro (`powershell -Command`, `cmd /c`, `python -c`, scripts) e barra só as exceções. Erro nele = barrado; sem ele, o modo PC não roda. Registro em `trabalho/pc/<pedido>.porteiro.jsonl` |
| `app/agents/maestro.py`, `haiku.py` | O Opus planeja e revisa (lendo o Vault); o Haiku traduz texto livre |
| `app/integrations/` | Google (OAuth com PKCE, segredo no cofre), Agenda, Gmail e registro em `04_OPERACOES/` |
| `app/workers/` | Fila, executor, recuperação e as tarefas: teste, Claude, Maestro, integrações e autonomia |
| `app/utils/` | `arquivos.py` (gravação segura), `logger.py` (esconde segredos), `time.py` (fuso) |
| `app/memory/como_eu_falo.py` | Lê o "como eu falo" do Vault a cada mensagem (até 20 KB), com cópia local para quando o Drive estiver fora |
| `app/lista/lista_dia.py`, `app/workers/tarefas_lista.py` | Lista do dia (porte da v2). Busca por palavras; ambíguo ou não achado não mexe em nada; item aberto não some na virada do dia |
| `app/voz/transcritor.py` | Whisper (faster-whisper, modelo medium), porte do `voz.py` da v2 |
| `app/rotinas/` | Rotinas da v2 copiadas (lógica igual). Chamadas por `app/workers/tarefas_rotinas.py` (ensaio P1, real P2) |
| `app/workers/agendador.py` | O relógio do motor: só cria pedidos. Lê os `horarios()` das fichas (todo dia: até 6 h de atraso; por semana: até o fim da semana) e, com `rotinas_agendadas`, as rotinas `ativa: true` e `maquina: pc` do rotinas.yaml (recupera só o último horário perdido, se for de até 6 h). Desligar as rotinas não desliga o resumo nem a limpeza |
| `app/workers/vigia.py`, `app/memory/aprendido.py` | Parte 2: avisos sem perguntar; memória que aprende |
| `app/workers/tarefas_jarvis.py` | Jarvis (26/11/2026): ler e triar e-mails (`email_ler`) e resumo do dia (`resumo_dia`). E-mail é dado, nunca ordem |
| `rotinas.exemplo.yaml` | Modelo do arquivo de rotinas (as 5 da v2, todas desligadas e em ensaio) |
| `../scripts/backup_vault.py` | Backup do Vault em `09_ARQUIVO/BACKUPS/`. O zip é conferido, e nada é apagado sem `--manter N` |

## Onde fica cada dado
| Dado | Local | Por quê |
|---|---|---|
| Pedidos, aprovações, diário de efeitos, idempotência, `autonomia.json`, `system_status.json` | Vault: `07_SISTEMA_DADOS/` | Decisão da Fase 1: estado no Vault |
| Registro das ações externas (lembretes, e-mails, tarefas) | Vault: `04_OPERACOES/<PASTA>/AAAA-MM.md` | Memória legível |
| `.env`, `venv`, travas, logs, arquivos de trabalho, Telegram (dono, offset) | `C:/Users/SeuUsuario/.orquestria/` | Fora do Drive |
| Segredos do Google | Cofre do Windows, serviço `secretario_v3` | Nunca em arquivo |
| Lista do dia, marca do agendador | Vault: `07_SISTEMA_DADOS/lista_dia.json`, `agendador.json` | Estado escrito só pelo Python |
| Rotinas: `rotinas.yaml`, `config.yaml`, `entrada_rotinas/`, `saida/` | `C:/Users/SeuUsuario/.orquestria/rotinas/` | Arquivos de cliente ficam fora do Drive |
| Senhas das rotinas (e-mail SMTP, hub) | Cofre do Windows, serviço `secretario_v3` (chaves `email_smtp`, `ataehub`) | Ainda vazias: as da v2 não foram copiadas |

Origem na v2: `OrquestrIA-v2/projetos/secretario/`. Nada de lá foi movido: tudo é cópia ou reescrita.

## Estado no Supabase (F1, 04/12/2026)
O motor guarda os pedidos em arquivos (padrão, como sempre) **ou** no Supabase, escolhido no `config.toml`:
`estado_backend = "arquivos"` (PC, nada muda) ou `"supabase"` (servidor na nuvem). No modo Supabase, o motor lê
`SUPABASE_URL` e `SUPABASE_CHAVE_SERVICO` do ambiente (nunca do código) e precisa do `nuvem/010_corpo.sql` rodado.
Peças: `app/core/armazem.py` (interface e fábrica), `estado_supabase.py`, `aprovacoes_supabase.py`,
`idempotencia_supabase.py`, `registros.py` (Central de Atividades, auditoria, custo) e `app/nuvem/postgrest.py`.
Todo pedido na nuvem tem `dono` e `espaco`; pedido de outro dono responde "não existe".

## Ainda não feito (está em PENDENCIAS.md)
- Busca no Vault (`memory/`): o Maestro lê o Vault direto, com Read, Glob e Grep.
- Botão "desfazer" das ações P1.

## Mãos do Windows (02/12/2026, `app/maos`)
As ações que servem para qualquer app (abrir link, abrir programa, processo rodando, janelas do processo, tecla de mídia, esperar com conferência) ficam em `app/maos/__init__.py`. Cada app é uma ficha em `app/maos/fichas.py` (caminhos, processo, links e como conferir, obrigatório). App novo = ficha nova, não módulo novo. O `/abrir` e o Spotify já usam. Arquitetura e próximas fases: Vault, `02_PROJETOS/orquestria-v3/MAOS.md`.

Retirado: Ollama (decisão de 24/11/2026) e o vigia de 2 máquinas.

Estado do projeto: `C:/Users/SeuUsuario/Meu Drive/Biblioteca_v3/02_PROJETOS/orquestria-v3/RESUMO_ATUAL.md`.
