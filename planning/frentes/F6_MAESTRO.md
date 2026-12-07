---
titulo: Plano de implementação — F6 Maestro (equipe com revisor, na nuvem)
status: rascunho para revisão do dono
data: 2026-12-04
leva: 3 (par com F5 Secretário)
depende_de: F1, F2 e F3 juntadas ao principal
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md), [Maestro](../05_MAESTRO.md), [Gateway](../06_GATEWAY_E_CUSTO.md), [Logs](../07_LOGS_E_ATIVIDADES.md), [Mãos locais](../09_MAOS_LOCAIS.md), [F1](F1_CORPO.md), [F2](F2_GATEWAY.md), [F3](F3_SERVIDOR.md), [F4](F4_APP.md)
---

# F6 Maestro — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`).
> **Caminhos:** escritos com `SECRETARIO_ENGINE/`. Se a Leva 0 já rodou, leia `server/`. Comandos rodam de dentro dessa pasta.

**Objetivo:** o Maestro vira uma **pequena equipe** que roda na nuvem para cada usuário: **planejador → executores (2+ em paralelo quando fizer sentido) → revisor obrigatório → entrega**. O plano é mostrado sempre, em linguagem simples, com o custo em **% da cota do mês**, e espera o OK. Cada trabalho roda numa área isolada e temporária. Toda chamada de IA passa pelo Gateway (F2). Arquivos entregues vão para o armazenamento do Supabase. Trabalho com pastas do PC vira pedido às mãos locais.

**Arquitetura:** pasta nova `app/maestro/` com a equipe (`equipe.py`), a área isolada (`area.py`), a estimativa (`estimativa.py`), os cálculos por script (`calculos.py`) e as entregas (`entregas.py`). O `app/agents/maestro.py` e o `app/workers/tarefas_maestro.py` passam a montar e usar a equipe. Os tipos de pedido continuam os mesmos (`maestro_planejar` P1 e `maestro_executar` **P2**, com o OK preso ao hash do plano): o significado de P0/P1/P2 não muda (regra 11). Como a tomada **API** do Gateway não tem ferramentas (não lê nem escreve arquivo), os executores **devolvem os arquivos como JSON** (`{arquivos: [{nome, conteudo}]}`) e **o Python** grava na área isolada. Isso vale para as duas tomadas, então o Maestro funciona igual no PC do dono (Claude Code) e na nuvem (API).

**Tecnologia:** Python 3 + Pydantic 2, `concurrent.futures` (paralelo), `pandas` (já no `requirements.txt`) para cálculos, a Storage API do Supabase pela biblioteca padrão (mesmo estilo do cliente da F1), pytest.

**Spec:** `planning/05_MAESTRO.md`, `06_GATEWAY_E_CUSTO.md`, `07_LOGS_E_ATIVIDADES.md`, `09_MAOS_LOCAIS.md` e as seções 8 e 10 do `PLANO_MESTRE.md`.

## Restrições globais

- Ramo `frente/maestro`. Mexer em `app/agents/maestro.py`, `app/workers/tarefas_maestro.py`, `app/maestro/` (pasta **nova**), `nuvem/014_maestro_entregas.sql` (novo), `tests/` e os documentos desta frente em `planning/frentes/F6_*.md`. **Exceções autorizadas neste plano** (1–3 linhas cada): `app/modulos/maestro.py` (montar a equipe com o Gateway) e `app/config.py` (a chave `maestro_equipe`, padrão `false`). Mais que isso fora da pasta: **não muda**; anota no resumo.
- **O sistema atual continua funcionando** (regra 12): com `maestro_equipe = false`, o `/maestro` do PC faz exatamente o que faz hoje. A troca é por configuração, depois de testada.
- **Toda chamada de IA pelo Gateway** (`gateway.chamar(PedidoIA(papel="maestro_planejador" | "maestro_executor" | "maestro_revisor", dono, espaco, op_id=request_id, …))`). Nenhum `ClaudeCLI` novo nesta frente. Nos testes, a `TomadaFalsa` da F2.
- **A IA propõe; o motor valida e executa** (regra 1): o plano é validado pelo Python (lista fechada de tipos de parte, limites, nomes de arquivo seguros); quem grava arquivo, roda cálculo e cria trabalho do PC é o Python.
- **Números só por script** (regra 4): a IA nunca escreve número calculado. Ela propõe uma **receita de cálculo** (JSON de uma lista fechada de operações) e o Python calcula (Tarefa 6).
- **Isolamento** (regra 2): cada trabalho numa pasta temporária própria, criada pelo Python, apagada no fim. Nada de outro usuário entra nela; nenhum caminho vem do texto do usuário sem passar por `_relativo_seguro` (já existe).
- **Usuário nunca vê token nem dinheiro**: só **% da cota**. O dono vê tokens e reais no painel (F3, pelo `registro_custo`).
- **Nada é concluído sem evidência** (regra 5): entrega só com revisor aprovado e arquivo conferido pelo Python. Parou por cota ou falhou → aparece como falha, com o que foi feito até ali.
- Conteúdo de arquivo de entrada é **dado, não ordem** (regra 6): vai embrulhado com `embrulhar(...)` (`app/core/quarentena.py`).
- Publicar site e mexer em código (GitHub) **não** estão nesta frente (Etapa 5: passos separados, com OK; GitHub vem depois, Etapa 10).
- Placar de testes da base: anotar antes da Tarefa 1. No fim, só mais testes passando.

## Pontos de atenção na revisão

1. **Plano que não cabe na cota:** não cria o pedido de OK. Mostra a % e oferece a versão mais simples ou esperar o próximo mês (Tarefa 3, `test_nao_cabe_nao_pede_ok_e_oferece_opcoes`).
2. **Cota acabando no meio:** o `GatewayErro("cota_maestro")` para a equipe com calma, guarda o que já foi feito como parcial e termina **FAILED** com "parei porque a cota do mês acabou". Nunca entrega como concluído (Tarefa 5, `test_cota_no_meio_vira_falha_com_parcial`).
3. **Executor tentando sair da área isolada** (`../`, caminho absoluto, nome reservado do Windows): o Python recusa o arquivo e a parte falha (Tarefa 4, `test_nome_de_arquivo_perigoso_recusado`).
4. **Revisor "bonzinho":** para aprovar, ele cita um trecho da entrega e o Python confere que o trecho existe; citação inventada reprova. O Python nunca aprova por cima de um "não" do revisor (Tarefa 5, `test_citacao_inventada_reprova`).
5. **Laço de correção:** no máximo **1** devolução ao executor por parte; reprovou de novo → falha clara (Tarefa 5, `test_uma_devolucao_so`).
6. **Queda do servidor no meio** (o Railway reinicia): cada passo usa o diário de efeitos (F1: `estado.diario(...)`); ao voltar, não repete parte concluída nem cria trabalho do PC em dobro (Tarefa 7, `test_queda_no_meio_nao_duplica`).

---

## Tarefa 0: Leitura, auditoria do Maestro atual e placar

**Arquivos:** nenhum código alterado. Entrega: `planning/frentes/F6_AUDITORIA.md`.

- [ ] Ler `planning/00_INDICE.md`, `05_MAESTRO.md`, `06_GATEWAY_E_CUSTO.md`, `09_MAOS_LOCAIS.md`, `frentes/00_LEIA_PRIMEIRO.md`, `frentes/F2_GATEWAY.md` (interfaces), `frentes/F3_SERVIDOR.md` (Tarefa 6) e o resumo final da F1, da F2 e da F3 (o que realmente entrou no principal).
- [ ] Auditar `app/agents/maestro.py` (plano com até 5 tarefas, revisão), `app/workers/tarefas_maestro.py` (filhos `claude_local` em Haiku, diário de efeitos, prova), `app/modulos/maestro.py`, `app/receitas/` (guarda planos que deram certo pelo `hash_plano`) e os testes `tests/test_maestro*.py`. Tabela **preservar / adaptar / substituir**.
- [ ] Rodar `python -m pytest -q` e anotar o placar.
- [ ] Commit só do `F6_AUDITORIA.md`: `F6: auditoria do Maestro e placar de partida`. Resumo de 5 linhas ao dono.

---

## Tarefa 1: Contrato do plano da equipe

**Arquivos:**
- Criar: `app/maestro/__init__.py`, `app/maestro/plano.py`
- Teste: `tests/test_maestro_plano.py`

**Interfaces:**
- `TipoParte = Literal["texto", "calculo", "site", "pc"]` (lista fechada; tipo novo = mudança de código, de propósito).
  - `texto`: relatório, análise escrita, documento.
  - `calculo`: números a partir de arquivo de dados (CSV); a IA dá a receita, o Python calcula (Tarefa 6).
  - `site`: arquivos de um site (HTML/CSS). **Não** publica.
  - `pc`: organizar pastas do PC do usuário → vira trabalho das mãos locais (Tarefa 7).
- `Parte(BaseModel, extra="forbid")`: `indice`, `tipo`, `briefing ≤ 6000`, `criterio ≤ 600` (o que o revisor confere), `arquivos_esperados: list[str]` (1..10, nomes seguros), `depende_de: list[int]` (só partes anteriores).
- `PlanoEquipe(BaseModel, extra="forbid")`: `resumo ≤ 1500` (linguagem simples, é o que o usuário lê), `partes: list[Parte]` (1..`LIMITE_PARTES`), `versao_simples: list[Parte] | None` (a alternativa mais barata, ≤ 2 partes), `pendencias: list[str]`.
- `LIMITE_AGENTES_POR_TRABALHO` (parâmetro, padrão proposto **4** executores ao mesmo tempo) e `LIMITE_PARTES` (padrão proposto **8**). O dono pode mudar.
- `hash_plano(plano)`: o mesmo cálculo de hoje (sha256 do JSON ordenado), calculado **sem** os campos novos quando eles estão no valor padrão, para as receitas antigas continuarem sendo achadas.

- [ ] **Testes que falham:** `test_tipo_de_parte_fora_da_lista_recusado`, `test_depende_de_parte_futura_recusado`, `test_nome_de_arquivo_inseguro_recusado` (reusa `_relativo_seguro`), `test_mais_partes_que_o_limite_recusado`, `test_hash_de_plano_antigo_nao_muda`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F6: contrato do plano da equipe (partes, limites, versao simples)`.

---

## Tarefa 2: Planejador pelo Gateway

**Arquivos:**
- Modificar: `app/agents/maestro.py` (nova classe `Planejador`; o `Maestro` atual continua para o modo antigo)
- Teste: `tests/test_maestro_planejador.py`

**Interfaces:**
- `Planejador(gateway).planejar(pedido: str, dono, espaco, op_id, contexto: str = "") -> PlanoEquipe`: `papel="maestro_planejador"`, `json_schema` do `PlanoEquipe`. A resposta passa pela validação da Tarefa 1; inválida → `MaestroErro("plano_invalido")`, sem tentar de novo sozinho.
- No modo nuvem, o planejador **não** lê arquivo nenhum: o contexto vem do pedido (e, depois, da memória da F8). No PC do dono, o modo antigo continua lendo o Vault.

- [ ] **Testes que falham:** `test_planejador_usa_o_papel_certo_e_o_dono`, `test_plano_invalido_vira_erro_claro`, `test_contexto_do_usuario_vai_embrulhado_como_dado`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F6: planejador pelo Gateway`.

---

## Tarefa 3: Estimativa em % da cota e o pedido de OK

**Arquivos:**
- Criar: `app/maestro/estimativa.py`
- Modificar: `app/workers/tarefas_maestro.py` (`TarefaPlanejar` no modo equipe)
- Teste: `tests/test_maestro_estimativa.py`

**Interfaces:**
- `estimar(plano, parametros) -> EstimativaMaestro` (a da F2): para cada parte, o executor e o revisor; para cada um, tokens de entrada e saída **calculados por fórmula** a partir do tamanho do briefing e dos arquivos esperados, com folga para 1 devolução. Os multiplicadores são **parâmetros** (`maestro_estimativa.json`), ajustados depois pelo consumo real que o Gateway registra. Nunca de cabeça.
- `TarefaPlanejar` (modo equipe): planeja → estima → `gateway.estimar_maestro(dono, est)`.
  - **Cabe:** cria o `maestro_executar` (P2) como hoje, com o plano, `custo_pct` e o hash. O resultado do planejamento guarda `{plano: {resumo, passos}, cota: {custo_pct, cabe: true, opcoes: []}}`, que é o que a F3 expõe no `PedidoDetalhe` e a F4 mostra.
  - **Não cabe:** **não** cria pedido de OK. Responde com a % e as opções: "fazer a versão simples (~N%)" (se a `versao_simples` couber) ou "esperar o próximo mês". A escolha da versão simples vira um novo `maestro_planejar` com a versão simples já como plano (o usuário ainda aprova).
- A mensagem do plano, em linguagem simples: o resumo, os passos numerados, "deve usar ~N% da sua cota do mês" e, se tiver parte `pc`, a lista do que será feito no PC (pastas e quantidades).

- [ ] **Testes que falham:** `test_estimativa_vem_da_formula_e_dos_parametros`, `test_cabe_cria_pedido_de_ok_com_porcentagem`, `test_nao_cabe_nao_pede_ok_e_oferece_opcoes`, `test_versao_simples_vira_novo_plano_que_ainda_pede_ok`, `test_mensagem_lista_o_que_sera_feito_no_pc`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F6: estimativa em porcentagem da cota e pedido de OK`.

---

## Tarefa 4: Área isolada e executores em paralelo

**Arquivos:**
- Criar: `app/maestro/area.py`, `app/maestro/equipe.py`
- Teste: `tests/test_maestro_area.py`, `tests/test_maestro_executores.py`

**Interfaces:**
- `AreaTrabalho.criar(base: Path, request_id) -> AreaTrabalho` (pasta nova `base/<request_id>-<aleatório>`, só do processo), `gravar(nome, conteudo: str|bytes)` (passa por `_relativo_seguro`, limite de tamanho por arquivo e por trabalho), `ler(nome)`, `apagar()` (sempre no `finally` do trabalho). Na nuvem, `base` = pasta temporária do sistema (o disco do Railway é temporário mesmo).
- `Executor(gateway).fazer(parte, entradas: dict[str,str], dono, espaco, op_id) -> EntregaParte`: `papel="maestro_executor"`, resposta em JSON `{arquivos: [{nome, conteudo}], observacoes}`. Só nomes que estão em `parte.arquivos_esperados` são aceitos; o resto é ignorado e anotado.
- `Equipe.executar(plano, area, …)`: roda as partes em **ondas** (respeitando `depende_de`), cada onda em paralelo com `ThreadPoolExecutor(max_workers=LIMITE_AGENTES_POR_TRABALHO)`. Cada parte é um passo do diário de efeitos (`estado.diario(request_id, relogio)`, da F1), com o nome `parte_<i>`: já feita não refaz.
- Partes `texto` e `site`: o executor escreve os arquivos. Partes `calculo`: Tarefa 6. Partes `pc`: Tarefa 7.

- [ ] **Testes que falham:** `test_area_apagada_mesmo_com_erro`, `test_nome_de_arquivo_perigoso_recusado` (`../x`, `C:\x`, `/etc/x`, `CON.txt`), `test_arquivo_grande_demais_recusado`, `test_partes_independentes_rodam_juntas` (relógio/latch falso prova que 2 começaram antes de 1 terminar), `test_nunca_passa_do_limite_de_agentes`, `test_depende_de_espera_a_anterior`, `test_parte_ja_feita_nao_refaz`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F6: area isolada e executores em paralelo`.

---

## Tarefa 5: Revisor obrigatório (com 1 devolução) e cota no meio

**Arquivos:**
- Criar: `app/maestro/revisor.py`
- Modificar: `app/maestro/equipe.py`
- Teste: `tests/test_maestro_revisor.py`

**Interfaces e regras:**
- `Revisor(gateway).revisar(parte, entrega_lida_do_disco, dono, espaco, op_id) -> Revisao{ok, motivo, citacao}`: `papel="maestro_revisor"`, **outro papel** do planejador e do executor (o trabalho não se avalia sozinho). Recebe o briefing, o critério e o **conteúdo real lido pelo Python**; não recebe o raciocínio do planejador.
- Para aprovar, o revisor **copia um trecho** da entrega que prova o critério. O Python confere (ignorando espaços e maiúsculas) que o trecho existe no arquivo. Não existe → reprovado. `ok` final = revisor disse sim **e** o Python conferiu.
- Reprovada → **1** devolução ao executor, com o motivo do revisor e a entrega anterior (embrulhada como dado) no briefing. Reprovada de novo → a parte falha com o motivo.
- `GatewayErro("cota_maestro")` em qualquer chamada → para de abrir partes novas, espera as que estão rodando, e o trabalho termina FAILED "parei porque a cota do mês acabou", com a lista do que ficou pronto (o que ficou pronto **e** foi aprovado ainda é entregue como parcial, marcado assim).
- Outros `GatewayErro` (`provedor_fora`…) → a parte falha com a frase do Gateway.

- [ ] **Testes que falham:** `test_revisor_e_outro_papel`, `test_revisor_nao_ve_o_raciocinio_do_planejador`, `test_citacao_inventada_reprova`, `test_python_nunca_aprova_por_cima`, `test_uma_devolucao_so`, `test_devolucao_leva_o_motivo`, `test_cota_no_meio_vira_falha_com_parcial`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F6: revisor obrigatorio com citacao conferida e uma devolucao`.

---

## Tarefa 6: Cálculos por script (planilhas e relatórios de vendas)

**Arquivos:**
- Criar: `app/maestro/calculos.py`
- Teste: `tests/test_maestro_calculos.py`

**Interfaces e regras:**
- A parte `calculo` tem 2 chamadas: (1) o executor recebe **só o cabeçalho e 20 linhas de amostra** do CSV (embrulhadas como dado) e devolve uma **receita**: lista de operações de uma **lista fechada** — `filtrar(coluna, op, valor)`, `agrupar(colunas)`, `somar/media/contar/minimo/maximo(coluna)`, `ordenar(coluna, desc)`, `limitar(n)`, `percentual(coluna)`; (2) o Python executa a receita com `pandas` sobre o arquivo **inteiro** e grava o resultado (`resultado.csv` + tabela em Markdown). O texto que interpreta os números (se pedido) é escrito **depois**, recebendo a tabela calculada, e o revisor confere que cada número citado está na tabela.
- **Nunca** executar código escrito pela IA (sem `eval`, sem `exec`, sem rodar `.py` gerado). Operação fora da lista → a parte falha com "não sei fazer esse cálculo ainda".
- Entrada: CSV até um limite de tamanho (parâmetro). XLSX: só se houver leitor no `requirements-nuvem.txt` (hoje não há `openpyxl`); senão, a frase pede o arquivo em CSV. Anotar no resumo.

- [ ] **Testes que falham:** `test_receita_soma_por_grupo_bate_com_pandas_direto`, `test_operacao_fora_da_lista_recusada`, `test_nada_de_eval` (procura `eval(`/`exec(` no módulo), `test_numero_no_texto_que_nao_esta_na_tabela_reprova`, `test_amostra_vai_embrulhada_como_dado`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F6: calculos por receita (lista fechada), sem codigo da IA`.

---

## Tarefa 7: Entrega no Supabase Storage, trabalho do PC e registros

**Arquivos:**
- Criar: `app/maestro/entregas.py`, `nuvem/014_maestro_entregas.sql`
- Modificar: `app/workers/tarefas_maestro.py` (`TarefaExecutarPlano` no modo equipe)
- Teste: `tests/test_maestro_entregas.py`, `tests/test_sql_maestro_entregas.py`, `tests/test_maestro_execucao.py`

**Interfaces:**
- `class ArmazemEntregas(Protocol)`: `guardar(dono, request_id, nome, dados: bytes, tipo_mime) -> str` (caminho) e `link_temporario(dono, caminho, validade_s=600) -> str`.
  - `EntregasSupabase(url, chave_servico, transporte=None)`: bucket **privado** `entregas`, caminho `<dono>/<request_id>/<nome>`; o `link_temporario` confere que o caminho começa com o `dono` pedido (nunca devolve arquivo de outro).
  - `EntregasNaPasta(pasta)` (modo PC, na pasta privada fora do Drive) e `EntregasMemoria()` (testes).
- `014_maestro_entregas.sql`: cria o bucket privado `entregas` e as políticas de `storage.objects`: o usuário logado só **lê** objetos cuja primeira pasta é o próprio `auth.uid()`; só o servidor escreve.
- **Trabalho do PC:** parte `pc` aprovada → `criar_trabalho_pc(dono, espaco, request_id, tipo, payload)` (F3, `app/api/maos_nuvem.py`), dentro de um passo do diário (`trabalho_pc_<i>`), para não duplicar. O plano aprovado já listou o que será feito (Tarefa 3): esse é o OK das ações. Ações perigosas que o app do PC ainda não sabe fazer voltam como falha do PC (F4, lista fechada). O Maestro espera o resultado na fila; PC desligado → a F3 avisa o usuário.
- **Registros (F1):** `registros.operacao(op_id=request_id, dono, espaco, tipo="maestro", situacao, resumo, detalhes)`, com `detalhes` = `{etapas: [...], agentes: n, partes: [{indice, tipo, ok, motivo}], tempo_s, custo_pct}`. **Sem** conteúdo de arquivo nem texto da IA (Etapa 7). O "ver detalhes" da Central lê isso.
- Resultado final do pedido: `{texto (resumo simples), entregas: [caminhos], parcial: bool, custo_pct_real}`. A F3 transforma `entregas` em links pela rota combinada com a F4.

- [ ] **Testes que falham:** `test_entrega_vai_para_a_pasta_do_dono`, `test_link_de_outro_dono_recusado`, `test_sql_bucket_privado_e_politica_por_dono`, `test_parte_pc_vira_um_trabalho_so_mesmo_com_queda`, `test_queda_no_meio_nao_duplica`, `test_registro_sem_conteudo`, `test_falha_aparece_como_falha_na_central`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F6: entregas no Storage, trabalho do PC e registros`.

---

## Tarefa 8: Liga-desliga e prova ponta a ponta

**Arquivos:**
- Modificar: `app/config.py` (1 chave: `maestro_equipe = false`), `app/modulos/maestro.py` (montar a equipe quando a chave estiver ligada)
- Teste: `tests/test_prova_f6.py`
- Modificar: `SECRETARIO_ENGINE/LEIA-ME.md` (seção curta "Maestro em equipe")

- [ ] **Teste de prova** (Gateway com `TomadaFalsa`, Supabase falso da F1, entregas em memória, relógio falso): usuário A pede "relatório de vendas do CSV + texto" → plano com 3 partes (calculo, texto, texto) e "~N% da cota" → OK → as 2 partes independentes rodam juntas → o revisor reprova uma, ela volta 1 vez e passa → entregas na pasta de A → atividade "ok" na Central de A, nada para B → custo registrado com os papéis certos → segundo trabalho grande que não cabe → oferece a versão simples, sem pedido de OK.
- [ ] `test_modo_antigo_continua_igual`: com `maestro_equipe = false`, os testes atuais do Maestro passam sem mudança.
- [ ] Suíte inteira; placar no resumo.
- [ ] Commit: `F6: chave maestro_equipe e prova ponta a ponta`.
- [ ] Resumo ao dono, em português simples: o que o Maestro em equipe faz, como ligar, o que ainda não faz (publicar site, GitHub, XLSX, ações perigosas no PC) e os parâmetros que o dono aprova (limite de agentes, limite de partes, multiplicadores da estimativa).

## Combinados com outras frentes

- **F1 (Corpo):** usa `estado.diario(request_id, relogio)` (diário de efeitos), `Registros.operacao(...)` e o `dono`/`espaco` do `Context` do pedido. Pedido sem `dono` (PC antigo) → modo antigo.
- **F2 (Gateway):** `papel` `maestro_planejador`/`maestro_executor`/`maestro_revisor`; `gateway.estimar_maestro(dono, EstimativaMaestro(...))` antes do OK; trata `GatewayErro("cota_maestro")` no meio. Modelo por papel é do Gateway, não do Maestro.
- **F3 (Servidor):** expõe no `PedidoDetalhe` os campos `plano` e `cota` que a F6 grava no resultado do planejamento (pedido da F4). Precisa de uma rota para o link temporário das entregas (ex.: `GET /v1/pedidos/{id}/entregas`, usando `ArmazemEntregas.link_temporario`) e de um jeito de o usuário **mandar o arquivo de entrada** (CSV) — ex.: `POST /v1/arquivos` para o Storage. Sem isso, o Maestro na nuvem só trabalha com o texto do pedido. A F6 usa `criar_trabalho_pc(...)` como está no plano da F3.
- **F4 (App):** mostra plano, % e opções; aprova pelo `request_id`; baixa as entregas pelo link.
- **F5 (Secretário):** passa ao Maestro só trabalho grande (o critério atual não muda nesta frente).
- **F8 (Memória):** quando existir, o planejador recebe trechos da memória do próprio usuário como contexto (embrulhados como dado). Fora desta frente.

## Pendências que esta frente não resolve

- Publicar site e mexer em código pelo GitHub → passos separados, com OK (Etapa 5); GitHub é Etapa 10.
- Ler XLSX na nuvem → precisa de leitor no `requirements-nuvem.txt` (decisão do dono/F3).
- Valores finais de `LIMITE_AGENTES_POR_TRABALHO`, `LIMITE_PARTES` e dos multiplicadores da estimativa → dono aprova; os multiplicadores são recalculados por script com o consumo real registrado pelo Gateway.
- Retenção das entregas no Storage (quanto tempo guardar) → junto com a retenção dos registros (pendência 7 do Plano Mestre).
