---
titulo: Contrato da API v1 do OrquestrIA na nuvem
status: v1 (F3, 04/12/2026). Mudança depois disto só com aviso no PR.
relacionados: [Plano F3](../../planning/frentes/F3_SERVIDOR.md), [App](../../planning/08_APP.md)
---

# Contrato da API v1 (servidor na nuvem)

Para quem faz o app (F4) e para o dono. Os modelos estão em `SECRETARIO_ENGINE/app/api/modelos_nuvem.py`; os
exemplos abaixo são os mesmos do código (`exemplo(...)`), então a API simulada da F4 pode responder exatamente isto.

## Regras gerais
- Endereço: `https://<domínio do Railway>`. Tudo é HTTPS. Corpo e resposta em JSON (UTF-8).
- **Login:** o app entra pelo Supabase Auth (SDK do Flutter) e manda `Authorization: Bearer <access_token>` em
  **toda** rota com `/v1/`. O servidor confere o passe no Supabase. O **dono vem só do login**: campo `dono` ou
  `espaco` no corpo é recusado (400 `entrada_invalida`).
- Recebeu `401` com `codigo = "login_vencido"`? Renove o passe no SDK e repita a chamada.
- `POST /v1/mensagens` aceita o cabeçalho `Idempotency-Key` (um uuid novo por mensagem). Reenviar com a mesma chave
  **não** cria outro pedido: devolve o mesmo `request_id`.
- O app **nunca escolhe o tipo do pedido**. Quem decide é o servidor.
- Limite: 30 mensagens por minuto por usuário (passou: `429 devagar`).

## Erros (sempre neste formato, sem rastro técnico)
```json
{"erro": "Esse pedido não existe.", "codigo": "nao_existe"}
```

| HTTP | codigo | Quando |
|---|---|---|
| 400 | `entrada_invalida` | corpo com campo a mais, texto vazio ou grande demais |
| 401 | `sem_login` | faltou o `Authorization: Bearer` |
| 401 | `login_vencido` | o passe venceu ou é inválido: renovar e repetir |
| 403 | `sem_permissao` | rota de admin chamada por quem não é admin; PC de outra pessoa |
| 404 | `nao_existe` | não existe **ou é de outra pessoa** (a resposta é a mesma, de propósito) |
| 409 | `ja_decidido` | aprovar/recusar um pedido que não está esperando OK |
| 429 | `devagar` | passou do limite por minuto |
| 501 | `ainda_nao` | rota reservada para uma frente que ainda não chegou |
| 503 | `login_indisponivel` | o Supabase Auth não respondeu (nunca deixa passar sem conferir) |
| 503 | `banco_indisponivel` | o banco não respondeu; tente de novo em instantes |

## Rotas

### `GET /vivo`
Sem login, sem dado pessoal. Resposta: `{"ok": true, "versao": "3.x"}`.

### `GET /v1/eu`
Quem sou eu. Resposta:
```json
{"usuario_id": "0b6f3c1e-1111-4a2b-9c3d-00000000000a", "espaco_pessoal": "7c1e9a2b-2222-4a2b-9c3d-0000000000e1", "admin": false}
```

### `POST /v1/mensagens`
Falar com o Secretário. Corpo: `{"texto": "me lembra de pagar a luz amanhã às 9h"}` (1 a 4000 caracteres).
Resposta **202**: `{"request_id": "REQ-20261204-0001"}`. Acompanhe por `GET /v1/pedidos/{request_id}` (e pelo push).

### `GET /v1/pedidos`
Meus pedidos, do mais novo para o mais velho. Parâmetros: `status` (opcional, ex.: `awaiting_approval`) e
`limite` (1 a 100, padrão 50). Resposta: lista de
```json
{"request_id": "REQ-20261204-0001", "tipo": "conversa", "status": "completed", "criado_em": "2026-12-04T10:00:00-03:00",
 "atualizado_em": "2026-12-04T10:00:05-03:00", "precisa_ok": false, "motivo_ok": null}
```
`status` pode ser: `received`, `classified`, `planned`, `awaiting_approval`, `queued`, `running`, `verifying`,
`completed`, `failed`, `interrupted`. `precisa_ok = true` quando o pedido espera o seu OK (mostrar os botões).

### `GET /v1/pedidos/{request_id}`
Um pedido meu, com `resultado` (texto simples), `erro` (texto) e `historico` (lista de `{em, de, para, motivo}`).
De outra pessoa ou inexistente: 404 `nao_existe`.
Nos pedidos do Maestro (`maestro_planejar` pronto e `maestro_executar` esperando o OK) vêm também:
`plano: {"resumo": "...", "passos": ["..."]}` e `cota: {"custo_pct": 12, "cabe": true, "opcoes": []}`.
Nos outros pedidos, os dois vêm `null`. A cota é sempre em porcentagem (nunca dinheiro).

### `GET /v1/pedidos/{request_id}/entregas`
Os arquivos que o Maestro entregou num `maestro_executar` concluído: `[{"nome": "relatorio.md", "link": "https://..."}]`.
O link é temporário (10 minutos). Pedido de outro tipo ou ainda sem entrega: `[]`. De outra pessoa: 404 `nao_existe`.

### `POST /v1/pedidos/{request_id}/aprovar`
Dar o OK. Corpo: `{}`. Resposta: o `PedidoResumo` atualizado. Se não está esperando OK: 409 `ja_decidido`.
Clicar duas vezes não decide duas vezes.

### `POST /v1/pedidos/{request_id}/recusar`
Negar. Corpo: `{"motivo": "agora não"}` (opcional, até 300). Resposta: o `PedidoResumo`.

### `GET /v1/atividades`
A Central de Atividades: o que o sistema fez por você, em linguagem simples, do mais novo para o mais velho.
Parâmetros: `limite` (1 a 100, padrão 50) e `antes_de_id` (para a próxima página: o menor `id` que você já tem).
```json
[{"id": 42, "op_id": "REQ-20261204-0001", "tipo": "conversa", "situacao": "ok", "resumo": "Concluído: conversa", "em": "2026-12-04T13:00:05+00:00"}]
```
`situacao`: `ok`, `falhou` ou `andamento`.

### `GET /v1/atividades/{id}/detalhes`
O "ver detalhes": a mesma atividade com o campo `detalhes` (sem segredos). De outra pessoa: 404.

### `PUT /v1/dispositivos`
Cadastrar o endereço de push (FCM) deste celular. Corpo: `{"token": "fcm-token-de-exemplo-0123456789"}`
(20 a 4096). Resposta 204. Repetir não duplica.

### `DELETE /v1/dispositivos`
Descadastrar (ao sair da conta). Mesmo corpo. Resposta 204.

O push **nunca** leva o texto da conversa: só "O Secretário respondeu" ou "🔐 Um pedido precisa do seu OK"
(e, para lembretes, o título curto que você mesmo escreveu).

Quando o servidor avisa: um pedido que **veio do app** passou a esperar o seu OK, ou terminou (deu certo ou não).
O aviso traz em `data`: `{"abrir": "conversa", "request_id": "REQ-…"}`, para o app abrir direto o pedido.
Endereço que o Firebase diz não existir mais (app desinstalado) é apagado sozinho.

### `POST /v1/pcs`
Cadastrar este PC (app Windows). Corpo: `{"nome": "PC da sala"}`. Resposta:
```json
{"pc_id": "3f1e9a2b-3333-4a2b-9c3d-0000000000c1", "nome": "PC da sala", "permitido": false, "habilitado": false}
```

### `PUT /v1/pcs/{pc_id}/permissao`
O botão "permitir que o OrquestrIA use este PC". Corpo: `{"permitido": true}`. Resposta: o `PC`.
`habilitado` só fica `true` quando `permitido` **e** (você é o admin **ou** o admin ligou "mãos locais para todos").

### `GET /v1/pcs/{pc_id}/trabalho`
O PC pergunta se tem trabalho (a cada 15 s, quando permitido). **A nuvem nunca chama o PC.** Resposta: um
trabalho por vez, ou `null` (também `null` se o PC não está `habilitado`). PC de outra pessoa: 404 `nao_existe`.
Trabalho esperando há mais de 10 min: o usuário recebe "Seu PC parece desligado" (uma vez por trabalho).
```json
{"id": 7, "request_id": "REQ-20261204-0003", "tipo": "abrir_app", "payload": {"app": "planilha"}}
```

### `POST /v1/pcs/{pc_id}/trabalho/{id}/resultado`
O PC devolve o resultado. Corpo: `{"ok": true, "resumo": "Abri o programa.", "detalhes": {"programa": "planilha"}}`.
Resposta 204. Vai para a Central de Atividades e para a auditoria.

### `GET /v1/admin/config`
Só o admin. Resposta: `{"maos_locais_todos": false}`. Outros: 403 `sem_permissao`.

### `PUT /v1/admin/config`
Só o admin liga ou desliga a chave geral. Corpo: `{"maos_locais_todos": true}`. Toda mudança vai para a auditoria.

## Rotas de outras frentes
- **Secretário (F5):** chegou; ver a seção "Secretário (F5)" abaixo. Só `/v1/rotinas` continua 501 `ainda_nao`.
- **Integrações (F7):** chegou; ver a seção "Integrações (F7)" abaixo.

## Secretário (F5)
Tudo exige login. O dono vem só do login (nunca do corpo; campo a mais = 400 `entrada_invalida`).
**Todo POST que muda alguma coisa vira pedido** e responde `202 {"request_id": "REQ-..."}`: o app acompanha por
`GET /v1/pedidos/{request_id}` (o `resultado.resposta` tem a frase pronta) e recebe o push "O Secretário respondeu".
Aceitam o cabeçalho `Idempotency-Key` (o mesmo valor não cria pedido repetido). Item de outra pessoa = 404 `nao_existe`.

### Listas (`GET`)
| Rota | Devolve (lista) |
|---|---|
| `GET /v1/lembretes` | ativos: `{id, texto, tipo ("lembrete"/"remedio"), quando (ISO com fuso), repeticao ({hora:"HH:MM", dias:[0=seg..6=dom]} ou null), ativo, request_id}` |
| `GET /v1/contas` (`?pagas=true` inclui as pagas) | `{id, descricao, centavos, vencimento ("AAAA-MM-DD"), linha_digitavel, paga, request_id}` |
| `GET /v1/compras` | itens na lista: `{id, texto, secao, situacao, request_id}` |
| `GET /v1/aniversarios` | `{id, nome, dia, mes, ano (ou null), request_id}` |
| `GET /v1/notas` | mais novas primeiro: `{id, assunto, texto, criado_em, request_id}` |

### Criar (`POST`, vira pedido)
| Rota | Corpo |
|---|---|
| `POST /v1/lembretes` | `{texto, quando (ISO COM fuso), tipo?: "lembrete"/"remedio", repeticao?: {hora, dias}}` |
| `POST /v1/contas` | `{descricao, centavos (>0), vencimento, linha_digitavel?: 47 ou 48 dígitos}` |
| `POST /v1/compras` | `{itens: ["leite", "pão"]}` (até 30) |
| `POST /v1/aniversarios` | `{nome, dia, mes, ano?}` |
| `POST /v1/notas` | `{assunto, texto}` |

### Ações num item (`POST`, sem corpo, vira pedido)
`POST /v1/lembretes/{id}/parar`, `POST /v1/contas/{id}/paga`, `POST /v1/compras/{id}/comprei`.

### `POST /v1/contas/linha` (só prévia, NÃO grava)
Corpo `{"linha": "<linha digitável, com ou sem pontos>"}`. Resposta 200:
`{"linha_digitavel", "centavos" (null em conta de consumo sem valor), "vencimento" (ou null), "tipo": "bancario"/"arrecadacao"}`.
Dígito errado: 400 `linha_invalida` com a frase "Os números não conferem. Confira a linha digitável."
Depois o app manda `POST /v1/contas` com os dados conferidos pelo usuário.

### `GET` e `PUT /v1/preferencias/avisos`
`{"fuso": "America/Sao_Paulo", "silencio_inicio": "22:00", "silencio_fim": "06:00", "desligados": []}` (sem nada
gravado, volta o padrão). `desligados` aceita `lembrete`, `remedio`, `conta`, `aniversario`. O `PUT` grava direto
(é ajuste do próprio usuário) e fica na auditoria; fuso ou hora inválida = 400.

### `POST /v1/fotos?finalidade=receita|boleto`
O **corpo é a própria imagem** (sem multipart), com `Content-Type` `image/jpeg`, `image/png`, `image/webp` ou
`application/pdf`; até 5 MB (mais = 413 `foto_grande`). A foto é lida na hora e NÃO é guardada. Resposta 202:
`{"request_id", "mensagem"}`, onde `mensagem` é a transcrição terminando em "Está certo? (sim / corrigir)".
Nada é gravado antes do "sim". Erros: 400 `foto_invalida` (tipo, finalidade, leitura ruim), 503 `ia_indisponivel`
(leitura de fotos ainda não ligada no servidor).

### `POST /v1/fotos/confirmar` (o "sim", vira pedido)
`{"leitura": "<request_id da foto>", "horarios_extras"?: {"<nº do remédio, de 0>": ["HH:MM"]}, "descricao"?: "luz",
"vencimento"?: "AAAA-MM-DD"}`. Receita: cria só os horários escritos na receita mais os que o usuário informou
(remédio sem horário escrito volta como pergunta). Boleto: cria a conta.

### Avisos no celular (sem rota: o servidor manda sozinho)
Push com título curto: "⏰ {texto}", "💊 Em 15 min: {texto}", "💊 Agora: {texto}", "💡 Conta {descrição} vence
esta semana/amanhã/hoje (dd/mm)", "🎂 Aniversário de {nome} este mês/esta semana (dd/mm)", "🎂 Hoje é aniversário de
{nome}". `data`: `{"item_tipo", "item_id"}`. Cada aviso aparece na Central (`op_id` "AVISO-...").
Lembrete e remédio furam o silêncio; conta e aniversário esperam o fim dele.

## Integrações (F7)
Cada pessoa conecta a **própria** conta. `{provedor}` = `google` ou `spotify` (outro = 404 `nao_existe`).
Token nunca aparece em resposta nenhuma.

### `POST /v1/integracoes/{provedor}/conectar` (login)
Resposta 200 `{"url": "<endereço do Google/Spotify>"}`: o app abre no **navegador** do aparelho. O link vale 10 min
e serve uma vez só. Servidor sem as variáveis do provedor: 503 `integracao_desligada`.

### `GET /v1/integracoes/{provedor}/retorno` (sem login: quem chega é o navegador)
O Google/Spotify devolve o navegador para cá. Responde uma página simples: "Pronto! Sua conta … está conectada. Pode
voltar ao app." ou "Não deu certo: <frase>". Depois, o app atualiza a lista.

### `GET /v1/integracoes` (login)
`[{"provedor", "conta_exibicao" (e-mail ou nome; pode ser null), "escopos": [...], "conectado_em", "situacao"}]`.
`situacao = "reconectar"`: a conexão venceu ou foi revogada; o app mostra "toque para conectar de novo".

### `DELETE /v1/integracoes/{provedor}` (login)
204. Revoga no Google, apaga a conexão e registra na auditoria. (Spotify não tem revogação: a pessoa remove o app em
spotify.com > Conta > Apps.)

### Pela conversa (`POST /v1/mensagens`)
"o que tenho amanhã?", "compromissos de hoje", "ler meus e-mails", "minhas playlists" → resposta na hora.
"toca <playlist>", "pausa a música" → pedido (P1). E-mail é só lido: nunca vira pedido.

## Aprendizado da noite (05/12/2026)
Uma vez por noite (padrão 23:30, Brasília) o servidor lê as conversas do dia de cada pessoa e aprende: o jeito de
falar (perfil), fatos para a memória e sugestões. Tudo é da própria pessoa (login); nunca vem dono nem espaço.
Sem o `018_aprendizado.sql` rodado no Supabase, todas estas rotas respondem 503 `aprendizado_indisponivel`.

### `GET /v1/aprendizado?situacao=pendente|aprovada|recusada` (login)
`{"propostas": [{"id", "tipo": "preset"|"iniciativa", "resumo", "situacao", "criado_em"}]}`. O app mostra o
`resumo` com dois botões (Aprovar / Agora não). Padrão: `pendente`.

### `POST /v1/aprendizado/{id}` `{"aprovar": true|false}` (login)
200 `{"id", "tipo", "situacao": "aprovada"|"recusada"}`. Preset aprovado vale na hora: a mesma frase passa a ser
resolvida sem IA. Recusada nunca volta. Proposta de outra pessoa = 404 `nao_encontrada`; já decidida = 409
`ja_decidida`. Fica na auditoria.

### `GET` e `DELETE /v1/aprendizado/perfil` (login)
`GET` → `{"perfil": "<texto>"|null}` (o que o sistema entendeu do jeito da pessoa). `DELETE` → `{"apagado": bool}`:
some do contexto na hora; a próxima noite recomeça do zero.

### `GET /v1/aprendizado/presets` e `DELETE /v1/aprendizado/presets/{id}` (login)
`{"presets": [{"id", "frase", "acao", "criado_em"}]}`: os atalhos que valem. `DELETE` desfaz um (404 se não for da
pessoa).

### Iniciativa com horário
Quando a sugestão tem horário, o `resumo` já diz quando: "Mostrar a lista de compras (seg, 08:00)". Depois de
aprovada, o servidor manda o aviso no celular sozinho, no horário (fuso e silêncio de `/v1/preferencias/avisos`),
uma vez por dia. O push chega com `dados = {"item_tipo": "iniciativa", "item_id": "<id da proposta>"}`.

### `POST /v1/aprendizado/{id}/parar` (login)
Desliga uma iniciativa que a pessoa tinha aprovado: para de rodar e sai do contexto (vira `recusada` e não volta).
200 `{"id", "tipo": "iniciativa", "situacao": "recusada"}`; de outra pessoa, não aprovada ou que não é iniciativa:
404 `nao_encontrada`. Fica na auditoria. A lista das ligadas é `GET /v1/aprendizado?situacao=aprovada`.

### `GET /v1/aprendizado/licoes` e `POST /v1/aprendizado/licoes/{id}` `{"aprovar": bool}` (só administrador)
Lições genéricas que o aprendizado tira dos trabalhos do Maestro, compartilhadas entre TODAS as pessoas (sem dado
pessoal: o Python barra e-mail, link, telefone, documento, valor e número comprido). Ficam `pendente` até o
administrador aprovar; só as aprovadas entram no planejamento do Maestro. `GET` (`?situacao=`) →
`{"licoes": [{"id", "titulo", "texto", "situacao", "origem_pedido", "criado_em"}]}`. Quem não é administrador: 403.
Precisa do `019_licoes_maestro.sql` e da memória ligada (`ORQUESTRIA_MEMORIA=ligada`).

### Na resposta de `POST /v1/mensagens`
Nada muda para o app. Por dentro, o resultado guarda `nivel` (`regras`, `preset`, `haiku` ou `maestro`) e `acao`:
é o que o aprendizado lê.

