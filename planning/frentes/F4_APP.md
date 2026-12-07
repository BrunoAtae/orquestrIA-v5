---
titulo: Plano de implementação — F4 App (Android e Windows)
status: rascunho para revisão do dono
data: 2026-12-04
leva: 2 (par com F3 Servidor)
depende_de: F1 juntada ao principal; contrato da API da F3 (Tarefa 1 dela). Até o servidor existir, API simulada.
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md), [App](../08_APP.md), [Logs](../07_LOGS_E_ATIVIDADES.md), [Maestro](../05_MAESTRO.md), [Mãos locais](../09_MAOS_LOCAIS.md), [F3](F3_SERVIDOR.md), [F5](F5_SECRETARIO.md), [F7](F7_INTEGRACOES.md)
---

# F4 App — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`).
> **Caminhos:** escritos com `APP/`. Se a Leva 0 já rodou, leia `client/`. Comandos (`flutter test`, `flutter analyze`) rodam de dentro dessa pasta.

**Objetivo:** o app Flutter que já existe passa a falar **só com a API do servidor na nuvem** (`/v1`, da F3), com login do Supabase, e ganha as telas da plataforma: conversa com o Secretário, Central de Atividades, aprovação do plano do Maestro com custo em % da cota, e lista/lembretes/contas. No Windows, o app vira as **mãos locais** do PC.

**Arquitetura:** o app atual continua funcionando como está (PC pela porta local, celular pela caixa do Supabase) enquanto o novo caminho nasce **ao lado**, numa pasta nova `lib/v1/`. Um único `ClienteApiV1` fala com o servidor. Ele recebe um `Transporte` (`http.Client`): no uso real, o servidor; nos testes e no desenvolvimento, a **`ApiSimulada`**, que responde exatamente os JSON de exemplo do `docs/api/CONTRATO.md`. Uma configuração (`--dart-define=ORQUESTRIA_API=simulada|<url>`) escolhe o caminho. Sem ela, o app abre como hoje. O login reaproveita o que o `lib/nuvem.dart` já faz com o Supabase Auth (entrar, renovar o passe, guardar a sessão).

**Tecnologia:** Flutter/Dart (já usados), pacote `http` (já no `pubspec.yaml`) e `package:http/testing.dart` (`MockClient`) nos testes. **Nenhuma dependência nova** sem o OK do dono (ver pendências).

**Spec:** `planning/08_APP.md`, `07_LOGS_E_ATIVIDADES.md`, `05_MAESTRO.md` (aprovação e custo), `09_MAOS_LOCAIS.md`, `docs/api/CONTRATO.md` (F3) e as seções 8 e 10 do `PLANO_MESTRE.md`.

## Restrições globais

- Ramo `frente/app`. Mexer **só** em `APP/` (código novo em `lib/v1/`, testes em `test/v1/`; nas telas atuais, só o mínimo para abrir o caminho novo) e nos documentos desta frente em `planning/frentes/F4_*.md` (como a F1 fez com a auditoria). Fora disso: **não muda**; anota no resumo.
- **O app é só tela** (Etapa 8): nenhuma regra de segurança fica nele. Ele nunca fala direto com o banco nem com a IA no caminho novo. Tudo que ele esconde (ex.: botão de admin) o servidor também recusa.
- **O app nunca escolhe o tipo do pedido:** manda texto pelo `POST /v1/mensagens`; quem decide é o servidor (regra da F3).
- **Nunca** mandar `dono` ou `espaco` no corpo: o servidor recusa (F3, ponto de atenção 2). O dono vem só do login.
- Segredos: o app só leva a **URL** e a **chave pública** do Supabase (que já são públicas por natureza). Nada de chave de serviço, de API ou do Firebase dentro do `.apk`/`.exe` (tudo que vai por `--dart-define` pode ser lido de dentro do app).
- O passe do login fica guardado como hoje (`GuardaSessaoNoArquivo`, na pasta particular do app). Trocar por cofre do aparelho é decisão do dono (pendência).
- **Sem contador de token nem dinheiro** para o usuário: o custo do Maestro aparece só como **% da cota** (Etapa 5).
- **Falha aparece como falha** (Etapa 7): nenhuma tela mostra "concluído" para algo que falhou.
- Placar da base: rodar `flutter test` e `flutter analyze` antes da Tarefa 1 e anotar. No fim, só mais testes passando e `analyze` sem aviso novo.

## Pontos de atenção na revisão

1. **Passe vencido no meio do uso** (`401 login_vencido`): o app renova o passe **uma vez** e repete a chamada; falhou de novo → tela de login. Nunca laço (Tarefa 2, `test_renova_uma_vez_e_repete`, `test_renovacao_falhou_vai_para_login`).
2. **Mensagem mandada duas vezes** (rede caiu e o usuário tocou de novo): o mesmo `Idempotency-Key` é reenviado na repetição automática; um toque novo gera chave nova (Tarefa 2, `test_repeticao_usa_a_mesma_chave`).
3. **Aprovar plano velho:** o app aprova pelo `request_id` mostrado; se o servidor responder `409 ja_decidido`, a tela atualiza e mostra o que valeu. Nunca mostra "aprovado" sem a resposta do servidor (Tarefa 5, `test_409_atualiza_e_nao_finge`).
4. **Mãos locais executando trabalho que não é deste PC ou com o botão desligado:** o app só busca trabalho com o botão "permitir" ligado, e só executa tipos de uma **lista fechada**. Tipo desconhecido → devolve `ok=false` "este app ainda não sabe fazer isso" (Tarefa 8, `test_tipo_desconhecido_volta_falhou`, `test_botao_desligado_nao_busca`).
5. **Rotas da F5/F7 ainda não prontas (`501 ainda_nao`):** a tela mostra "Em breve" e não quebra (Tarefa 6, `test_501_mostra_em_breve`).

---

## Tarefa 0: Leitura, auditoria do app e placar (sem alterar nada)

- [ ] Ler `planning/00_INDICE.md`, `08_APP.md`, `07_LOGS_E_ATIVIDADES.md`, `05_MAESTRO.md`, `09_MAOS_LOCAIS.md`, `frentes/00_LEIA_PRIMEIRO.md`, `frentes/F3_SERVIDOR.md` (Tarefas 1, 5 e 6 e "Combinados com a F4") e `docs/api/CONTRATO.md`. **Se o contrato ainda não existir, parar e combinar com o dono** (pedido da `11_FRENTES.md`).
- [ ] Auditar o app atual: `lib/porta.dart` (`FonteTarefas`, `PortaDoMotor`), `lib/nuvem.dart` (`ClienteNuvem`, `Sessao`, `GuardaSessao*`, push), `lib/main.dart`, `lib/inicio.dart`, `lib/conversa.dart`, `lib/avisos.dart`, `lib/celular.dart` (leitura de notificações de banco no Android). Escrever em `planning/frentes/F4_AUDITORIA.md` a tabela **reaproveitar / adaptar / aposentar depois**.
- [ ] Anotar quais telas atuais **não** têm rota na API v1 (hoje: kanban, humor, metas, finanças). Elas continuam no caminho antigo até haver rota; não é desta frente criar rota.
- [ ] Rodar `flutter test` e `flutter analyze`; anotar o placar.
- [ ] Commit só do `F4_AUDITORIA.md`: `F4: auditoria do app e placar de partida`.

---

## Tarefa 1: Modelos do contrato v1 + API simulada

**Arquivos:**
- Criar: `lib/v1/modelos_v1.dart`, `lib/v1/simulada.dart`
- Criar: `test/v1/exemplos/*.json` (cópia **exata** dos JSON de exemplo do `docs/api/CONTRATO.md`)
- Teste: `test/v1/modelos_v1_test.dart`, `test/v1/simulada_test.dart`

**Interfaces:**
- Classes com `deJson`/`paraJson` para cada modelo do contrato: `Eu`, `PedidoCriado`, `PedidoResumo`, `PedidoDetalhe`, `Atividade`, `AtividadeDetalhe`, `PC`, `TrabalhoPC`, `ConfigAdmin`, `ErroApi{erro (frase), codigo (slug)}`. **Nomes de campos = os do contrato**, sem tradução.
- `ApiSimulada.cliente() -> http.Client` (um `MockClient`) que responde cada rota com o exemplo do contrato, guarda o que foi pedido em memória (mensagens, aprovações, PC cadastrado) e responde `501 ainda_nao` nas rotas reservadas à F5/F7, igual ao servidor real nesta fase.

- [ ] **Testes que falham:** `test_cada_exemplo_do_contrato_vira_modelo_e_volta_igual` (lê todos os `test/v1/exemplos/*.json`), `test_campo_desconhecido_nao_quebra` (servidor novo com campo a mais), `test_simulada_responde_todas_as_rotas_do_contrato` (lista de rotas igual à tabela da F3, Tarefa 1).
- [ ] Rodar `flutter test test/v1/`: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: modelos do contrato v1 e API simulada`.

---

## Tarefa 2: `ClienteApiV1` (login, renovação, erros, idempotência)

**Arquivos:**
- Criar: `lib/v1/cliente_v1.dart`
- Modificar: `lib/nuvem.dart` (**só** tornar reaproveitáveis `Sessao`, `GuardaSessao` e a renovação do passe; o `ClienteNuvem` continua igual para o caminho antigo)
- Teste: `test/v1/cliente_v1_test.dart`

**Interfaces:**
- `ClienteApiV1({required Uri base, required http.Client transporte, required SessaoSupabase sessao, void Function()? aoPerderLogin})`.
- Um método por rota do contrato: `eu()`, `mandarMensagem(texto, {String? chave})` (manda `Idempotency-Key`; sem `chave` gera uma nova), `pedidos({status, limite})`, `pedido(id)`, `aprovar(id)`, `recusar(id, {motivo})`, `atividades({limite, antesDeId})`, `detalhesAtividade(id)`, `cadastrarDispositivo(token)`, `descadastrarDispositivo(token)`, `cadastrarPC(nome)`, `permitirPC(pcId, bool)`, `buscarTrabalho(pcId)`, `devolverResultado(pcId, id, ResultadoPC)`, `configAdmin()`, `mudarConfigAdmin(...)`.
- Todo erro vira `ErroApiV1(codigo, frase)` com a **frase do servidor** (`erro`) quando vier; sem frase → frase pronta do app por `codigo` (lista do contrato: `entrada_invalida`, `sem_login`, `login_vencido`, `sem_permissao`, `nao_existe`, `ja_decidido`, `devagar`, `ainda_nao`, `login_indisponivel`, `banco_indisponivel`). Rede caída → `codigo = "sem_rede"`.
- `401 login_vencido` → renova o passe uma vez (`SessaoSupabase.renovar()`) e repete com o mesmo corpo e o mesmo `Idempotency-Key`. `401 sem_login` ou renovação falhou → `aoPerderLogin()`.

- [ ] **Testes que falham:** `test_manda_bearer_em_toda_rota_menos_vivo`, `test_nunca_manda_dono_nem_espaco` (inspeciona todos os corpos enviados), `test_renova_uma_vez_e_repete`, `test_renovacao_falhou_vai_para_login`, `test_repeticao_usa_a_mesma_chave`, `test_erro_mostra_a_frase_do_servidor`, `test_sem_rede_vira_frase`, `test_503_banco_indisponivel_vira_frase`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA. Os testes antigos de `nuvem_test.dart` continuam passando.
- [ ] Commit: `F4: cliente da API v1 com login, renovacao e erros em portugues`.

---

## Tarefa 3: Login e escolha do caminho (novo ao lado do antigo)

**Arquivos:**
- Criar: `lib/v1/entrada_v1.dart` (tela de login e o "casco" do modo nuvem), `lib/v1/configuracao_v1.dart`
- Modificar: `lib/main.dart` (só a escolha: com `ORQUESTRIA_API` definido abre o modo nuvem; sem ele, o app de hoje)
- Teste: `test/v1/entrada_v1_test.dart`

**Interfaces:**
- `ConfiguracaoV1.doAmbiente()`: lê `ORQUESTRIA_API` (`simulada` ou URL `https://…`), `SUPABASE_URL` e `SUPABASE_CHAVE_PUBLICA` por `String.fromEnvironment`. URL que não é `https` (fora de `simulada` e `http://127.0.0.1` para teste local) → recusa com frase.
- Tela de login: e-mail e senha (Supabase Auth, o mesmo fluxo do `ClienteNuvem.entrar`). Depois do login, chama `GET /v1/eu` e guarda `usuario_id`, `espaco_pessoal` e `admin` só para mostrar (o servidor confere de novo em tudo).
- Casco do modo nuvem com abas: **Conversa**, **Atividades**, **Aprovações**, **Lista** (lembretes/contas/compras). No Windows, mais **Este PC** (Tarefa 8). Aba de admin só se `admin == true`.

- [ ] **Testes que falham (widget):** `test_sem_configuracao_abre_o_app_antigo`, `test_simulada_abre_o_login`, `test_login_ok_mostra_as_abas`, `test_url_sem_https_recusada`, `test_aba_admin_so_para_admin`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: login e modo nuvem ao lado do app atual`.

---

## Tarefa 4: Conversa com o Secretário e Central de Atividades

**Arquivos:**
- Criar: `lib/v1/conversa_v1.dart`, `lib/v1/atividades_v1.dart`
- Teste: `test/v1/conversa_v1_test.dart`, `test/v1/atividades_v1_test.dart`

**Interfaces e regras:**
- Conversa: o texto vai por `mandarMensagem`; a bolha fica "enviando…" até o `202`, e "pensando…" enquanto o pedido não termina (`GET /v1/pedidos/{id}` a cada 2 s por até 60 s; depois, a cada 15 s; o push "O Secretário respondeu" antecipa). Resposta = `resultado` em texto simples do `PedidoDetalhe`. Falhou → bolha de falha com a frase do servidor.
- Central de Atividades (Etapa 7, opção A): lista `GET /v1/atividades` em linguagem simples, mais novo primeiro, rolagem pede a próxima página com `antes_de_id`. Ícone por `situacao` (`ok` / `falhou` / `andamento`). Botão **"ver detalhes"** abre `GET /v1/atividades/{id}/detalhes` e mostra etapas, agentes, tempo, motivo da falha e aprovações, como vierem.
- Reaproveitar o visual atual de `lib/conversa.dart` (bolhas, cores das preferências) sem mudar a tela antiga.

- [ ] **Testes que falham:** `test_mensagem_vira_bolha_e_resposta`, `test_falha_aparece_como_falha`, `test_atividades_paginadas_com_antes_de_id`, `test_ver_detalhes_mostra_o_que_veio`, `test_falhou_nunca_tem_icone_de_ok`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: conversa e Central de Atividades no modo nuvem`.

---

## Tarefa 5: Aprovações (planos do Maestro com custo em % da cota)

**Arquivos:**
- Criar: `lib/v1/aprovacoes_v1.dart`
- Teste: `test/v1/aprovacoes_v1_test.dart`

**Interfaces e regras:**
- Lista `GET /v1/pedidos?status=awaiting_approval`. Cada cartão mostra o resumo em linguagem simples e, quando o pedido é um plano do Maestro, **o plano** e **"deve usar ~N% da sua cota"**. Cota insuficiente → mostra as duas saídas que o servidor oferecer (versão mais simples / esperar o próximo mês), sem botão de aprovar.
- Botões **Aprovar** e **Recusar** (com motivo opcional ≤ 300). Só mostra o resultado depois da resposta do servidor. `409 ja_decidido` → recarrega e mostra o que valeu.
- Os campos do plano e da cota **dependem do contrato** (ver "Combinados com a F3 e a F6"). Enquanto não existirem, o cartão mostra só o resumo (o app não inventa número).

- [ ] **Testes que falham:** `test_plano_mostra_porcentagem_inteira`, `test_sem_campo_de_cota_nao_inventa_numero`, `test_cota_insuficiente_sem_botao_aprovar`, `test_409_atualiza_e_nao_finge`, `test_recusar_manda_motivo`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: aprovacoes com custo em porcentagem da cota`.

---

## Tarefa 6: Lista, lembretes e contas (telas prontas para as rotas da F5)

**Arquivos:**
- Criar: `lib/v1/lista_v1.dart`
- Teste: `test/v1/lista_v1_test.dart`

**Regras:**
- Telas de **lembretes**, **contas** e **compras** lendo `/v1/lembretes`, `/v1/contas`, `/v1/compras` com as formas que a F5 detalhar no `CONTRATO.md` (F5, Tarefa 8). Criar item **pelo texto** vai pela conversa (`POST /v1/mensagens`, "me lembra de…"): o app não monta o pedido.
- Enquanto a rota responder `501 ainda_nao`: aba com "Em breve" (sem erro vermelho).
- Confirmação das fotos de receita e boleto ("Está certo? sim / corrigir", F5 Tarefa 6): botões que mandam a resposta como mensagem; o app nunca grava nada sozinho.

- [ ] **Testes que falham:** `test_501_mostra_em_breve`, `test_contas_ordenadas_por_vencimento_como_vieram` (o app não reordena por regra própria), `test_confirmar_foto_manda_mensagem`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: telas de lista, lembretes e contas (com Em breve)`.

---

## Tarefa 7: Avisos push saindo do servidor

**Arquivos:**
- Criar: `lib/v1/push_v1.dart`
- Modificar: `lib/avisos.dart` (só ligar o caminho novo; o antigo continua no modo antigo)
- Teste: `test/v1/push_v1_test.dart`

**Regras:**
- No modo nuvem, o token FCM do aparelho vai por `PUT /v1/dispositivos` (e `DELETE` ao sair da conta). **Não** grava mais na tabela do Supabase direto (isso é o caminho antigo).
- Tocar no aviso abre a aba certa: "O Secretário respondeu" → Conversa; "🔐 Um pedido precisa do seu OK" → Aprovações.
- O aviso nunca traz conteúdo da conversa (regra da F3); o app também não pede.

- [ ] **Testes que falham:** `test_token_vai_para_a_api_no_modo_nuvem`, `test_sair_descadastra`, `test_toque_abre_a_aba_certa`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: push pelo servidor no modo nuvem`.

---

## Tarefa 8: Windows — "este PC" e mãos locais

**Arquivos:**
- Criar: `lib/v1/este_pc_v1.dart` (tela), `lib/v1/maos_locais.dart` (o laço e o executor)
- Criar: `planning/frentes/F4_ACOES_LOCAIS.md` (pendência 9 do Plano Mestre: o que migra)
- Teste: `test/v1/maos_locais_test.dart`

**Interfaces e regras:**
- Primeira abertura no Windows: `POST /v1/pcs` (nome do PC) e guarda o `pc_id` na pasta particular do app.
- Botão **"permitir que o OrquestrIA use este PC"** → `PUT /v1/pcs/{pc_id}/permissao`. Desligado = o app **não busca** trabalho.
- Ligado: `GET /v1/pcs/{pc_id}/trabalho` a cada 15 s (combinado com a F3). O PC sempre chama; nunca abre porta para fora.
- Executor com **lista fechada** de tipos. Nesta frente, só o que é seguro e já existe no motor atual: `abrir_programa` (só nomes de uma lista de programas cadastrada pelo usuário no próprio app) e `abrir_pasta`. Tipo fora da lista → `ok=false`, "este app ainda não sabe fazer isso".
- **Apagar/mover arquivos não entra nesta frente.** Quando entrar, será com as mesmas travas de hoje (Lixeira, pastas protegidas, limite por pedido) e com o OK pedido **no servidor antes** de virar trabalho (F3, Tarefa 6).
- Resultado → `POST .../resultado` com `resumo ≤ 500`; o servidor registra na Central e na auditoria.
- `F4_ACOES_LOCAIS.md`: tabela de cada ação local atual (`app/modulos/pc.py`, `aplicativos.py`, `limpeza.py`, `jogos.py`, `workers/spotify_tela.py`) → migra para o app / vira integração (Spotify vai para a F7) / aposenta, com o motivo. Decisão final é do dono.

- [ ] **Testes que falham:** `test_botao_desligado_nao_busca`, `test_busca_a_cada_15s_com_relogio_falso`, `test_tipo_desconhecido_volta_falhou`, `test_programa_fora_da_lista_recusado`, `test_resultado_vai_com_resumo_curto`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: Windows como maos locais (lista fechada) e mapa das acoes locais`.

---

## Tarefa 9: Aviso de versão nova + gerar `.apk` e `.exe`

**Arquivos:**
- Criar: `lib/v1/versao_v1.dart`
- Criar: `APP/GERAR_APK_E_EXE.md` (passo a passo para leigo)
- Teste: `test/v1/versao_v1_test.dart`

**Regras (pendência 8 do Plano Mestre):**
- Proposta para o dono aprovar: a versão nova é publicada como **Release do GitHub** (o repositório é público), com o `.apk` e o `.zip` do Windows anexados. O app consulta a última Release ao abrir (no máximo 1 vez por dia), compara com a própria versão (`pubspec.yaml`) e mostra "Versão nova disponível" com o botão que abre o link. **Não** instala sozinho (sem certificado, o Windows avisaria de qualquer jeito).
- Alternativa, se o dono preferir: o servidor responder a versão do app em `GET /vivo` (pedido à F3).
- `GERAR_APK_E_EXE.md`: `flutter build apk --release --dart-define=...`, `flutter build windows --release --dart-define=...`, onde fica cada arquivo, como guardar a chave de assinatura do Android **fora do Git** (se perder, não dá para atualizar o app instalado), e o aviso do SmartScreen ("Mais informações" → "Executar assim mesmo").

- [ ] **Testes que falham:** `test_versao_maior_mostra_aviso`, `test_mesma_versao_nao_avisa`, `test_sem_internet_nao_quebra`, `test_consulta_no_maximo_uma_vez_por_dia`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F4: aviso de versao nova e passo a passo do apk e do exe`.

---

## Tarefa 10: Prova ponta a ponta + resumo ao dono

- [ ] `test/v1/prova_f4_test.dart`, com a `ApiSimulada`: login → conversa (mensagem e resposta) → atividade aparece na Central → plano do Maestro aparece com "~N% da cota" → aprovar → atividade "ok" → no Windows: cadastrar PC, permitir, receber `abrir_pasta`, devolver resultado.
- [ ] `flutter test` e `flutter analyze` inteiros; placar no resumo.
- [ ] Se houver Flutter com Android/Windows no ambiente: gerar `.apk` e `.exe` de verdade e anotar o tamanho. Sem isso: anotar "não gerado aqui". **Não fingir.**
- [ ] Commit: `F4: prova ponta a ponta`.
- [ ] Resumo ao dono, em português simples: como abrir o modo nuvem, o que já funciona com a API simulada, o que depende do servidor real (F3) e da F5/F6/F7, e o link do `GERAR_APK_E_EXE.md`.

## Combinados com a F3 (Servidor, frente do dono)

- A F4 usa `docs/api/CONTRATO.md` como verdade. Mudou o contrato → a F3 avisa no PR e a F4 atualiza `test/v1/exemplos/`.
- Login pelo Supabase Auth; `Authorization: Bearer <access_token>` em toda rota menos `/vivo`; renova quando receber `login_vencido`.
- `Idempotency-Key` (novo por mensagem, o mesmo na repetição automática) no `POST /v1/mensagens`.
- App Windows busca trabalho a cada 15 s quando permitido; nunca abre porta.
- **Pedido 1 (aprovação do Maestro):** o `PedidoDetalhe` precisa trazer, quando o pedido é um plano do Maestro, `plano: {resumo, passos: [texto]}` e `cota: {custo_pct: int, cabe: bool, opcoes: [texto]}`. Sem isso, a tela de aprovação não mostra a % (Etapa 5). Quem preenche é a F6 (pelo `Gateway.estimar_maestro` da F2); quem expõe é a F3.
- **Pedido 2 (entregas do Maestro):** uma rota para baixar o arquivo entregue (link temporário do Supabase Storage), por exemplo `GET /v1/pedidos/{id}/entregas`. Vem com a F6; até lá, a tela mostra só o texto do resultado.

## Combinados com a F5, F6 e F7

- **F5:** formas de `/v1/lembretes`, `/v1/contas`, `/v1/compras`, `/v1/aniversarios`, `/v1/rotinas`, `/v1/notas` detalhadas no `CONTRATO.md` (F5, Tarefa 8). Os botões "sim / corrigir" das fotos mandam mensagem.
- **F6:** os campos `plano` e `cota` acima.
- **F7:** tela "Conexões" (Conectar abre a URL no navegador do aparelho, lista, Desconectar, aviso "reconectar"), com as rotas `/v1/integracoes/*`. Entra no casco do modo nuvem quando a F7 tiver as rotas; nesta frente, aba "Em breve".

## Pendências que esta frente não resolve

- Guardar o passe no **cofre do aparelho** (Android Keystore / Cofre do Windows) em vez de arquivo na pasta do app: precisa de dependência nova (ex.: `flutter_secure_storage`) → OK do dono.
- Rotas para kanban, humor, metas e finanças na API v1 → não estão em nenhuma frente; decidir com o dono (Etapa 2 diz "um módulo de cada vez").
- Leitura de notificações de banco no Android (`lib/celular.dart`) continua no caminho antigo → decidir com o dono se vira rota da F5.
- Quais ações locais migram de verdade (`F4_ACOES_LOCAIS.md`) → dono aprova.
- Personalização visual (temas) → etapa futura (Etapa 8).
