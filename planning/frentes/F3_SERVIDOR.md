---
titulo: Plano de implementação — F3 Servidor na nuvem e API
status: executado em 04/12/2026 (ver resumo no PR; Docker testado; pendência: railway.json descontinuado pelo Railway, conferir no painel)
data: 2026-12-04
leva: 2 (par com F4 App)
depende_de: F1 juntada ao principal
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md), [Infra](../01_INFRAESTRUTURA.md), [App](../08_APP.md), [Mãos locais](../09_MAOS_LOCAIS.md), [F1](F1_CORPO.md)
---

# F3 Servidor e API — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`).
> **Caminhos:** escritos com `SECRETARIO_ENGINE/`. Se a Leva 0 já rodou, leia `server/`.

**Objetivo:** o motor roda 24h no Railway e atende cada usuário pela sua conta, por uma API que o app (F4) usa.

**Arquitetura:** um processo só no Railway (`python main.py nuvem`). Ele sobe a API (FastAPI + uvicorn) e, numa linha (thread) separada, o laço do motor lendo a fila do Supabase (`montar_armazem` da F1 com `estado_backend="supabase"`). A API confere o login do Supabase em **toda** rota de dados e passa o `dono` adiante: ela nunca confia em `dono` vindo do corpo do pedido. A porta local atual (`app/api/porta.py`, 127.0.0.1) **não é mexida**: o PC continua igual.

**Tecnologia:** FastAPI e uvicorn (já no `requirements.txt`), Docker para o Railway, `cryptography` (já presente) para o aviso push.

**Spec:** `planning/01_INFRAESTRUTURA.md`, `08_APP.md`, `09_MAOS_LOCAIS.md`, `07_LOGS_E_ATIVIDADES.md` e as seções 6, 7 e 10 do `PLANO_MESTRE.md`.

## Restrições globais

- Ramo `frente/servidor`. Mexer em `app/api/` (arquivos **novos**), `app/nuvem/aviso_push.py` (só acrescentar), `main.py` (só o comando `nuvem`), `Dockerfile`, `railway.json`, `.dockerignore`, `docs/api/`, `nuvem/` (SQL novo) e `tests/`.
- **Contrato primeiro** (Tarefa 1). A F4 (app, do parceiro) programa em cima dele, com API simulada. Mudança no contrato depois da Tarefa 1 → avisar no resumo e no PR, **nunca** em silêncio.
- Variáveis do Railway (nenhuma no código): `SUPABASE_URL`, `SUPABASE_CHAVE_PUBLICA`, `SUPABASE_CHAVE_SERVICO`, `ORQUESTRIA_ADMIN_ID` (uuid do dono; não é segredo, mas fica fora do código), `FIREBASE_CONTA_JSON_B64` (conta de serviço do push, em base64), `ORQUESTRIA_CONFIG_NUVEM` (caminho do `config.nuvem.toml`), `PORT` (o Railway define).
- O servidor escuta em `0.0.0.0:$PORT`. O Railway entrega HTTPS.
- Na nuvem só sobem módulos que **não usam o PC nem arquivos locais**. O `config.nuvem.toml` liga `estado_backend = "supabase"` e desliga (em `modulos_desligados`) tudo que é do PC ou ainda é arquivo. A F5 religa os dela quando migrar.
- Placar de testes da base: anotar antes da Tarefa 1. No fim, só pode ter mais testes passando.
- Erro da API: JSON `{"erro": "<frase curta em português>", "codigo": "<slug>"}`, sem segredo e sem rastro de pilha.

## Pontos de atenção na revisão

1. **Usuário A pedindo `/pedidos/{id}` de B:** 404 com o mesmo texto de "não existe" (Tarefa 3, `test_pedido_de_outro_e_404`).
2. **Corpo trazendo `dono` ou `espaco`:** é ignorado, ou recusado por `extra="forbid"`. O dono vem só do login (Tarefa 3, `test_dono_no_corpo_recusado`).
3. **Login vencido no meio do uso:** 401 com `codigo="login_vencido"`, para o app saber que tem que renovar. Nunca 500 (Tarefa 2, `test_token_vencido_401`).
4. **Supabase de login fora do ar:** 503 `codigo="login_indisponivel"`. Não deixa passar sem conferir (Tarefa 2, `test_auth_fora_do_ar_nao_deixa_passar`).
5. **PC de B pedindo trabalho de A pelas mãos locais:** a fila de trabalho do PC filtra por `dono` do login **e** `pc_id` cadastrado daquele dono. Com a chave geral desligada, só o PC do `ORQUESTRIA_ADMIN_ID` recebe trabalho (Tarefa 6, `test_pc_de_outro_nao_recebe` e `test_chave_geral_desligada_so_admin`).

---

## Tarefa 1: Contrato da API (documento + modelos)

**Arquivos:**
- Criar: `docs/api/CONTRATO.md` (em português, para a F4 e para o dono)
- Criar: `app/api/modelos_nuvem.py` (modelos Pydantic de entrada e saída, todos com `extra="forbid"`)
- Teste: `tests/test_api_contrato.py`

**Interfaces (produz, as rotas; prefixo `/v1`):**

| Rota | Faz | Corpo / Resposta |
|---|---|---|
| `GET /vivo` | saúde, sem login, sem dado pessoal | `{"ok": true, "versao": str}` |
| `GET /v1/eu` | quem sou, meu espaço pessoal, sou admin? | `Eu{usuario_id, espaco_pessoal, admin: bool}` |
| `POST /v1/mensagens` | falar com o Secretário (texto) | `NovaMensagem{texto ≤ 4000}` → `PedidoCriado{request_id}` (202) |
| `GET /v1/pedidos` | meus pedidos (filtro `status`, `limite ≤ 100`) | `list[PedidoResumo]` |
| `GET /v1/pedidos/{request_id}` | um pedido meu | `PedidoDetalhe` (status, resultado em texto simples, erro, histórico) |
| `POST /v1/pedidos/{request_id}/aprovar` | dar o OK | `Decisao{}` → `PedidoResumo` |
| `POST /v1/pedidos/{request_id}/recusar` | negar | `Decisao{motivo? ≤ 300}` → `PedidoResumo` |
| `GET /v1/atividades` | Central de Atividades (`limite ≤ 100`, `antes_de_id`) | `list[Atividade{id, op_id, tipo, situacao, resumo, em}]` |
| `GET /v1/atividades/{id}/detalhes` | "ver detalhes" | `AtividadeDetalhe{..., detalhes}` |
| `PUT /v1/dispositivos` | cadastrar o endereço de push do celular | `Dispositivo{token 20..4096}` → 204 |
| `DELETE /v1/dispositivos` | descadastrar | `Dispositivo` → 204 |
| `POST /v1/pcs` | cadastrar este PC (app Windows) | `NovoPC{nome ≤ 60}` → `PC{pc_id, habilitado}` |
| `PUT /v1/pcs/{pc_id}/permissao` | botão "permitir que o OrquestrIA use este PC" | `{permitido: bool}` → `PC` |
| `GET /v1/pcs/{pc_id}/trabalho` | o PC busca trabalho (o PC sempre chama; a nuvem nunca chama o PC) | `TrabalhoPC | null` |
| `POST /v1/pcs/{pc_id}/trabalho/{id}/resultado` | o PC devolve o resultado | `ResultadoPC{ok, resumo ≤ 500, detalhes}` → 204 |
| `GET /v1/admin/config` e `PUT /v1/admin/config` | chave geral "mãos locais para todos" (só admin) | `ConfigAdmin{maos_locais_todos: bool}` |
| `GET/POST /v1/lembretes`, `/v1/contas`, `/v1/compras`, `/v1/aniversarios`, `/v1/rotinas` | **reservadas para a F5** | nesta frente: **501** `codigo="ainda_nao"` |
| `/v1/integracoes/...` | **reservadas para a F7** | nesta frente: **501** |

- Erros padronizados: 400 `entrada_invalida`, 401 `sem_login`/`login_vencido`, 403 `sem_permissao`, 404 `nao_existe`, 409 `ja_decidido`, 429 `devagar`, 501 `ainda_nao`, 503 `login_indisponivel`/`banco_indisponivel`.
- O app **nunca escolhe o tipo do pedido** (mesma regra da porta atual): `POST /v1/mensagens` cria um pedido de conversa. Quem decide o tipo é o roteador/Secretário no servidor.

- [ ] **Teste que falha:**
```python
def test_todos_os_modelos_de_entrada_recusam_campo_extra():
    for M in (NovaMensagem, Decisao, Dispositivo, NovoPC, ResultadoPC, ConfigAdmin):
        with pytest.raises(ValidationError): M.model_validate({**exemplo(M), "dono": "x"})
def test_contrato_md_cita_todas_as_rotas():
    md = Path("../docs/api/CONTRATO.md").read_text(encoding="utf-8")
    for rota in ROTAS_V1:                          # lista definida no teste, igual à tabela acima
        assert rota in md
```
- [ ] Rodar: FALHA. Escrever os modelos e o `CONTRATO.md` (com exemplo de JSON de cada rota). Rodar: PASSA.
- [ ] Commit: `F3: contrato da API v1 (documento e modelos)`. **Avisar no resumo: a F4 já pode usar.**

---

## Tarefa 2: Login (conferir o passe do Supabase)

**Arquivos:**
- Criar: `app/api/login_nuvem.py`
- Teste: `tests/test_api_login.py`

**Interfaces:**
- Produz `ConferidorLogin(url: str, chave_publica: str, transporte=None, relogio=time.monotonic, cache_s: int = 60)`.
- `usuario(token: str) -> str` devolve o uuid. Por quê assim: chama `GET {url}/auth/v1/user` com `apikey: chave_publica` e `Authorization: Bearer token`. É o jeito mais simples e certo para o nosso tamanho (não depende de saber se o projeto assina os passes com chave simétrica ou com JWKS). Guarda o resultado por `cache_s` usando o **hash** do token como chave do cache (nunca o token).
- Erros: 401 do Supabase → `LoginErro("login_vencido")`. Rede ou 5xx → `LoginErro("login_indisponivel")`.
- Produz a dependência FastAPI `dono_logado(request) -> str`: lê `Authorization: Bearer`. Sem cabeçalho → 401 `sem_login`.

- [ ] **Testes que falham:** `test_token_valido_devolve_uuid`, `test_token_vencido_401`, `test_auth_fora_do_ar_nao_deixa_passar` (503, nunca passa), `test_cache_nao_guarda_token_em_claro` (inspeciona as chaves do cache), `test_cache_expira_em_60s` (relógio falso).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F3: login da API pelo Supabase Auth`.

---

## Tarefa 3: App FastAPI da nuvem — mensagens, pedidos, aprovações, atividades

**Arquivos:**
- Criar: `app/api/nuvem.py` (`criar_app_nuvem(armazem: Armazem, login: ConferidorLogin, cfg: Config) -> FastAPI`)
- Teste: `tests/test_api_nuvem.py` (com `fastapi.testclient.TestClient`, o `PostgrestFalso` da F1 e um `ConferidorLogin` falso)

**Interfaces:**
- Consome (F1): `Armazem` (`estado`, `aprovacoes`, `registros`), `ArmazemPedidos.criar(..., dono=, espaco=)`, `carregar(rid, dono=)`, `listar`, `Registros.atividades(dono, limite, antes_de_id)`.
- `espaco` do usuário: lido de `membros` (papel `dono`, espaço `pessoal`) uma vez por login e guardado no cache do conferidor.
- `POST /v1/mensagens`: cria um pedido com origem `"app_nuvem"` e o tipo que o roteador atual dá para texto livre (a conversa). `chave_idempotencia` = cabeçalho `Idempotency-Key`, se vier (o app manda; reenviar não duplica).
- `POST .../aprovar`: usa `aprovacoes.decidir(req, aprovado=True, por=dono, agora=…)`. Pedido que não está aguardando OK → 409 `ja_decidido`.
- Limite simples: 30 pedidos por minuto por usuário (contador em memória). Passou → 429 `devagar`.
- **Origem `app_nuvem` e o freio do P2:** a origem nova **não** entra em `ORIGENS_DO_DONO` (`app/core/permissions.py`). Assim todo P2 vindo do app pede OK pela tela de aprovação. Mudar isso é decisão do dono, não desta frente.

- [ ] **Testes que falham:**
```python
def test_mensagem_cria_pedido_do_dono(cli): r = cli.post("/v1/mensagens", json={"texto": "oi"}, headers=A); assert r.status_code == 202
def test_dono_no_corpo_recusado(cli): assert cli.post("/v1/mensagens", json={"texto": "oi", "dono": B_ID}, headers=A).status_code == 400
def test_pedido_de_outro_e_404(cli): rid = criar_como(B); assert cli.get(f"/v1/pedidos/{rid}", headers=A).json()["codigo"] == "nao_existe"
def test_mesma_idempotency_key_nao_duplica(cli): ...
def test_aprovar_quem_nao_espera_ok_409(cli): ...
def test_atividades_so_minhas_e_paginadas(cli): ...
def test_rotas_reservadas_respondem_501(cli): ...
def test_31_pedidos_no_minuto_429(cli): ...
def test_banco_fora_503_sem_rastro(cli, falso): falso.fora_do_ar = True; r = cli.get("/v1/pedidos", headers=A); assert r.status_code == 503 and "Traceback" not in r.text
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F3: API da nuvem (mensagens, pedidos, aprovacoes, atividades)`.

---

## Tarefa 4: Comando `main.py nuvem` (API + motor juntos) e configuração da nuvem

**Arquivos:**
- Modificar: `main.py` (novo subcomando `nuvem`)
- Criar: `app/servidor_nuvem.py` (`rodar_nuvem(cfg, env) -> int`)
- Criar: `config.nuvem.exemplo.toml`
- Teste: `tests/test_servidor_nuvem.py`

**Interfaces:**
- `rodar_nuvem`: `montar_armazem(cfg, env)` (precisa ser `"supabase"`; `"arquivos"` → sai com código 2 e a frase "na nuvem o estado tem que ser supabase"), sobe o laço do motor numa thread `daemon` e o uvicorn na principal. Sinal de parada (SIGTERM do Railway) → para o laço com calma (o mesmo caminho do `main.py parar`) e fecha o uvicorn.
- O laço do motor na nuvem usa a mesma classe de motor de `app/motor.py`, montada com o `Armazem` da F1. **Sem Telegram, sem painel local, sem supervisor** (o Railway religa o processo se cair).
- `config.nuvem.exemplo.toml`: `estado_backend = "supabase"` e `modulos_desligados` com **todos** os módulos de PC ou de arquivo. Nesta data são: `pc`, `aplicativos`, `jogos`, `limpeza`, `playlists`, `claude_local`, `programar`, `complementos`, `anexos`, `leitor`, `vigia`, `lista`, `compras`, `metas`, `humor`, `financas`, `notas`, `memoria`, `rotinas`, `resumo`, `agenda`, `email`, `nuvem`, `receitas`, `maestro`, `pesquisa`. **Conferir a lista contra `app/modulos/__init__.py` (CATALOGO) no dia**: o teste abaixo garante.

- [ ] **Testes que falham:**
```python
def test_nuvem_recusa_estado_em_arquivos(cfg_arquivos): assert rodar_nuvem(cfg_arquivos, env={...}) == 2
def test_config_exemplo_desliga_todo_modulo_de_pc():
    cfg = carregar_config("config.nuvem.exemplo.toml")
    usa_pc = {m.nome for m in CATALOGO if m.precisa_do_pc}   # se o CATALOGO não tiver esse dado, o teste usa a lista explícita do plano
    assert usa_pc <= set(cfg.modulos_desligados)
def test_sigterm_para_o_laco(): ...   # thread do laço termina em < 5 s depois do sinal (relógio e motor falsos)
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F3: comando nuvem (API e motor no mesmo processo)`.

---

## Tarefa 5: Aviso push saindo do servidor

**Arquivos:**
- Modificar: `app/nuvem/aviso_push.py` (**só acrescentar**: o caminho do PC continua igual)
- Criar: `app/api/avisos_nuvem.py`
- Teste: `tests/test_aviso_push_nuvem.py`

**Interfaces:**
- Acrescenta `ler_conta_de_texto(json_texto: str) -> ContaServico` (a mesma validação de `ler_conta`, sem arquivo).
- Produz `AvisadorNuvem(conta: ContaServico, cliente: ClientePostgrest, transporte=None)`, com `avisar(dono: str, titulo: str, texto: str) -> int` (quantos aparelhos receberam). Lê os tokens da tabela `dispositivos` **filtrando por dono**. Token que o Firebase diz não existir mais (404/`UNREGISTERED`) é apagado da tabela.
- **Regra mantida do código atual:** o aviso **nunca** leva o conteúdo da conversa. Só textos fixos: "O Secretário respondeu", "🔐 Um pedido precisa do seu OK", e o que a F5 definir para os lembretes (título curto do próprio usuário).
- O motor da nuvem chama `avisar` quando um pedido de `dono` entra em `AWAITING_APPROVAL` ou termina (`COMPLETED`/`FAILED`) vindo do app.
- `PUT/DELETE /v1/dispositivos` gravam pela chave de serviço com `dono` do login.

- [ ] **Testes que falham:** `test_avisa_so_os_aparelhos_do_dono`, `test_token_morto_e_apagado`, `test_aviso_nao_leva_texto_da_conversa`, `test_sem_conta_firebase_desliga_sem_derrubar` (variável ausente → aviso desligado, com 1 linha no log).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F3: aviso push sai do servidor`.

---

## Tarefa 6: Mãos locais — cadastro de PC, chave geral e fila de trabalho

**Arquivos:**
- Criar: `nuvem/011_maos_locais.sql`
- Criar: `app/api/maos_nuvem.py` (rotas `/v1/pcs/...` e `/v1/admin/config`)
- Teste: `tests/test_api_maos.py`, `tests/test_sql_maos.py`

**Interfaces (banco):**
- `pcs(pc_id uuid pk, dono, espaco, nome, permitido bool default false, criado_em, visto_em)`. RLS: o dono lê os dele.
- `trabalhos_pc(id bigint identity, pc_id, dono, espaco, request_id, tipo, payload jsonb ≤ 16 KB, estado ('aguardando'|'entregue'|'feito'|'falhou'), resumo, criado_em, entregue_em, feito_em)`. Só o servidor escreve.
- `config_admin(chave text pk, valor jsonb)`, com a linha `('maos_locais_todos', 'false')`. Só o servidor escreve.

**Regras:**
- PC recebe trabalho só se: (o `dono` do login for o dono do `pc_id`) **e** `permitido = true` **e** (`dono = ORQUESTRIA_ADMIN_ID` **ou** `maos_locais_todos = true`).
- `GET .../trabalho` entrega 1 por vez (`for update skip locked` via RPC `pegar_trabalho_pc(pc_id, dono)`) e atualiza `visto_em`.
- O resultado vira `registros.operacao` + `registros.auditoria` (`acao="maos_locais"`).
- **PC desligado:** trabalho `aguardando` há mais de 10 min → aviso ao usuário: "Seu PC parece desligado; o pedido espera na fila." Uma vez por trabalho.
- Quem cria trabalho para o PC é o motor (F6 e as tarefas de PC), por `criar_trabalho_pc(dono, espaco, request_id, tipo, payload) -> int`, exposto em `app/api/maos_nuvem.py`. **Esta frente não muda os módulos de PC**: só deixa a fila pronta. Ações perigosas continuam pedindo OK no motor **antes** de virar trabalho.
- `PUT /v1/admin/config`: só se `dono == ORQUESTRIA_ADMIN_ID`. Senão, 403. Toda mudança vai para a auditoria.

- [ ] **Testes que falham:** `test_pc_de_outro_nao_recebe`, `test_chave_geral_desligada_so_admin`, `test_pc_sem_permissao_nao_recebe`, `test_entrega_um_por_vez`, `test_admin_config_so_admin_403`, `test_aviso_pc_desligado_uma_vez`, e o teste de texto do SQL (RLS ligada; `config_admin` sem política de escrita para `authenticated`).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F3: maos locais (cadastro de PC, chave geral e fila de trabalho)`.

---

## Tarefa 7: Publicação no Railway + passo a passo para leigo

**Arquivos:**
- Criar: `SECRETARIO_ENGINE/Dockerfile`, `SECRETARIO_ENGINE/.dockerignore`, `SECRETARIO_ENGINE/railway.json`
- Criar: `requirements-nuvem.txt` (sem `playwright`, `keyring`, `uiautomation`, `pytest`)
- Criar: `docs/PUBLICAR_NO_RAILWAY.md`
- Teste: `tests/test_publicacao.py`

**Decisões:**
- Imagem `python:3.12-slim` (conferir se a versão do Python bate com a do PC; se não bater, usar a do PC). Usuário sem root. `CMD ["python", "main.py", "nuvem"]`.
- `.dockerignore` exclui `.env*`, `*.toml` reais (só `config.nuvem.exemplo.toml` entra), `tests/`, `__pycache__`, `07_SISTEMA_DADOS`.
- `railway.json`: build pelo Dockerfile; `healthcheckPath: "/vivo"`; política de reinício `ON_FAILURE`.
- **Sistema de arquivos do Railway é temporário:** nada que precise durar pode ser gravado em disco. O teste abaixo confere que `config.nuvem.exemplo.toml` não liga nenhum módulo que grava arquivo.

- [ ] **Testes que falham:**
```python
def test_dockerignore_barra_segredos(): txt = Path(".dockerignore").read_text(); assert ".env" in txt and "*.toml" in txt
def test_requirements_nuvem_sem_coisas_do_windows(): assert "uiautomation" not in Path("requirements-nuvem.txt").read_text()
def test_railway_tem_healthcheck(): assert json.loads(Path("railway.json").read_text())["deploy"]["healthcheckPath"] == "/vivo"
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Se houver Docker no ambiente: `docker build -t orquestria-nuvem .` e `docker run -e ...falsas... -p 8080:8080` → `curl localhost:8080/vivo` responde `{"ok": true,...}`. Sem Docker: anotar "não testado aqui" no resumo. **Não fingir.**
- [ ] `docs/PUBLICAR_NO_RAILWAY.md` para leigo, com cada clique: criar conta, plano Hobby (**conferir o preço na página no dia**), "Deploy from GitHub repo", pasta raiz `SECRETARIO_ENGINE` (ou `server`), colar as variáveis (com onde achar cada uma no Supabase e no Firebase), **ligar o limite de gasto** (Usage → limite), gerar o domínio, testar `https://<domínio>/vivo`, rodar `010_corpo.sql` e `011_maos_locais.sql` no Supabase **antes**.
- [ ] Commit: `F3: publicacao no Railway (Dockerfile, config e passo a passo)`.

---

## Tarefa 8: Prova ponta a ponta + resumo ao dono

- [ ] `tests/test_prova_f3.py`, com Supabase falso, login falso e motor de verdade (módulo de teste `test_echo` ligado): login A → `POST /v1/mensagens` → o motor processa → `GET /v1/pedidos/{rid}` concluído → `GET /v1/atividades` mostra para A e não para B → push falso recebeu "O Secretário respondeu" só no aparelho de A.
- [ ] Suíte inteira; placar no resumo.
- [ ] Commit: `F3: prova ponta a ponta`.
- [ ] Resumo ao dono, em português simples: o que já funciona na nuvem (conversa, aprovação, Central de Atividades, push, fila do PC) e o que **ainda não** (lembretes, contas, compras → F5; Maestro → F6; integrações → F7). Link do `PUBLICAR_NO_RAILWAY.md`.

## Combinados com a F4 (App, frente do parceiro)
- A F4 usa `docs/api/CONTRATO.md`. Até o servidor existir, usa uma API simulada que responde exatamente os JSON de exemplo do contrato.
- O login no app é pelo Supabase Auth (SDK do Flutter). O app manda `Authorization: Bearer <access_token>` em toda chamada e renova o passe quando receber `login_vencido`.
- O app manda `Idempotency-Key` (uuid novo por mensagem) no `POST /v1/mensagens`.
- O app Windows busca trabalho em `GET /v1/pcs/{pc_id}/trabalho` a cada 15 s quando permitido. Nunca abre porta para fora.

## Pendências que esta frente não resolve
- Retenção dos registros → dono.
- Atualização automática do `.apk`/`.exe` → F4.
- Quais ações locais atuais migram para o app Windows → F4/F6 (pendência 9 do Plano Mestre).
