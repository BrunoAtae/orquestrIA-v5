---
id: gateway-leia-me
tipo: guia
status: ativo
atualizado: 2026-12-04
frente: F2
relacionados: [Plano F2](../../../planning/frentes/F2_GATEWAY.md), [Etapa 6](../../../planning/06_GATEWAY_E_CUSTO.md)
---

# Gateway de IA (F2)

A **única porta** por onde o sistema fala com a IA. Ninguém chama o Claude direto: o Secretário (F5), o Maestro (F6) e o resumo de e-mail (F7) chamam o Gateway.

## O que ele faz
- **Escolhe a tomada:** o admin (`ORQUESTRIA_ADMIN_ID`) usa a **assinatura** (Claude Code). Os outros usuários usam a **API** paga, que nasce **desligada**. API desligada: o usuário comum recebe "A IA ainda não está liberada para a sua conta". A assinatura **nunca** atende outra pessoa.
- **Conta o custo** de cada chamada em micro-dólares inteiros, pela tabela de preços oficial que o dono copia no dia. Modelo sem preço: a chamada não sai.
- **Cota mensal só do Maestro** (`maestro_planejador`, `maestro_executor`, `maestro_revisor`). O usuário vê só **porcentagem**. Esgotou: "Sua cota do mês acabou. Posso fazer uma versão mais simples ou esperar o próximo mês."
- **Secretário sem cota**, com uma **trava invisível** (por minuto e por dia, por usuário). Toda tentativa conta na janela do minuto, mesmo a recusada (é proteção contra robô). A frase é a mesma da F5: "Não consegui entender agora; tente em alguns minutos."
- **Alerta ao dono**, uma vez por mês, quando o gasto do Secretário de todos os usuários passa do limite.
- **Nunca** anota nem loga o texto do pedido ou da resposta, nem a chave da API.

## Como as outras frentes chamam
```python
from app.gateway import Gateway, GatewayErro, Imagem, PedidoIA, EstimativaMaestro

try:
    r = gateway.chamar(PedidoIA(papel="secretario", dono=dono, espaco=espaco, op_id=request_id,
                                texto="...", imagens=[Imagem(tipo_mime="image/jpeg", dados=foto)],
                                json_schema=ESQUEMA))  # json_schema e imagens são opcionais
    r.texto  # a resposta; r.tomada, r.modelo, r.tokens_entrada, r.tokens_saida, r.custo_micro_usd
except GatewayErro as e:
    e.codigo  # devagar, limite_do_dia, cota_maestro, sem_ia, sem_preco, provedor_fora, resposta_invalida
    e.frase   # já pronta para o usuário, em português

# Maestro (F6): antes de mostrar o plano
est = gateway.estimar_maestro(dono, EstimativaMaestro(itens=[
    {"papel": "maestro_planejador", "tokens_entrada": 20000, "tokens_saida": 4000}]))
est.custo_pct, est.cabe  # "deve usar ~N% da sua cota"
```
Nos testes, use `TomadaFalsa` (respostas em ordem) e `LivroMemoria`.

## Como montar (F3 no servidor; F5/F6 no PC)
```python
from app.gateway import montar_gateway, LivroSobreRegistros
gateway = montar_gateway("gateway.toml", os.environ, livro=LivroSobreRegistros(registros_da_f1),
                         cli=ClaudeCLI(), avisar_dono=avisar_admin, relogio=relogio)
```
- `gateway.toml`: copiar de `gateway.exemplo.toml` (fora do repositório) e preencher.
- `precos.json`: copiar a forma de `precos.exemplo.json` e os preços da página oficial no dia.
- Ambiente: `ORQUESTRIA_ADMIN_ID` (uuid do dono) e, só se `api_ligada = true`, `ANTHROPIC_API_KEY`.

## Os números (cota, trava, alerta) saem do script
```
python -m app.gateway.calcular_cota --entrada parametros_cota.json --saida numeros.json
```
Forma dos parâmetros em `parametros_cota.exemplo.json`. O script imprime uma tabela (quanto custa cada tipo de trabalho do Maestro em % da cota e quantos cabem no mês) e o trecho pronto para colar no `gateway.toml`. Com zeros, o Gateway recusa montar.

## Arquivos
| Arquivo | O quê |
|---|---|
| `contrato.py` | `PedidoIA`, `RespostaIA`, `Imagem`, `GatewayErro` e as frases |
| `precos.py` | tabela de preços e custo inteiro (arredonda para cima) |
| `livro.py` | onde o custo é anotado e somado; `LivroSobreRegistros` liga no `Registros` da F1 |
| `trava.py` | trava anti-abuso e alerta ao dono |
| `cota.py` | cota mensal do Maestro e estimativa em % |
| `tomadas.py` | Claude Code, API Anthropic e falsa |
| `gateway.py` | `Gateway.chamar`, `estimar_maestro`, `situacao_cota` |
| `montar.py` | `montar_gateway` pelo `gateway.toml` e pelo ambiente |
| `calcular_cota.py` | o script dos números |
