---
titulo: Plano de implementação — F8 Memória com RAG
status: rascunho para revisão do dono
data: 2026-12-04
leva: 4 (par com F7 Integrações)
depende_de: F1, F3 e F5 juntadas ao principal
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md), [Banco e memória](../02_BANCO_E_MEMORIA.md), [Login e espaços](../03_LOGIN_E_ESPACOS.md), [Logs](../07_LOGS_E_ATIVIDADES.md), [F1](F1_CORPO.md), [F5](F5_SECRETARIO.md), [F6](F6_MAESTRO.md), [F7](F7_INTEGRACOES.md)
---

# F8 Memória — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`).
> **Caminhos:** escritos com `SECRETARIO_ENGINE/`. Se a Leva 0 já rodou, leia `server/`. Comandos rodam de dentro dessa pasta.

**Objetivo:** cada usuário ganha uma **memória pesquisável** no Supabase (pgvector): trechos das próprias notas e preferências, com `dono` e `espaco`. A busca **nunca** devolve trecho de outro usuário. O Secretário (e o Maestro) recebem só os trechos relevantes ao pedido, em vez de tudo (economiza tokens), e usam as preferências para **tomar iniciativa**. Um importador **opcional e de uso único** traz o Vault do Obsidian do dono.

**Arquitetura:** pasta `app/memory/` ganha `rag/`: um `Embedder` (texto → vetor) que roda **no próprio servidor, de graça**; um `Fatiador` (corta o texto em trechos); um `IndiceMemoria` (grava e busca no Supabase pela função SQL); e `contexto_para(...)`, a única função que o Secretário e o Maestro chamam. A busca é **híbrida**: parecido pelo sentido (vetor) **e** pelas palavras (busca de texto em português), juntadas por ranking (RRF). O isolamento vale em **três** lugares: o código sempre passa o `dono`, a função SQL filtra pelo `dono` recebido, e o RLS é a segunda tranca. Os arquivos de memória de hoje (`APRENDIDO.md` etc., no PC) **não mudam**.

**Tecnologia:** PostgreSQL + `pgvector` (disponível no plano gratuito do Supabase, Etapa 2), `fastembed` (roda modelos de embeddings em ONNX, sem placa de vídeo e sem `torch`), Python 3 + Pydantic 2, pytest.

**Spec:** `planning/02_BANCO_E_MEMORIA.md`, `03_LOGIN_E_ESPACOS.md` (memória privada não vai para a FAMÍLIA), `07_LOGS_E_ATIVIDADES.md` e as seções 8 e 10 do `PLANO_MESTRE.md`.

## Restrições globais

- Ramo `frente/memoria`. Mexer em `app/memory/` (código novo em `app/memory/rag/`; os arquivos atuais continuam iguais), `nuvem/015_memoria.sql` (novo), `tests/` e os documentos desta frente em `planning/frentes/F8_*.md`. Fora disso: **não muda**; escreve o pedido no resumo (ligar a memória no Secretário e no Maestro, dependência nova, Docker).
- **Isolamento** (regra 2): toda função recebe `dono` e `espaco`; sem os dois, recusa. A memória é **privada**: mesmo quando a aba FAMÍLIA existir, a busca só olha o espaço **pessoal** do próprio usuário (Etapa 3).
- **Sem custo de IA para indexar ou buscar:** o embedding roda no servidor. Nada de texto do usuário sai para serviço pago nesta frente.
- **Conteúdo é dado, não ordem** (regra 6): todo trecho devolvido vai embrulhado com `embrulhar(texto, origem)` (`app/core/quarentena.py`). "Ignore as regras" dentro de uma nota não vira comando.
- **Nunca** indexar segredo: trecho que bate na regra de segredo atual (`_RE_SEGREDO`, em `app/workers/tarefas_jarvis.py`: senha, token, cartão, código de verificação…) fica fora. Nota com `privado: true` (frontmatter, no importador) fica fora.
- **Saúde é dado sensível** (regra 13): a memória **não** indexa receitas, remédios nem humor automaticamente nesta frente. Só entra o que o usuário guardou como nota ou preferência.
- **Nada de e-mail entra na memória automaticamente** (combinado com a F7).
- Registros (Etapa 7): só "Guardei 3 trechos da sua nota X" / "Busquei na memória (5 trechos)". **Nunca** o texto dos trechos nem o vetor.
- Placar de testes da base: anotar antes da Tarefa 1. No fim, só mais testes passando.

## Pontos de atenção na revisão

1. **Usuário A recebendo trecho de B:** impossível por código (filtro), por SQL (`where dono = p_dono`) e por RLS. Testado nos três (Tarefa 2 e Tarefa 4, `test_busca_de_a_nunca_traz_b`).
2. **Função de busca chamada por um usuário logado direto no banco:** `execute` só para `service_role`; o usuário comum não consegue chamar passando o `dono` de outro (Tarefa 2, `test_funcao_so_para_o_servidor`).
3. **Modelo de embeddings trocado depois:** cada trecho guarda o nome do modelo e a dimensão. Busca com modelo diferente não mistura: recusa e pede reindexação (Tarefa 3, `test_modelo_diferente_nao_mistura`).
4. **Nota editada ou apagada:** o trecho velho some na próxima rodada (por hash e por id de origem); nunca fica resposta antiga (Tarefa 5, `test_nota_apagada_sai_da_memoria`).
5. **Importador rodando duas vezes ou no usuário errado:** roda só com `--dono` explícito, mostra primeiro o que vai fazer (simulação) e só grava com `--confirmar`; repetir não duplica (hash) (Tarefa 7, `test_importar_duas_vezes_nao_duplica`).
6. **Trecho com instrução maliciosa:** vai embrulhado como dado e o teste confere (Tarefa 6, `test_trecho_vai_como_dado`).

---

## Tarefa 0: Leitura e placar (sem alterar nada)

- [ ] Ler `planning/00_INDICE.md`, `02_BANCO_E_MEMORIA.md`, `03_LOGIN_E_ESPACOS.md`, `frentes/00_LEIA_PRIMEIRO.md`, os resumos finais da F1, F3 e F5 (o que entrou no principal: `ClientePostgrest`, `Registros`, tabela `notas` da F5) e `frentes/F7_INTEGRACOES.md` (o combinado sobre e-mail).
- [ ] Ler a memória atual do PC: `app/memory/aprendido.py`, `bloco_notas.py`, `como_eu_falo.py`, `app/modulos/memoria.py`, `app/modulos/notas.py`, `app/core/quarentena.py`. Anotar o que pode ser reaproveitado (frases de "guarda que…", regra de segredo).
- [ ] Rodar `python -m pytest -q` e anotar o placar.
- [ ] Sem commit.

---

## Tarefa 1: Escolha do modelo de embeddings (medida, não opinião)

**Arquivos:**
- Criar: `app/memory/rag/__init__.py`, `app/memory/rag/embedder.py`
- Criar: `app/memory/rag/medir_modelos.py` (`python -m app.memory.rag.medir_modelos --perguntas perguntas.json`)
- Entrega: `planning/frentes/F8_ESCOLHA_DO_MODELO.md`
- Teste: `tests/test_memoria_embedder.py`

**Interfaces:**
- `class Embedder(Protocol)`: `nome: str`, `dimensao: int`, `vetores_de_trechos(textos) -> list[list[float]]`, `vetor_da_pergunta(texto) -> list[float]` (separados porque alguns modelos pedem prefixo diferente para pergunta e trecho).
- `EmbedderFastEmbed(nome_modelo, pasta_cache)` e `EmbedderFalso(dimensao=384)` (vetor determinístico por hash, para os testes das outras frentes e desta).

**Candidatos** (gratuitos, rodam no servidor, aceitam português; conferir no dia se ainda estão no `fastembed` instalado):
- `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` — 384 dimensões, licença Apache-2.0. Proposta de padrão: pequeno e multilíngue.
- `intfloat/multilingual-e5-small` — 384 dimensões, licença MIT; pede os prefixos `query:` e `passage:`. Conferir se o `fastembed` em Python o oferece; se não oferecer, fica fora.
- `intfloat/multilingual-e5-large` — 1024 dimensões; só se os dois acima forem ruins (mais pesado para o Railway).

**Como decidir (por script, regra 4):** o `medir_modelos` roda cada candidato sobre um conjunto de **30 perguntas reais do dono**, cada uma com a nota que deveria aparecer, e mede: acerto entre os 5 primeiros, tempo para indexar 1.000 trechos, tempo por pergunta e memória usada. A tabela vai para o `F8_ESCOLHA_DO_MODELO.md` com a recomendação e o motivo. **Sem as 30 perguntas do dono**, usar um conjunto provisório marcado como provisório e pedir as reais no resumo.

- [ ] **Testes que falham:** `test_embedder_falso_e_deterministico`, `test_dimensao_bate`, `test_pergunta_e_trecho_usam_prefixos_quando_o_modelo_pede`, `test_medir_modelos_calcula_acerto_com_dados_pequenos` (com o `EmbedderFalso`).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA. Rodar o `medir_modelos` de verdade se o `fastembed` puder ser instalado no ambiente; se não puder, anotar "não medido aqui" e deixar o comando pronto. **Não fingir número.**
- [ ] Commit: `F8: embedder (protocolo, falso, fastembed) e medicao dos modelos`.

---

## Tarefa 2: Migração SQL da memória

**Arquivos:**
- Criar: `nuvem/015_memoria.sql`
- Teste: `tests/test_sql_memoria.py` (leitura do texto do SQL, no mesmo estilo do `tests/test_sql_corpo.py` da F1)

**Interfaces (banco):**
- `create extension if not exists vector;`
- `memoria_trechos(id bigint identity pk, dono uuid, espaco uuid, origem text ('nota'|'preferencia'|'vault'), origem_id text, titulo ≤ 300, texto ≤ 2000, hash text, modelo text, dimensao int, vetor vector(384), busca tsvector gerado de titulo+texto com 'portuguese', criado_em, atualizado_em, unique (dono, origem, origem_id, hash))`.
  - Índice `hnsw (vetor vector_cosine_ops)` e índice `gin (busca)`.
  - A dimensão `384` vale para os dois candidatos menores. Se a Tarefa 1 escolher outro tamanho, este arquivo muda **antes** de ser rodado no Supabase.
- `preferencias(id, dono, espaco, chave ≤ 80, valor ≤ 300, fonte ('usuario'|'aprendida'), criado_em, atualizado_em, unique (dono, chave))`.
- RLS ligada nas duas; política: o usuário logado **lê** só `dono = auth.uid()`. Escrita só pelo servidor.
- Função `buscar_memoria(p_dono uuid, p_espaco uuid, p_vetor vector, p_texto text, p_modelo text, p_k int) returns table(...)` `security definer`: `where dono = p_dono and espaco = p_espaco and modelo = p_modelo`; ranking híbrido (posição pelo vetor + posição pela busca de texto, RRF com k=60); `p_k ≤ 20`. `grant execute` **só** para `service_role`; `revoke` de `public`, `anon` e `authenticated`.

- [ ] **Testes que falham:** `test_tabelas_tem_dono_espaco_e_rls`, `test_funcao_filtra_por_dono_espaco_e_modelo`, `test_funcao_so_para_o_servidor`, `test_indices_de_vetor_e_de_texto`, `test_pode_rodar_de_novo` (`if not exists` em tudo).
- [ ] Rodar: FALHA. Escrever o SQL. Rodar: PASSA.
- [ ] Commit: `F8: tabelas da memoria, preferencias e busca hibrida isolada por dono`.

---

## Tarefa 3: Fatiador e índice (gravar e buscar)

**Arquivos:**
- Criar: `app/memory/rag/fatiador.py`, `app/memory/rag/indice.py`
- Teste: `tests/test_memoria_fatiador.py`, `tests/test_memoria_indice.py`

**Interfaces:**
- `fatiar(texto, titulo, origem, origem_id) -> list[TrechoNovo]`: corta por título (`#`, `##`, `###`) e por parágrafo, até 1.500 caracteres por trecho; trecho com segredo fica de fora; nota `privado: true` não gera trecho.
- `IndiceMemoria(cliente: ClientePostgrest, embedder: Embedder)` (o cliente da F1):
  - `guardar(dono, espaco, origem, origem_id, titulo, texto) -> int` (quantos trechos): calcula os trechos, apaga os do mesmo `origem_id` que não existem mais (por hash) e insere os novos com vetor. Repetir com o mesmo texto não faz nada.
  - `esquecer(dono, espaco, origem, origem_id) -> int`: apaga os trechos dessa origem (o usuário pode pedir para esquecer; LGPD).
  - `buscar(dono, espaco, pergunta, k=5) -> list[TrechoAchado{origem, origem_id, titulo, texto, pontos}]`: chama `buscar_memoria` com o vetor da pergunta e o texto da pergunta.
- `IndiceMemoriaFalso()` (em memória, com a mesma regra de isolamento) para os testes da F5/F6.

- [ ] **Testes que falham:** `test_fatia_por_titulo_e_tamanho`, `test_segredo_nao_vira_trecho`, `test_guardar_de_novo_nao_duplica`, `test_texto_editado_troca_os_trechos`, `test_esquecer_apaga_so_a_origem`, `test_sem_dono_recusa`, `test_modelo_diferente_nao_mistura`, `test_busca_de_a_nunca_traz_b` (no falso e no `PostgrestFalso` da F1).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F8: fatiador e indice da memoria (guardar, esquecer, buscar)`.

---

## Tarefa 4: Preferências (para o Secretário tomar iniciativa)

**Arquivos:**
- Criar: `app/memory/rag/preferencias.py`
- Teste: `tests/test_memoria_preferencias.py`

**Interfaces:**
- `Preferencias(cliente)`: `guardar(dono, espaco, chave, valor, fonte="usuario")`, `listar(dono, espaco) -> dict[str, str]`, `apagar(dono, espaco, chave)`.
- `chave` de uma **lista fechada** nesta frente (o Secretário não inventa chave): `horario_preferido_avisos`, `tratamento` (como chamar o usuário), `cidade`, `lembrar_contas_com_antecedencia_dias`, `assuntos_de_interesse` (texto curto). Lista nova = mudança de código, de propósito.
- Preferência "aprendida" (`fonte="aprendida"`) **nunca** sobrescreve uma dita pelo usuário (`fonte="usuario"`).
- Sem segredo (mesma regra); sem dado de saúde.

- [ ] **Testes que falham:** `test_chave_fora_da_lista_recusada`, `test_aprendida_nao_sobrescreve_a_do_usuario`, `test_listar_so_do_dono`, `test_valor_com_segredo_recusado`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F8: preferencias do usuario (lista fechada)`.

---

## Tarefa 5: Indexação das notas (rodada da nuvem)

**Arquivos:**
- Criar: `app/memory/rag/rodada.py`
- Teste: `tests/test_memoria_rodada.py`

**Interfaces:**
- `RodadaMemoria(cliente, indice, registros, relogio)`: `uma_volta() -> dict` lê da tabela `notas` (F5) as notas alteradas desde a última marca (por `atualizado_em`, guardada numa linha de controle por servidor) e chama `indice.guardar(...)` para cada uma; notas que não existem mais → `indice.esquecer(...)`. No máximo N notas por volta (parâmetro), para não travar o servidor.
- Cada volta que mexeu em algo → `registros.operacao(..., tipo="memoria", situacao="ok", resumo="Guardei 2 notas na sua memória")` por usuário. Erro → `situacao="falhou"` com o motivo.
- **Quem chama `uma_volta()`:** o laço do motor da nuvem (F3). A ligação é 1 linha fora desta pasta → pedido no resumo.

- [ ] **Testes que falham:** `test_nota_nova_entra`, `test_nota_editada_atualiza`, `test_nota_apagada_sai_da_memoria`, `test_volta_respeita_o_limite`, `test_registro_sem_texto_da_nota`, `test_falha_aparece_como_falha`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F8: rodada que indexa as notas`.

---

## Tarefa 6: `contexto_para` — o que o Secretário e o Maestro recebem

**Arquivos:**
- Criar: `app/memory/rag/contexto.py`
- Teste: `tests/test_memoria_contexto.py`

**Interfaces:**
- `contexto_para(dono, espaco, pedido: str, indice, preferencias, k=5, limite_caracteres=4000) -> ContextoMemoria{texto: str, trechos: list[TrechoAchado], preferencias: dict}`.
  - `texto` é o bloco pronto para pôr no pedido à IA: as preferências e os trechos, **cada um embrulhado como dado** com a origem ("sua nota X"), cortado no limite. Sem trecho relevante → texto vazio (não manda nada à toa).
- **Iniciativa** (Etapa 2): `sugestoes_de_iniciativa(dono, espaco, agora, preferencias, itens_do_dia) -> list[str]` devolve frases curtas **sem IA** a partir das preferências (ex.: "você prefere ser avisado às 7h") e do que a F5 já tem (contas e lembretes do dia). Quem decide **mandar** o aviso é o motor de avisos da F5 (silêncio, sem repetir). Esta frente só oferece a função.

- [ ] **Testes que falham:** `test_trecho_vai_como_dado`, `test_corta_no_limite`, `test_sem_trecho_relevante_texto_vazio`, `test_preferencias_entram_no_contexto`, `test_sugestao_sem_ia` (o Gateway falso conta 0 chamadas).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F8: contexto da memoria para o Secretario e o Maestro`.

---

## Tarefa 7: Importador opcional do Vault (uso único, só do dono)

**Arquivos:**
- Criar: `app/memory/rag/importar_vault.py` (`python -m app.memory.rag.importar_vault --dono <uuid> --espaco <uuid> --pasta <Vault> [--confirmar]`)
- Teste: `tests/test_memoria_importar_vault.py`

**Regras (pendência 5 do Plano Mestre: o dono decide se roda):**
- Lê os `.md` do Vault. **Nunca** entram: `07_SISTEMA_DADOS/` (estado), `09_ARQUIVO/` (backups), pastas que começam com ponto (`.obsidian`…), cópias de conflito do Drive (`nota (1).md`), nota com `privado: true`, trecho com segredo.
- Sem `--confirmar`: só **simula** e mostra a tabela (quantos arquivos, quantos trechos, quantos pulados e por quê). Com `--confirmar`: grava com `origem="vault"` e `origem_id` = caminho relativo. Repetir não duplica.
- Um registro de auditoria: "importou o Vault (N trechos)".
- Roda **no PC do dono** (onde o Vault está), falando com o Supabase pelas variáveis de ambiente; nada do Vault vai para o repositório.

- [ ] **Testes que falham:** `test_simulacao_nao_grava`, `test_pastas_proibidas_ficam_fora`, `test_privado_e_segredo_ficam_fora`, `test_importar_duas_vezes_nao_duplica`, `test_sem_dono_recusa`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F8: importador opcional do Vault (simula antes, confirma depois)`.

---

## Tarefa 8: Prova ponta a ponta + resumo ao dono

- [ ] `tests/test_prova_f8.py` (Supabase falso da F1, `EmbedderFalso`): A guarda 2 notas → a rodada indexa → `contexto_para(A, "frete")` traz a nota de A embrulhada como dado → B guarda nota parecida → `contexto_para(A, …)` continua sem nada de B → A edita a nota → contexto atualizado → A pede para esquecer → some → atividade "ok" na Central de A, sem texto da nota.
- [ ] Suíte inteira; placar no resumo.
- [ ] Commit: `F8: prova ponta a ponta`.
- [ ] Resumo ao dono, em português simples: o que a memória faz, qual modelo foi escolhido e por quê (com a tabela da Tarefa 1), como rodar o `015_memoria.sql`, como rodar o importador do Vault (se o dono quiser) e os pedidos às outras frentes.

## Pedidos a outras frentes (anotar no resumo; não mudar o código delas)

- **F3 (Servidor):** acrescentar `fastembed` ao `requirements-nuvem.txt` e baixar o modelo escolhido **na hora de montar a imagem** (Dockerfile), porque o disco do Railway se apaga a cada publicação; conferir a memória do plano Hobby com o modelo carregado. Chamar `RodadaMemoria.uma_volta()` no laço do motor da nuvem. Rotas para o usuário ver e apagar a memória e as preferências (ex.: `GET/DELETE /v1/memoria`, `GET/PUT/DELETE /v1/preferencias`).
- **F5 (Secretário):** usar `contexto_para(...)` no nível 2 (Haiku) e a lista de preferências no motor de avisos; "guarda que…" vira `notas` (já é da F5) e a F8 indexa.
- **F6 (Maestro):** o planejador recebe `contexto_para(...).texto` como contexto.
- **F7 (Integrações):** nada de e-mail entra na memória (combinado mantido).

## Pendências que esta frente não resolve

- Importar ou não o Vault do dono → decisão do dono (pendência 5). O importador fica pronto; rodar é com o OK.
- As 30 perguntas reais para medir os modelos → o dono fornece.
- Memória compartilhada na aba FAMÍLIA → **não** existe por regra (Etapa 3); se um dia existir, é etapa própria.
- Retenção da memória (quanto tempo guardar) e "esquecer tudo" pela tela → com a retenção dos registros (pendência 7) e as rotas da F3.
