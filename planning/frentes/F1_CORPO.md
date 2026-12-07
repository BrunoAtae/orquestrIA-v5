---
titulo: Plano de implementação — F1 Corpo (banco, fila, logs, login)
status: executado em 04/12/2026 (ver resumo no PR)
data: 2026-12-04
leva: 1 (par com F2 Gateway)
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md), [Banco](../02_BANCO_E_MEMORIA.md), [Login](../03_LOGIN_E_ESPACOS.md), [Logs](../07_LOGS_E_ATIVIDADES.md)
---

# F1 Corpo — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`) para acompanhar.
> **Caminhos:** escritos com `SECRETARIO_ENGINE/`. Se a Leva 0 já rodou, leia `server/` no lugar. Comandos rodam de dentro dessa pasta.

**Objetivo:** tirar o estado dos pedidos dos arquivos JSON e pôr no Supabase, com dono e espaço em tudo, sem quebrar o motor que a família já usa.

**Arquitetura:** o `Estado` de arquivos continua existindo. Ao lado dele nasce o `EstadoSupabase`, com a **mesma interface**. Um protocolo (`ArmazemPedidos`) e uma fábrica (`montar_armazem`) escolhem o armazém pela configuração `estado_backend`. O padrão é `"arquivos"`: nada muda para quem usa hoje. O servidor fala com o Supabase pela API REST (PostgREST), só com a biblioteca padrão (mesmo estilo de `app/nuvem/supabase.py`) e um transporte que os testes trocam por um falso.

**Tecnologia:** Python 3 + Pydantic 2 (já usados), PostgreSQL do Supabase (RLS, funções `security definer`), pytest.

**Spec:** `planning/02_BANCO_E_MEMORIA.md`, `03_LOGIN_E_ESPACOS.md`, `07_LOGS_E_ATIVIDADES.md` e as seções 8 e 10 do `PLANO_MESTRE.md`.

## Restrições globais

- Ramo `frente/corpo`. Mexer só em `app/core/`, `app/nuvem/`, `nuvem/` (SQL) e `tests/`. **Exceções autorizadas neste plano** (troca de 1–3 linhas, para usar a fábrica): `app/motor.py`, `app/workers/queue.py`, `app/workers/executor.py`, `app/core/orchestrator.py`. Mais que isso fora da pasta: **não muda**; anota no resumo final.
- Padrão `estado_backend = "arquivos"`. O sistema atual **não pode mudar de comportamento**.
- Base de testes (03/12/2026): 1.338 passando, 3 falhas de ambiente Linux, 31 pulados. Rodar `python -m pytest` antes da Tarefa 1 e anotar o placar real. No fim, o placar só pode ter **mais** testes passando.
- Nenhuma chave no código. O servidor lê `SUPABASE_URL` e `SUPABASE_CHAVE_SERVICO` do ambiente. A chave de serviço **ignora o RLS**: por isso o código **sempre** filtra por `dono` explicitamente, e o RLS é a segunda tranca.
- Todo registro nasce com `dono` (uuid do `auth.users`) e `espaco` (uuid). Pedido sem os dois é recusado no `EstadoSupabase`.
- Nunca gravar senha, token ou conteúdo inteiro de conversa/documento nos registros.
- Mensagens de erro em português, sem segredo (reusar `NuvemErro` e `EstadoErro`).

## Pontos de atenção na revisão

1. **Dois trabalhadores salvando o mesmo pedido ao mesmo tempo:** o segundo tem que receber `EstadoErro("Gravação desatualizada…")`, nunca sobrescrever (Tarefa 4, `test_salvar_concorrente_recusa`).
2. **Dois pedidos criados no mesmo segundo:** nunca o mesmo `request_id` (Tarefa 2, função SQL atômica; Tarefa 4, `test_criar_dois_no_mesmo_instante`).
3. **Supabase fora do ar:** o motor não cai. Vira `EstadoErro` com frase curta, e o laço tenta de novo na próxima volta (Tarefa 4, `test_supabase_fora_vira_estado_erro`).
4. **Usuário A pedindo o pedido do usuário B pelo número:** `carregar(rid, dono=A)` tem que dizer "não existe", igual a um número inexistente. Não pode dizer "é de outro" (Tarefa 4, `test_carregar_de_outro_dono_parece_inexistente`).
5. **Registro com segredo no detalhe:** chave com nome `token`, `senha`, `secret`, `authorization` ou `api_key` (em qualquer nível) é trocada por `"***"` antes de gravar (Tarefa 6, `test_detalhe_com_segredo_mascarado`).

---

## Tarefa 0: Auditoria (só leitura) — PARA e espera o OK do dono

**Arquivos:** nenhum alterado. Entrega: `planning/frentes/F1_AUDITORIA.md`.

- [ ] Ler `app/core/state_manager.py`, `contracts.py`, `permissions.py` (classe `Aprovacoes`), `idempotency.py`, `app/workers/queue.py`, `recovery.py`, `executor.py`, `app/core/orchestrator.py`, `app/motor.py`.
- [ ] Listar todo lugar que usa `estado.raiz`, `estado.pasta_*` ou `estado.idempotencia` (`grep -rn "estado\.\(raiz\|pasta_\|idempotencia\)" app`). Hoje: `motor.py` (Aprovacoes), `orchestrator.py` e `executor.py` (DiarioDeEfeitos), `agendador.py` e `telegram/bot.py` (arquivos próprios na raiz).
- [ ] Escrever a tabela **preservar / adaptar / substituir** para cada peça, e a lista do que continua em arquivo nesta frente (agendador, vínculos do Telegram e módulos: ficam para a F5).
- [ ] Commit do arquivo de auditoria e **parar**. Mensagem ao dono: resumo em 5 linhas + "posso seguir?".

---

## Tarefa 1: Dono e espaço no contrato + protocolo do armazém

**Arquivos:**
- Modificar: `app/core/contracts.py` (classe `Context`)
- Criar: `app/core/armazem.py`
- Modificar: `app/core/state_manager.py` (só acrescentar `proximo_da_fila` e `diario`)
- Teste: `tests/test_armazem_protocolo.py`

**Interfaces:**
- Produz:
  - `Context.dono: Optional[str]` (uuid em texto, validado com regex de uuid) e `Context.espaco: Optional[str]` (idem). Opcionais: os JSON antigos continuam válidos.
  - `class ArmazemPedidos(Protocol)`: `criar(...)`, `carregar(request_id) -> TaskRequest`, `salvar(novo) -> TaskRequest`, `listar(status=None) -> list[TaskRequest]`, `contagem() -> dict[str,int]`, `arquivar(antes_de) -> list[str]`, `anomalias() -> list[str]`, `proximo_da_fila() -> Optional[TaskRequest]`, `diario(request_id, relogio) -> DiarioDeEfeitos-like`. As assinaturas de `criar`…`anomalias` são **as atuais** de `Estado`. `criar` ganha só `dono: Optional[str] = None, espaco: Optional[str] = None` (keyword), gravados em `context`.
  - `Estado.proximo_da_fila()`: o que `queue.proximo(estado)` faz hoje. `Estado.diario(rid, relogio)`: `DiarioDeEfeitos(self.pasta_efeitos, rid, relogio)`.

- [ ] **Teste que falha:**
```python
def test_context_aceita_dono_e_espaco_opcionais():
    c = Context(dono="0b6f...uuid", espaco="7c1e...uuid")   # usar uuids válidos
    assert c.dono and c.espaco
    assert Context().dono is None                          # JSON antigo continua válido

def test_context_recusa_dono_que_nao_e_uuid():
    with pytest.raises(ValidationError):
        Context(dono="fulano")

def test_estado_de_arquivos_cumpre_o_protocolo(tmp_path):
    assert isinstance(Estado(tmp_path), ArmazemPedidos)    # Protocol com @runtime_checkable

def test_criar_grava_dono_e_espaco_no_contexto(tmp_path):
    req = Estado(tmp_path).criar("test_echo", {}, "cli", AGORA, dono=UUID_A, espaco=UUID_E)
    assert (req.context.dono, req.context.espaco) == (UUID_A, UUID_E)
```
- [ ] Rodar `python -m pytest tests/test_armazem_protocolo.py -v`: FALHA (import).
- [ ] Implementar. `queue.proximo(estado)` passa a chamar `estado.proximo_da_fila()`. `orchestrator.py` e `executor.py` trocam `DiarioDeEfeitos(self.estado.pasta_efeitos, rid, relogio)` por `self.estado.diario(rid, relogio)`.
- [ ] Rodar a suíte inteira: o placar igual ao da base + os novos.
- [ ] Commit: `F1: dono e espaco no contrato; protocolo ArmazemPedidos`.

---

## Tarefa 2: Migração SQL do corpo

**Arquivos:**
- Criar: `nuvem/010_corpo.sql` (o número 010 deixa espaço depois dos 001–005 atuais)
- Teste: `tests/test_sql_corpo.py`

**Interfaces (produz, no banco):**

| Tabela | Colunas essenciais | Quem escreve | Quem lê (RLS) |
|---|---|---|---|
| `espacos` | `id uuid pk`, `tipo` (`'pessoal'`/`'familia'`), `nome`, `criado_por uuid`, `criado_em` | gatilho / servidor | membros |
| `membros` | `espaco uuid`, `usuario uuid`, `papel` (`'dono'`/`'membro'`/`'leitor'`), pk `(espaco, usuario)` | gatilho / servidor | o próprio usuário |
| `pedidos` | `request_id text pk`, `dono`, `espaco`, `status`, `priority`, `task_type`, `created_at`, `updated_at`, `versao int` (= tamanho do histórico), `arquivado bool default false`, `dados jsonb` (o `TaskRequest` inteiro) | só servidor | `dono = auth.uid()` |
| `contador_pedidos` | `dia date pk`, `ultimo int` | só a função | ninguém |
| `idempotencia` | `dono`, `chave_hash text`, `request_id text` (vazio = reservado), `reservado_em`; pk `(dono, chave_hash)` | só servidor | ninguém |
| `efeitos` | `request_id`, `passo`, `estado`, `tentativas`, `resultado jsonb`, `em`; pk `(request_id, passo)` | só servidor | ninguém |
| `aprovacoes` | `request_id`, `rodada int`, `tipo`, `dados jsonb`, `dono`, `espaco`; pk `(request_id, rodada, tipo)` | só servidor | `dono = auth.uid()` |
| `registro_operacao` | `id bigint identity`, `op_id` (= request_id ou id próprio), `dono`, `espaco`, `tipo`, `situacao` (`'ok'`/`'falhou'`/`'andamento'`), `resumo text ≤ 300`, `detalhes jsonb ≤ 8 KB`, `em` | só servidor | `dono = auth.uid()` |
| `registro_auditoria` | igual, com `ator`, `acao`, `alvo`. **Só inserção** | só servidor | `dono = auth.uid()` |
| `registro_custo` | `op_id`, `dono`, `espaco`, `provedor`, `modelo`, `tokens_entrada`, `tokens_saida`, `custo_micro_usd bigint`, `em` | só servidor (a F2 usa) | `dono = auth.uid()` |

Funções:
- `novo_request_id(dia date) returns text`: `insert … on conflict (dia) do update set ultimo = contador_pedidos.ultimo + 1 returning ultimo`, depois formata `REQ-AAAAMMDD-NNNN`. Atômica: resolve o ponto de atenção 2.
- `pegar_proximo_pedido() returns jsonb`: `select … where status = 'queued' and not arquivado order by (priority: high=0, normal=1, low=2), created_at, request_id limit 1 for update skip locked`. Só **devolve** o pedido: quem muda o status é o `salvar` com a `versao`.
- `criar_espaco_pessoal()`: gatilho `after insert on auth.users` que cria o espaço `pessoal` e a linha em `membros` com papel `dono`.
- Bloqueio da auditoria: `revoke update, delete` de todos os papéis + gatilho `before update or delete` que levanta exceção.
- `grant execute` das funções só para `service_role`.

- [ ] **Teste que falha** (leitura do texto do SQL; não precisa de banco):
```python
SQL = Path("nuvem/010_corpo.sql").read_text(encoding="utf-8").lower()
TABELAS_DE_USUARIO = ["pedidos", "aprovacoes", "registro_operacao", "registro_auditoria", "registro_custo"]

@pytest.mark.parametrize("t", TABELAS_DE_USUARIO)
def test_tabela_tem_dono_espaco_e_rls(t):
    bloco = trecho_create_table(SQL, t)          # helper do teste: do "create table ... t" até ");"
    assert "dono" in bloco and "espaco" in bloco
    assert f"alter table public.{t} enable row level security" in SQL

def test_auditoria_so_insercao():
    assert "revoke update, delete on public.registro_auditoria" in SQL
    assert "before update or delete on public.registro_auditoria" in SQL

def test_funcoes_so_para_o_servidor():
    for f in ("novo_request_id", "pegar_proximo_pedido"):
        assert f"grant execute on function public.{f}" in SQL and "to service_role" in SQL
        assert f"revoke execute on function public.{f}" in SQL   # de public/anon/authenticated

def test_pode_rodar_de_novo():
    assert "create table if not exists" in SQL and "drop policy if exists" in SQL
```
- [ ] Rodar: FALHA (arquivo não existe).
- [ ] Escrever o SQL. Cabeçalho no mesmo estilo dos 001–005: "Colar inteiro no Supabase > SQL Editor > Run. Pode rodar de novo sem estragar nada."
- [ ] Rodar: PASSA. (Opcional: se `ORQUESTRIA_PG_TESTE` apontar para um Postgres local, um teste extra aplica o SQL de verdade; sem a variável, é pulado.)
- [ ] Commit: `F1: SQL do corpo (espacos, pedidos, fila, idempotencia, registros)`.

---

## Tarefa 3: Cliente PostgREST genérico + Supabase falso para testes

**Arquivos:**
- Criar: `app/nuvem/postgrest.py`
- Criar: `tests/fakes/postgrest_falso.py`
- Teste: `tests/test_postgrest.py`

**Interfaces:**
- Produz `ClientePostgrest(url: str, chave_servico: str, transporte: Optional[Transporte] = None)`, com o mesmo tipo `Transporte` de `app/nuvem/supabase.py`:
  - `selecionar(tabela: str, filtros: dict[str, Any], ordem: str = "", limite: Optional[int] = None) -> list[dict]`. Filtro `{"dono": x}` vira `dono=eq.x`; valor `("in", [...])` vira `in.(...)`.
  - `inserir(tabela: str, linhas: dict | list[dict], conflito_ignorar: bool = False) -> list[dict]` (`Prefer: return=representation`; com `conflito_ignorar`, `resolution=ignore-duplicates`).
  - `atualizar(tabela: str, filtros: dict, campos: dict) -> list[dict]` (devolve as linhas mudadas; lista vazia = nada casou).
  - `apagar(tabela: str, filtros: dict) -> int`
  - `rpc(funcao: str, args: dict) -> Any`
  - Erros: `NuvemErro` com frase curta. Status 0/5xx = "Supabase fora do ar". 409 = `NuvemErro("conflito")`. A chave nunca aparece na mensagem.
- Produz `PostgrestFalso()`: um transporte em memória que entende `eq`, `in`, `order`, `limit`, `return=representation`, conflito de chave primária (409) e as 2 RPCs da Tarefa 2 (`novo_request_id`, `pegar_proximo_pedido`). Tem `.fora_do_ar = True` para simular queda.

- [ ] **Teste que falha:**
```python
def test_selecionar_monta_filtro_e_ordem():
    t = Gravador()                                     # transporte que só anota a URL
    ClientePostgrest(URL, "x", t).selecionar("pedidos", {"dono": "u1"}, ordem="created_at.asc", limite=5)
    assert t.urls[-1].endswith("/rest/v1/pedidos?dono=eq.u1&order=created_at.asc&limit=5")

def test_erro_nao_vaza_chave():
    t = Gravador(status=500, corpo=b'{"message":"boom sk_live_123"}')
    with pytest.raises(NuvemErro) as e:
        ClientePostgrest(URL, "sk_live_123", t).selecionar("pedidos", {})
    assert "sk_live_123" not in str(e.value)

def test_falso_conflito_de_chave_vira_409():
    f = PostgrestFalso(); c = ClientePostgrest(URL, "x", f)
    c.inserir("pedidos", {"request_id": "REQ-20261204-0001"})
    with pytest.raises(NuvemErro, match="conflito"):
        c.inserir("pedidos", {"request_id": "REQ-20261204-0001"})
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F1: cliente PostgREST e Supabase falso para testes`.

---

## Tarefa 4: `EstadoSupabase` (pedidos, fila, concorrência)

**Arquivos:**
- Criar: `app/core/estado_supabase.py`
- Teste: `tests/test_armazem_contrato.py` (roda **os mesmos testes** nos dois armazéns)

**Interfaces:**
- Consome: `ClientePostgrest` (Tarefa 3), `ArmazemPedidos` (Tarefa 1), as tabelas e RPCs da Tarefa 2.
- Produz `EstadoSupabase(cliente: ClientePostgrest)`, que cumpre `ArmazemPedidos`. Regras:
  - `criar(..., dono, espaco)`: sem `dono` ou `espaco` → `EstadoErro("Pedido sem dono ou espaço.")`. O número vem de `rpc("novo_request_id", {"dia": quando.date()})`. Com `chave_idempotencia`, usa a `IdempotenciaSupabase` da Tarefa 5.
  - `carregar(request_id, dono: Optional[str] = None)`: com `dono`, filtra por ele. Não achou → `EstadoErro(f"Pedido {rid} não existe.")`, a mesma frase para "de outro dono".
  - `salvar(novo)`: `atualizar("pedidos", {"request_id": rid, "versao": len(atual.history)}, {..., "versao": len(novo.history), "dados": json})`. Lista vazia → `EstadoErro("Gravação desatualizada de …")`. Mantém a checagem de prefixo do histórico do `Estado` atual.
  - `arquivar(antes_de)`: marca `arquivado = true` nos terminais antigos. `carregar` continua achando. `listar` ignora os arquivados.
  - `anomalias()`: linhas cujo `dados` não valida como `TaskRequest`.
  - `proximo_da_fila()`: `rpc("pegar_proximo_pedido")`.
  - Qualquer `NuvemErro` → `EstadoErro(f"Banco indisponível: {frase}")`.

- [ ] **Testes que falham** (fixture `armazem` parametrizada: `["arquivos", "supabase_falso"]`):
```python
def test_criar_e_carregar(armazem): ...                       # mesmo payload volta igual
def test_mesma_chave_devolve_mesmo_pedido(armazem): ...
def test_salvar_concorrente_recusa(armazem):
    req = armazem.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E)
    v1 = req.transitar(Status.CLASSIFIED, AGORA); v2 = req.transitar(Status.CLASSIFIED, AGORA, motivo="outro")
    armazem.salvar(v1)
    with pytest.raises(EstadoErro, match="desatualizada"):
        armazem.salvar(v2)
def test_criar_dois_no_mesmo_instante(armazem):
    ids = {armazem.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E).request_id for _ in range(5)}
    assert len(ids) == 5
def test_proximo_da_fila_respeita_prioridade_e_idade(armazem): ...
def test_arquivar_so_terminais_e_ainda_carrega(armazem): ...

# só supabase:
def test_sem_dono_recusa(supabase): ...
def test_carregar_de_outro_dono_parece_inexistente(supabase):
    rid = supabase.criar("test_echo", {}, "cli", AGORA, dono=A, espaco=E).request_id
    with pytest.raises(EstadoErro, match=f"Pedido {rid} não existe"):
        supabase.carregar(rid, dono=B)
def test_supabase_fora_vira_estado_erro(supabase, falso):
    falso.fora_do_ar = True
    with pytest.raises(EstadoErro, match="Banco indisponível"):
        supabase.listar()
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA nos dois armazéns.
- [ ] Commit: `F1: EstadoSupabase com a mesma interface do Estado de arquivos`.

---

## Tarefa 5: Idempotência, diário de efeitos e aprovações no Supabase

**Arquivos:**
- Criar: `app/core/idempotencia_supabase.py` (`IdempotenciaSupabase`, `DiarioSupabase`)
- Criar: `app/core/aprovacoes_supabase.py` (`AprovacoesSupabase`)
- Modificar: `app/core/estado_supabase.py` (`diario()` devolve `DiarioSupabase`)
- Teste: `tests/test_idempotencia_contrato.py`, `tests/test_aprovacoes_contrato.py` (parametrizados nos dois armazéns, como na Tarefa 4)

**Interfaces:**
- `IdempotenciaSupabase(cliente, dono)`: `reservar(chave) -> Optional[str]` e `confirmar(chave, request_id)`, com **a mesma semântica** da `Idempotencia` atual: `None` = reservou agora; texto = pedido que já usou; `""` = outro criando agora; reserva abandonada há mais de `RESERVA_ABANDONADA_S = 60` s é retomada. A chave é guardada como `chave_de(chave)` (hash): nunca o texto original.
- `DiarioSupabase(cliente, request_id, relogio)`: `passo(nome, fazer, verificar=None)`, `estado(nome)`, `descartar_incertos()`. Mesmo comportamento do `DiarioDeEfeitos`, incluindo `EfeitoIncerto`.
- `AprovacoesSupabase(cliente, validade_horas=168)`: os mesmos métodos públicos de `Aprovacoes` (`solicitar`, `pedido_atual`, `decidir`, `situacao`). Cada `decidir` também grava uma linha em `registro_auditoria` (`acao="aprovou"`/`"negou"`, `ator=por`).

- [ ] **Testes que falham:** copiar a **intenção** dos testes atuais de `tests/test_idempotency.py` e `tests/test_permissions.py` (aprovação) para fixtures parametrizadas. Os testes atuais ficam como estão. Mais um:
```python
def test_aprovar_grava_auditoria(supabase_bundle):
    ...decidir(req, aprovado=True, por="dono", agora=AGORA)
    linhas = falso.tabela("registro_auditoria")
    assert linhas[-1]["acao"] == "aprovou" and linhas[-1]["dono"] == A
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F1: idempotencia, diario de efeitos e aprovacoes no Supabase`.

---

## Tarefa 6: Registros (operação, auditoria, custo)

**Arquivos:**
- Criar: `app/core/registros.py`
- Teste: `tests/test_registros.py`

**Interfaces:**
- Produz `class Registros(Protocol)`:
  - `operacao(op_id: str, dono: str, espaco: str, tipo: str, situacao: Literal["ok","falhou","andamento"], resumo: str, detalhes: dict | None = None) -> None`
  - `auditoria(dono: str, espaco: str, ator: str, acao: str, alvo: str, detalhes: dict | None = None) -> None`
  - `custo(op_id: str, dono: str, espaco: str, provedor: str, modelo: str, tokens_entrada: int, tokens_saida: int, custo_micro_usd: int) -> None`
  - `atividades(dono: str, limite: int = 50, antes_de_id: Optional[int] = None) -> list[dict]` (para a Central de Atividades, mais novo primeiro; a F3 usa).
- Implementações: `RegistrosSupabase(cliente)` e `RegistrosMemoria()` (testes e modo arquivos).
- `limpar_detalhes(d: dict) -> dict`: troca por `"***"` o valor de qualquer chave (em qualquer nível) cujo nome contenha `token`, `senha`, `secret`, `authorization`, `api_key`, `password` ou `cookie`. Corta texto acima de 500 caracteres. Recusa (`ValueError`) se o JSON final passar de 8 KB.
- `resumo` em linguagem simples (Etapa 7, opção A). Falha **sempre** com `situacao="falhou"`.
- **Combinado com a F2 (Gateway):** a F2 grava custo por uma interface simples. Neste plano, é o `Registros.custo` acima. Se a F2 tiver criado outro nome, a junção fica para o dono decidir entre as levas (anotar no resumo, não mudar o código da F2).

- [ ] **Testes que falham:**
```python
def test_detalhe_com_segredo_mascarado():
    d = limpar_detalhes({"a": 1, "Authorization": "Bearer x", "n": {"refresh_token": "y"}})
    assert d == {"a": 1, "Authorization": "***", "n": {"refresh_token": "***"}}
def test_detalhe_grande_recusado():
    with pytest.raises(ValueError): limpar_detalhes({"x": ["a" * 400] * 40})
def test_atividades_so_do_dono():
    r = RegistrosMemoria(); r.operacao("REQ-1", A, E, "lembrete", "ok", "Criei o lembrete")
    r.operacao("REQ-2", B, E2, "lembrete", "ok", "Outro"); assert [x["op_id"] for x in r.atividades(A)] == ["REQ-1"]
def test_supabase_grava_sem_segredo(falso): ...
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F1: registros de operacao, auditoria e custo`.

---

## Tarefa 7: Fábrica `montar_armazem` + troca por configuração + o motor registra operações

**Arquivos:**
- Modificar: `app/core/armazem.py` (acrescenta a fábrica)
- Modificar: `app/config.py` (nova chave `estado_backend`, padrão `"arquivos"`; valores aceitos `"arquivos"`/`"supabase"`; outro valor → `ConfigErro`)
- Modificar: `app/motor.py` (linhas 91–92: usar a fábrica)
- Modificar: `app/core/orchestrator.py` (a cada mudança de status de pedido com `context.dono`, chamar `registros.operacao`; sem dono, nada muda)
- Teste: `tests/test_armazem_fabrica.py`

**Interfaces:**
- Produz `@dataclass(frozen=True) class Armazem: estado: ArmazemPedidos; aprovacoes: Any; registros: Registros`.
- Produz `montar_armazem(cfg: Config, env: Mapping[str, str] = os.environ, transporte=None) -> Armazem`. Para `"supabase"`, exige `SUPABASE_URL` e `SUPABASE_CHAVE_SERVICO`; faltou → `ConfigErro("falta SUPABASE_URL/SUPABASE_CHAVE_SERVICO no ambiente")`.
- Consumido por: F3 (servidor na nuvem), F5, F7.

- [ ] **Testes que falham:**
```python
def test_padrao_e_arquivos(tmp_cfg):
    a = montar_armazem(tmp_cfg, env={})
    assert isinstance(a.estado, Estado) and isinstance(a.registros, RegistrosMemoria)
def test_supabase_sem_variaveis_recusa(tmp_cfg_supabase):
    with pytest.raises(ConfigErro, match="SUPABASE_CHAVE_SERVICO"): montar_armazem(tmp_cfg_supabase, env={})
def test_backend_desconhecido_recusa(): ...
def test_pedido_com_dono_gera_atividade(...): ...   # orquestrador + RegistrosMemoria: concluiu -> 1 linha "ok"
def test_falha_aparece_como_falha(...): ...         # FAILED -> situacao "falhou", resumo com o motivo
```
- [ ] Rodar: FALHA. Implementar. Rodar a **suíte inteira**: PASSA, com o mesmo número de falhas de ambiente da base.
- [ ] Commit: `F1: fabrica do armazem, configuracao estado_backend e atividades no orquestrador`.

---

## Tarefa 8: Prova ponta a ponta + documentação + resumo ao dono

**Arquivos:**
- Teste: `tests/test_prova_f1.py`
- Modificar: `nuvem/LEIA-ME.md` (como rodar o `010_corpo.sql`), `SECRETARIO_ENGINE/LEIA-ME.md` (seção curta "Estado no Supabase")

- [ ] **Teste de prova** (Supabase falso, motor de verdade): cria pedido `test_echo` com dono A → o motor processa → `COMPLETED` com evidência → 1 atividade "ok" para A, 0 para B → o mesmo pedido com a mesma chave não duplica → simula queda no meio (`RUNNING`) → a recuperação na partida faz o que faz hoje.
- [ ] Rodar a suíte inteira e copiar o placar para o resumo.
- [ ] Commit: `F1: prova ponta a ponta e documentacao`.
- [ ] Resumo ao dono, em português simples: o que mudou, como ligar (`estado_backend = "supabase"` + 2 variáveis), o que **não** mudou (o PC continua em arquivos), passo a passo para colar o `010_corpo.sql` no Supabase e pendências.

## Pendências que esta frente não resolve
- Módulos (lista, compras, lembretes, contas…) continuam em arquivo → F5.
- Retenção dos registros (quanto tempo guardar) → decisão do dono (pendência 7 do Plano Mestre).
- Telas da aba FAMÍLIA → fora do plano atual. Só a estrutura (`espacos`, `membros`, papéis) nasce aqui.
