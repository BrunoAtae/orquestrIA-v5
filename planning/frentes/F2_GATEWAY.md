---
titulo: Plano de implementação — F2 Gateway (porta da IA e cotas)
status: rascunho para revisão do dono
data: 2026-12-04
leva: 1 (par com F1 Corpo)
depende_de: nada (a ligação com o banco da F1 é feita na junção da Leva 1)
relacionados: [Frentes](../11_FRENTES.md), [Plano Mestre](../PLANO_MESTRE.md), [Gateway e custo](../06_GATEWAY_E_CUSTO.md), [Maestro](../05_MAESTRO.md), [Infra](../01_INFRAESTRUTURA.md), [F1](F1_CORPO.md), [F5](F5_SECRETARIO.md), [F7](F7_INTEGRACOES.md)
---

# F2 Gateway — Plano de implementação

> **Para agentes:** use superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans, tarefa por tarefa. Os passos usam caixas (`- [ ]`).
> **Caminhos:** escritos com `SECRETARIO_ENGINE/`. Se a Leva 0 já rodou, leia `server/`. Comandos rodam de dentro dessa pasta.

**Objetivo:** criar a **única porta** por onde o sistema fala com a IA. Ela escolhe a tomada (Claude Code ou API), conta tokens e custo por chamada e por usuário, aplica a cota mensal **só do Maestro**, segura abuso do Haiku/Secretário com uma trava invisível e avisa o dono quando o gasto do Haiku passa de um valor.

**Arquitetura:** pasta nova `app/gateway/`, sem mexer em nenhum arquivo de fora. O `Gateway` recebe por construtor tudo de que precisa (tomadas, tabela de preços, livro de custo, limites, relógio, id do admin). Assim a F1 liga o livro de custo no banco e a F3 monta o Gateway no servidor **sem** a F2 tocar em `app/config.py` nem em `app/motor.py`. Os agentes atuais (`claude_cli.py`, `haiku.py`, `maestro.py`) **não são alterados** nesta frente: quem passa a chamar o Gateway são a F5 (Secretário), a F6 (Maestro) e a F7 (resumo de e-mail).

**Tecnologia:** Python 3 + Pydantic 2 (já usados), biblioteca padrão para HTTP (mesmo estilo de `app/nuvem/supabase.py`), pytest. Nenhuma dependência nova.

**Spec:** `planning/06_GATEWAY_E_CUSTO.md`, `05_MAESTRO.md` (aprovação e custo), `01_INFRAESTRUTURA.md` (regra da assinatura) e as seções 8 e 10 do `PLANO_MESTRE.md`.

## Restrições globais

- Ramo `frente/gateway`. Mexer **só** em `app/gateway/` (pasta nova) e `tests/` (arquivos novos `tests/test_gateway_*.py`). Fora disso: **não muda**; escreve o pedido no resumo final.
- **Não alterar** `app/agents/claude_cli.py`, `haiku.py`, `maestro.py`. O Gateway pode **importar** o `ClaudeCLI` para a tomada Claude Code.
- O sistema atual continua igual: nenhuma chamada de hoje passa a ir pelo Gateway nesta frente.
- **Assinatura do dono só para o dono** (regra 10): a tomada Claude Code atende **só** quando `dono == ORQUESTRIA_ADMIN_ID`. Para qualquer outro usuário, nunca.
- Tomada **API Anthropic** nasce **desligada** (`api_ligada = False`). Com ela desligada, nenhum byte sai para a API. Nos testes, **nenhuma** chamada real (transporte falso).
- Nenhuma chave no código. A API lê `ANTHROPIC_API_KEY` do ambiente, só no momento de chamar. A chave nunca aparece em log, erro ou registro.
- **Números só por script** (regra 4): preços, cota, teto anti-abuso e valor do alerta são **parâmetros**. O código não tem nenhum preço escrito. O script de cota (Tarefa 8) calcula a partir dos preços oficiais que o dono copia da página no dia.
- Dinheiro em **micro-dólares inteiros** (`custo_micro_usd: int`), igual à coluna da F1. Nada de `float` para dinheiro.
- Nunca gravar o texto do pedido nem da resposta da IA no registro de custo: só tamanhos, tokens, modelo, tomada e papel.
- Placar de testes da base: anotar antes da Tarefa 1 (`python -m pytest -q`). No fim, só pode ter **mais** testes passando.

## Pontos de atenção na revisão

1. **Usuário comum caindo na assinatura do dono:** se a API estiver desligada, um usuário que não é o admin recebe `GatewayErro("sem_ia")`, **nunca** cai no Claude Code (Tarefa 6, `test_usuario_comum_nunca_usa_claude_code`).
2. **Maestro passando da cota no meio do trabalho:** a estimativa é conferida antes do OK, e cada chamada do Maestro confere de novo. Esgotou: `GatewayErro("cota_maestro")`, sem chamar a IA. Quem decide o que fazer com o trabalho pela metade é a F6 (Tarefa 5, `test_maestro_sem_cota_nao_chama`).
3. **Robô martelando o Haiku:** a trava por minuto e o teto diário barram **antes** de chamar a IA; a frase é a mesma que a F5 já espera ("Não consegui entender agora; tente em alguns minutos."). O usuário nunca vê contador (Tarefa 4, `test_trava_por_minuto`, `test_teto_diario`).
4. **Alerta do Haiku disparando toda hora:** avisa o dono **uma vez** por mês por faixa ultrapassada (Tarefa 4, `test_alerta_uma_vez_por_mes`).
5. **Modelo sem preço na tabela:** a chamada é recusada com `GatewayErro("sem_preco")`. Nunca registra custo zero inventado (Tarefa 2, `test_modelo_sem_preco_recusa`).
6. **Segredo no registro:** o registro de custo não tem nenhum campo de texto livre vindo da IA, e o teste confere que a chave da API e o texto do prompt não aparecem em nada que foi gravado (Tarefa 7, `test_nada_de_texto_nem_chave_no_registro`).

---

## Tarefa 0: Leitura e placar (sem alterar nada)

- [ ] Ler `planning/00_INDICE.md`, `05_MAESTRO.md`, `06_GATEWAY_E_CUSTO.md`, `frentes/00_LEIA_PRIMEIRO.md`, `frentes/F1_CORPO.md` (Tarefa 6), `frentes/F5_SECRETARIO.md` (Tarefas 5 e 6) e `frentes/F7_INTEGRACOES.md` (resumo de e-mail).
- [ ] Ler como a IA é chamada hoje: `app/agents/claude_cli.py` (`ClaudeCLI.executar`, `Resposta`, `ClaudeErro.cota`), `haiku.py` e `maestro.py`. Anotar no resumo: a `Resposta` já traz `bruto["usage"]` (tokens) e `custo_usd`.
- [ ] Rodar `python -m pytest -q` e anotar o placar real.
- [ ] Sem commit.

---

## Tarefa 1: Contrato do Gateway (tipos que as outras frentes usam)

**Arquivos:**
- Criar: `app/gateway/__init__.py`, `app/gateway/contrato.py`
- Teste: `tests/test_gateway_contrato.py`

**Interfaces (produz; nomes exatos, usados pela F5, F6 e F7):**
- `Papel = Literal["secretario", "maestro_planejador", "maestro_executor", "maestro_revisor"]`.
  - `secretario` = Haiku e o que mais o Secretário usar: **sem cota**, com trava anti-abuso. A F5 e a F7 usam este.
  - Os três `maestro_*` **gastam a cota mensal** do usuário. A F6 usa estes.
- `Imagem(BaseModel)`: `tipo_mime: Literal["image/jpeg","image/png","image/webp","application/pdf"]`, `dados: bytes` (até 5 MB, o mesmo limite da F5).
- `PedidoIA(BaseModel, extra="forbid")`: `papel`, `dono: str` (uuid), `espaco: str` (uuid), `op_id: str` (o `request_id` ou id próprio, igual ao da F1), `texto: str` (até 200.000 caracteres), `sistema: str | None`, `imagens: list[Imagem] = []`, `json_schema: dict | None`, `modelo: str | None` (vazio = o padrão do papel), `max_tokens_saida: int` (padrão por papel).
- `RespostaIA(BaseModel)`: `texto: str`, `modelo: str`, `tomada: Literal["claude_code","api_anthropic","falsa"]`, `tokens_entrada: int`, `tokens_saida: int`, `custo_micro_usd: int`.
- `GatewayErro(Exception)`: `codigo: Literal["devagar","limite_do_dia","cota_maestro","sem_ia","sem_preco","provedor_fora","resposta_invalida","entrada_invalida"]` e `frase: str` (português, sem segredo, pronta para o usuário).
- Função pública única: `Gateway.chamar(pedido: PedidoIA) -> RespostaIA` (Tarefa 6) e `Gateway.estimar_maestro(dono, estimativa) -> EstimativaCota` (Tarefa 5).

- [ ] **Testes que falham:**
```python
def test_pedido_recusa_campo_extra():
    with pytest.raises(ValidationError): PedidoIA.model_validate({**PEDIDO_OK, "chave_api": "x"})
def test_imagem_acima_de_5mb_recusada():
    with pytest.raises(ValidationError): Imagem(tipo_mime="image/png", dados=b"x" * (5 * 1024 * 1024 + 1))
def test_papel_fora_da_lista_recusado():
    with pytest.raises(ValidationError): PedidoIA.model_validate({**PEDIDO_OK, "papel": "qualquer"})
def test_dono_e_espaco_precisam_ser_uuid(): ...
def test_erro_tem_frase_em_portugues():
    e = GatewayErro("devagar"); assert e.frase == "Não consegui entender agora; tente em alguns minutos."
```
- [ ] Rodar `python -m pytest tests/test_gateway_contrato.py -v`: FALHA (import). Implementar. Rodar: PASSA.
- [ ] Commit: `F2: contrato do Gateway (papel, pedido, resposta, erros)`.

---

## Tarefa 2: Tabela de preços e cálculo de custo (sem preço no código)

**Arquivos:**
- Criar: `app/gateway/precos.py`, `app/gateway/precos.exemplo.json`
- Teste: `tests/test_gateway_precos.py`

**Interfaces:**
- `TabelaPrecos.de_dict(d) / de_arquivo(caminho)`: por modelo, `entrada_micro_usd_por_milhao: int` e `saida_micro_usd_por_milhao: int`, mais `conferido_em: date` e `fonte: str` (link da página oficial). Campo faltando ou negativo → `ValueError`.
- `custo_micro_usd(modelo, tokens_entrada, tokens_saida) -> int`: conta **inteira**, arredondando para cima (`-(-a // b)`). Modelo fora da tabela → `GatewayErro("sem_preco")`.
- `precos.exemplo.json`: **só a forma**, com valores `0` e a fonte "preencher com a página oficial de preços da Anthropic no dia". O Gateway **recusa** carregar uma tabela com preço `0` fora dos testes (`permitir_zero=False` por padrão).
- A tomada Claude Code (assinatura) também registra custo, calculado pela mesma tabela: é o **valor de referência** de quanto custaria pela API. Assim o painel do dono compara igual.

- [ ] **Testes que falham:** `test_custo_inteiro_arredonda_para_cima`, `test_modelo_sem_preco_recusa`, `test_tabela_com_zero_recusada_fora_dos_testes`, `test_tabela_sem_fonte_recusada`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F2: tabela de precos como parametro e custo em micro-dolares inteiros`.

---

## Tarefa 3: Livro de custo (a interface que a F1 liga no banco)

**Arquivos:**
- Criar: `app/gateway/livro.py`
- Teste: `tests/test_gateway_livro.py`

**Interfaces:**
- `class LivroDeCusto(Protocol)`:
  - `custo(op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd, *, papel: str | None = None) -> None` — **mesma assinatura** do `Registros.custo` da F1 (Tarefa 6), mais o `papel` opcional no fim.
  - `consumo_micro_usd(dono: str | None, desde: datetime, papeis: Collection[str] | None = None) -> int` — soma. `dono=None` = todos (para o alerta do dono).
  - `chamadas(dono: str, desde: datetime, papeis: Collection[str]) -> int` — contagem (para o teto diário).
- `LivroMemoria()`: implementação em memória, para os testes e para o modo PC.
- `LivroSobreRegistros(registros, consulta)`: adaptador para a F1. Grava por `registros.custo(...)`. Para somar, usa a função `consulta` que a F1 entregar (ver "Combinados com a F1"). Enquanto a F1 não tiver a soma, o adaptador **recusa** montar (`NotImplementedError` com a frase do pedido), em vez de somar errado.

- [ ] **Testes que falham:** `test_soma_por_dono_e_papel`, `test_soma_de_todos_para_o_alerta`, `test_contagem_do_dia`, `test_livro_memoria_cumpre_o_protocolo`, `test_registros_falso_da_f1_recebe_a_mesma_assinatura` (um falso com **exatamente** a assinatura do `Registros.custo` do plano da F1).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F2: livro de custo (protocolo, memoria e adaptador para a F1)`.

---

## Tarefa 4: Trava invisível do Secretário/Haiku + alerta ao dono

**Arquivos:**
- Criar: `app/gateway/trava.py`
- Teste: `tests/test_gateway_trava.py`

**Interfaces:**
- `TravaAbuso(livro, relogio, por_minuto: int, teto_dia: int)`: `conferir(dono)` levanta `GatewayErro("devagar")` (mais de `por_minuto` chamadas nos últimos 60 s, janela em memória, por dono) ou `GatewayErro("limite_do_dia")` (chamadas `secretario` do dia ≥ `teto_dia`, contadas pelo livro). As duas frases são a mesma para o usuário ("Não consegui entender agora; tente em alguns minutos."): ele nunca vê número.
- `AlertaDono(livro, relogio, limite_micro_usd: int, avisar: Callable[[str], None])`: depois de cada chamada `secretario`, soma o gasto do mês de **todos** os usuários com esse papel. Passou do limite → avisa o dono **uma vez** por mês (guarda o mês avisado). A frase leva o valor em dólares com 2 casas, calculado do inteiro.
- Os números (`por_minuto`, `teto_dia`, `limite_micro_usd`) **não têm padrão no código**: vêm do script da Tarefa 8, aprovados pelo dono. Sem eles, o Gateway não monta (`ValueError("falta o teto anti-abuso; rode o calcular_cota")`).

- [ ] **Testes que falham:** `test_trava_por_minuto`, `test_janela_de_um_minuto_anda` (relógio falso), `test_teto_diario`, `test_dono_diferente_nao_divide_trava`, `test_alerta_uma_vez_por_mes`, `test_alerta_volta_no_mes_seguinte`, `test_sem_numeros_nao_monta`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F2: trava anti-abuso do Secretario e alerta de gasto ao dono`.

---

## Tarefa 5: Cota mensal do Maestro e estimativa em %

**Arquivos:**
- Criar: `app/gateway/cota.py`
- Teste: `tests/test_gateway_cota.py`

**Interfaces:**
- `CotaMaestro(livro, relogio, cota_mensal_micro_usd: Callable[[str], int])`: a função devolve a cota do usuário (plano único hoje: o mesmo valor para todos; amanhã, por plano).
- `situacao(dono) -> SituacaoCota{usado_pct: int, restante_pct: int}`: só porcentagem inteira (o usuário nunca vê token nem dinheiro).
- `EstimativaMaestro(BaseModel)`: lista de `(papel, modelo, tokens_entrada, tokens_saida)` que a F6 monta a partir do plano.
- `estimar(dono, est) -> EstimativaCota{custo_pct: int, cabe: bool, restante_pct_depois: int}`: custo pela tabela de preços, convertido em % da cota **arredondando para cima** (nunca promete menos do que vai gastar). `cabe = usado + estimado ≤ cota`.
- `conferir_antes_de_chamar(dono)`: já usou 100% → `GatewayErro("cota_maestro")`. A frase oferece as duas saídas da Etapa 5: "Sua cota do mês acabou. Posso fazer uma versão mais simples ou esperar o próximo mês."
- Mês = mês do calendário no fuso `America/Sao_Paulo` (o mesmo do sistema). Virou o mês, a cota volta.

- [ ] **Testes que falham:** `test_estimativa_em_porcentagem_inteira_para_cima`, `test_nao_cabe_quando_passa`, `test_maestro_sem_cota_nao_chama`, `test_secretario_nao_gasta_cota_do_maestro`, `test_cota_volta_no_mes_seguinte`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F2: cota mensal do Maestro e estimativa em porcentagem`.

---

## Tarefa 6: Tomadas (Claude Code, API Anthropic, falsa) e o `Gateway.chamar`

**Arquivos:**
- Criar: `app/gateway/tomadas.py`, `app/gateway/gateway.py`
- Teste: `tests/test_gateway_tomadas.py`, `tests/test_gateway_chamar.py`

**Interfaces:**
- `class Tomada(Protocol)`: `nome`, `disponivel() -> bool`, `chamar(pedido: PedidoIA, modelo: str) -> RespostaBruta{texto, tokens_entrada, tokens_saida}`.
- `TomadaClaudeCode(cli: ClaudeCLI, pasta_temporaria: Path)`: usa o `ClaudeCLI.executar` atual (sem ferramentas, `salvar_sessao=False`, com `json_schema` quando vier). Tokens lidos de `bruto["usage"]`. **Imagem:** grava num arquivo temporário dentro de `pasta_temporaria/<op_id>/`, libera só a ferramenta `Read` naquela pasta e apaga o arquivo no fim (com `finally`). Erro de cota da assinatura (`ClaudeErro.cota`) → `GatewayErro("provedor_fora")`.
- `TomadaApiAnthropic(env, transporte=None, ligada: bool)`: chama a Messages API pela biblioteca padrão (transporte trocável nos testes). Imagem vai como bloco de imagem em base64. Lê `ANTHROPIC_API_KEY` do `env` **na hora**; faltou → `disponivel() == False`. HTTP 429/5xx/rede → `GatewayErro("provedor_fora")`. Tokens lidos do `usage` da resposta.
- `TomadaFalsa(respostas)`: para os testes das outras frentes (a F5 e a F6 usam esta).
- **Modelo por papel** (`modelos_por_papel: dict[Papel, str]`, parâmetro): o Gateway não tem nome de modelo escrito no código. Sugestão para o dono aprovar: `secretario → haiku`, `maestro_planejador → opus`, `maestro_executor → haiku`, `maestro_revisor → sonnet` (o revisor-qa do `AGENTES.md` já é Sonnet).
- **Escolha da tomada:** `dono == admin_id` e Claude Code disponível → Claude Code. Senão, API **se** ligada e disponível. Senão → `GatewayErro("sem_ia")` com a frase "A IA ainda não está liberada para a sua conta."
- `Gateway(tomadas, precos, livro, trava, alerta, cota, admin_id, modelos_por_papel, relogio)`:
  - `chamar(pedido)`: (1) papel `secretario` → `trava.conferir`; papel `maestro_*` → `cota.conferir_antes_de_chamar`; (2) escolhe a tomada; (3) chama; (4) calcula o custo pela tabela; (5) grava no livro **com o papel**; (6) papel `secretario` → `alerta.depois_de_chamar`; (7) devolve `RespostaIA`. Com `json_schema`, confere que o texto é JSON que passa no esquema; não passou → `GatewayErro("resposta_invalida")` (o custo **é** registrado: a chamada aconteceu).
  - `estimar_maestro(dono, est)` e `situacao_cota(dono)`: repassam para a `CotaMaestro` (Tarefa 5), para a F6 e a F3 usarem só o `Gateway`.
  - Falha da tomada também é registrada (tokens 0, sem custo inventado) para a Central mostrar a falha. Quem grava a atividade é quem chamou (F5/F6); o Gateway grava só o custo.

- [ ] **Testes que falham:**
```python
def test_admin_usa_claude_code(gw): assert gw.chamar(pedido(dono=ADMIN)).tomada == "claude_code"
def test_usuario_comum_nunca_usa_claude_code(gw_api_desligada):
    with pytest.raises(GatewayErro) as e: gw_api_desligada.chamar(pedido(dono=OUTRO))
    assert e.value.codigo == "sem_ia" and cli_falso.chamadas == 0
def test_usuario_comum_vai_para_a_api_quando_ligada(gw_api_ligada): ...
def test_api_desligada_nao_manda_nada(transporte_falso): ...          # 0 requisições
def test_imagem_some_da_pasta_temporaria_depois(tmp_path): ...        # mesmo com erro no meio
def test_imagem_vai_em_base64_na_api(transporte_falso): ...
def test_json_invalido_vira_resposta_invalida_e_registra_custo(gw): ...
def test_custo_registrado_com_papel(gw, livro): ...
def test_cota_do_claude_code_vira_provedor_fora(gw): ...
```
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F2: tomadas Claude Code e API (desligada) e Gateway.chamar`.

---

## Tarefa 7: Montagem pela configuração do ambiente (sem mexer no `config.py`)

**Arquivos:**
- Criar: `app/gateway/montar.py`, `app/gateway/gateway.exemplo.toml`
- Teste: `tests/test_gateway_montar.py`

**Interfaces:**
- `montar_gateway(arquivo_config: Path, env: Mapping[str, str], livro: LivroDeCusto, cli: ClaudeCLI | None, avisar_dono: Callable[[str], None], relogio) -> Gateway`.
- O arquivo (`gateway.toml`, fora do repositório; o exemplo entra) tem: `api_ligada`, `precos` (caminho do JSON), `modelos_por_papel`, `trava.por_minuto`, `trava.teto_dia`, `alerta.limite_micro_usd`, `cota.mensal_micro_usd`. O `admin_id` vem de `ORQUESTRIA_ADMIN_ID` no ambiente (mesma variável da F3).
- **Quem chama `montar_gateway`:** a F3 (servidor) e, para o PC, quem for ligar o Gateway no motor (F5/F6). A F2 só entrega a função.

- [ ] **Testes que falham:** `test_monta_com_o_exemplo_e_precos_de_teste`, `test_sem_admin_id_claude_code_fica_desligado` (nunca liga "para todo mundo"), `test_api_ligada_sem_chave_nao_quebra_mas_fica_indisponivel`, `test_nada_de_texto_nem_chave_no_registro` (chamada completa com `ANTHROPIC_API_KEY=sk-falsa` e prompt "SEGREDO"; procura as duas palavras em tudo que o livro e o log receberam).
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F2: montagem do Gateway pelo arquivo e pelo ambiente`.

---

## Tarefa 8: Script da cota (números só por script)

**Arquivos:**
- Criar: `app/gateway/calcular_cota.py` (roda com `python -m app.gateway.calcular_cota --entrada parametros.json`)
- Criar: `app/gateway/parametros_cota.exemplo.json`
- Teste: `tests/test_gateway_calcular_cota.py`

**Entradas (todas parâmetros, nenhuma de cabeça):** a tabela de preços (Tarefa 2), a contribuição por usuário em reais (R$ 5–10, decisão do dono), a cotação do dólar no dia (o dono informa), a fração da contribuição que pode ir para IA (o resto paga o Railway), o tamanho típico de cada tipo de trabalho do Maestro em tokens (relatório, planilha, site, código, pastas; medido nos trabalhos reais do `/maestro` atual pelo registro do Gateway, ou estimado pelo dono e marcado como estimativa), e o tamanho típico de uma chamada do Haiku.

**Saídas:** `cota.mensal_micro_usd` por usuário; quanto custa cada tipo de trabalho em % dessa cota; quantos trabalhos de cada tipo cabem no mês; `trava.por_minuto` e `trava.teto_dia` sugeridos; `alerta.limite_micro_usd` sugerido. Tudo impresso numa tabela em português **e** gravado em JSON pronto para colar no `gateway.toml`.

- [ ] **Testes que falham:** `test_conta_bate_com_calculo_manual` (números pequenos e redondos no teste), `test_recusa_preco_zero`, `test_recusa_parametro_faltando`, `test_saida_tem_todas_as_chaves_do_gateway_toml`.
- [ ] Rodar: FALHA. Implementar. Rodar: PASSA.
- [ ] Commit: `F2: script da cota com precos como parametro`.

---

## Tarefa 9: Prova ponta a ponta + documentação + resumo ao dono

**Arquivos:**
- Teste: `tests/test_prova_f2.py`
- Criar: `app/gateway/LEIA-ME.md` (o que é, como montar, como a F5/F6/F7 chamam, com exemplo)

- [ ] **Teste de prova** (tomadas falsas, livro em memória, relógio falso): admin chama `secretario` → vai pela Claude Code, custo registrado com papel → usuário B chama `secretario` com a API desligada → `sem_ia`, nada chamado → liga a API (falsa) → B é atendido pela API → B martela 1 minuto → `devagar` → gasto do mês passa do limite → 1 aviso ao dono → B estima um trabalho do Maestro → recebe % inteiro → gasta até 100% → próxima chamada `maestro_*` recusada com `cota_maestro` → vira o mês → volta.
- [ ] Rodar a suíte inteira e copiar o placar.
- [ ] Commit: `F2: prova ponta a ponta e documentacao`.
- [ ] Resumo ao dono, em português simples: o que o Gateway faz, o que **não** mudou (ninguém chama o Gateway ainda; isso é F5/F6/F7), os números que o dono precisa aprovar (saída do script), e os pedidos à F1 e à F3.

## Combinados com a F1 (Corpo, frente do dono)

- **Gravar custo:** a F2 usa o `Registros.custo(op_id, dono, espaco, provedor, modelo, tokens_entrada, tokens_saida, custo_micro_usd)` **com o mesmo nome e a mesma ordem**. `provedor` = nome da tomada (`"claude_code"`/`"api_anthropic"`).
- **Pedido 1 (papel):** acrescentar a coluna `papel text null` em `registro_custo` e o parâmetro `papel: str | None = None` (palavra-chave, no fim) em `Registros.custo`. Sem ela, não dá para separar o gasto do Maestro (tem cota) do gasto do Secretário (não tem). Alternativa, se a F1 preferir não mexer: a F2 escreve o papel dentro do `op_id` (`"REQ-…#maestro_executor"`), que é pior para consultar.
- **Pedido 2 (soma):** um jeito de somar o custo, que hoje o protocolo `Registros` não tem: `Registros.consumo_micro_usd(dono: str | None, desde: datetime, papeis: Collection[str] | None = None) -> int` e `Registros.chamadas(dono, desde, papeis) -> int`. No Supabase, uma função SQL `security definer` só para `service_role` (mesmo padrão do `pegar_proximo_pedido`).
- Até a junção da Leva 1, a F2 roda com o `LivroMemoria`. Se a F1 escolher outros nomes, quem ajusta é o adaptador `LivroSobreRegistros` (só ele), antes de juntar.

## Combinados com a F3, F5, F6 e F7

- **F3 (servidor):** monta o Gateway com `montar_gateway(...)`, passando o `Registros` da F1 (pelo adaptador) e um `avisar_dono` (push ou e-mail ao admin). Variáveis novas no Railway: `ANTHROPIC_API_KEY` (só quando o dono ligar a API) e o caminho do `gateway.toml`. O painel de administração (consumo por usuário em tokens e reais) lê o mesmo `registro_custo`.
- **F5 (Secretário):** chama `gateway.chamar(PedidoIA(papel="secretario", dono=…, espaco=…, op_id=request_id, texto=…, imagens=[Imagem(...)]))`. **Imagem: sim**, pelas duas tomadas (foto de receita e de boleto). Erro → `GatewayErro.frase` já está pronta para o usuário. Nos testes, `TomadaFalsa`.
- **F6 (Maestro):** usa `papel="maestro_planejador" | "maestro_executor" | "maestro_revisor"`, chama `gateway.estimar_maestro(dono, EstimativaMaestro(...))` antes de mostrar o plano e trata `GatewayErro("cota_maestro")` no meio do trabalho.
- **F7 (Integrações):** resumo de e-mail com `papel="secretario"`; o texto do e-mail vai dentro do bloco de dado de terceiros que a própria F7 monta.

## Pendências que esta frente não resolve

- Valores reais da cota, do teto e do alerta → o dono aprova a saída do script (pendência 3 do Plano Mestre).
- Se o admin (dono) também tem cota do Maestro na assinatura dele → decisão do dono. Proposta: **sim**, a mesma de todos, para testar a experiência real; o dono pode desligar com `cota.admin_sem_cota = true`.
- Outros provedores (OpenAI, DeepSeek…) → a estrutura de tomadas já permite; fora desta frente.
- Ligar os agentes de hoje no Gateway → F5 (Secretário/Haiku) e F6 (Maestro).
