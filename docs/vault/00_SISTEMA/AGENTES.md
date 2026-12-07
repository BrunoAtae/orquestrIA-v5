---
id: sistema-agentes
tipo: sistema
status: ativo
atualizado: 2026-11-29
origem: "v3"
tags: [agentes]
---

# Agentes e hierarquia

Abra quando for delegar. Voltar ao [Nível 0](CLAUDE.md).

## Quem é quem
| Papel | O que é | Faz | Não faz |
|---|---|---|---|
| **Maestro** | Opus, sessão principal | Interpreta, consulta memória, planeja, delega, revisa, registra decisões | Não ignora permissões. Não declara nada concluído sem evidência |
| **Secretário** | Python (sem IA) | Recebe do Telegram, valida usuário, cria `request_id`, valida a ação que o modelo devolveu, aplica permissões, controla fila e estados, integra Agenda e Gmail, grava estado | Não entende texto livre sozinho. Quem traduz o texto em ação é o modelo (Haiku ou Sonnet via `claude -p`); o Python só confere e executa |
| **Haiku auxiliar** | Haiku, só quando delegado | Organiza tarefas e checklists, relatório curto, aponta dado ou prazo faltando | Não muda objetivo, não inventa data, não diz "feito" sem evidência |
| **Claude Code local** | `claude -p` no PC | Trabalho técnico e de arquivos nos diretórios autorizados | Sem bypass de permissões |
| **Especialistas das empresas** | Sonnet, preservados da v2 | Conhecimento específico de Empresa A e Empresa B | Não chamam outro especialista |

Regra de ouro: nenhum agente eleva as próprias permissões, nem inventa prazo, resultado ou evidência. A IA interpreta; o Python confere permissão, estado e evidência.

## Especialistas das empresas (46 arquivos, copiados da v2)
Os arquivos ficam em `OrquestrIA-v3/.claude/agents/` e leem de `06_CONHECIMENTO/EMPRESA/`. Limpeza de 25/11/2026: o contrato vem de [08_TEMPLATES/contrato](../08_TEMPLATES/contrato.md); arquivos de escritório e revisão final ficam com o Maestro; o trabalho braçal vai para 3 operários Haiku copiados da v2 (`operario-pesquisa`, `operario-dados`, `operario-documentos`). Equipe genérica completa: seção abaixo.

- **Empresa A** (chefe `chefe-empresa-a`, Opus + 15 especialistas Sonnet): empresa-a-dados (dono dos números), empresa-a-fiscal, empresa-a-caixa, empresa-a-margem, empresa-a-auditoria, empresa-a-comercial, empresa-a-trade, empresa-a-mercado, empresa-a-logistica, empresa-a-devolucoes, empresa-a-sanitario, empresa-a-trabalhista, empresa-a-societario, empresa-a-advogado-diabo, empresa-a-tradutor.
- **Empresa B** (chefe `chefe-empresa-b`, Opus + 29 especialistas Sonnet): empresa-b-dados-kpis (dono dos números), empresa-b-estrategia, empresa-b-financas, empresa-b-precificacao, empresa-b-fiscal-juridico, empresa-b-marca, empresa-b-design-impressao, empresa-b-curadoria-kit, empresa-b-embalagem, empresa-b-foto-vitrine, empresa-b-compras, empresa-b-estoque-pcp, empresa-b-qualidade, empresa-b-logistica, empresa-b-atendimento, empresa-b-mercadolivre, empresa-b-shopee, empresa-b-tiktokshop, empresa-b-site-whatsapp, empresa-b-b2b, empresa-b-conteudo, empresa-b-copy, empresa-b-sazonal, empresa-b-trafego, empresa-b-crm, empresa-b-concorrencia, empresa-b-tendencias, empresa-b-advogado-diabo, empresa-b-alinhador.

Uso: com 1 especialista óbvio, o Maestro o chama direto. Com 2 ou mais, ou em N2/N3, o chefe conduz.

## Equipe genérica enxuta (aprovada em 29/11/2026: 12 viraram 7)
A v2 tinha 12 agentes genéricos e duas camadas de Opus (chefe e revisor). O usuário aprovou a equipe enxuta (P-12). Os arquivos estão em `OrquestrIA-v3/.claude/agents/`.

| Agente | Modelo | Faz | Substitui na v2 |
|---|---|---|---|
| `analista-sonnet` | Sonnet | Resolve sozinho o que cabe numa leitura, inclusive a pesquisa que embasa decisão | `analista-sonnet` e a pesquisa em Sonnet |
| `construtor-sonnet` | Sonnet | Dono dos números e da entrega (dados, documentos, sites). Números por script. Comanda até 5 Haiku | `contramestre-dados`, `contramestre-entregas`, `contramestre-site` |
| `lotes-sonnet` | Sonnet | Desenha o lote e roda as ondas de Haiku. A fila e a recuperação do pedido são do Python | `contramestre-lotes` + `despachante-lotes` |
| `revisor-qa` | Sonnet; Opus só em N3 ou custo do erro alto | Revisão independente, com evidência | `revisor-qa` (era Opus sempre) |
| `operario-pesquisa`, `operario-documentos` | Haiku | Uma tarefa atômica de pesquisa ou de texto. São o "Haiku auxiliar" do documento | `operario-pesquisa`, `operario-documentos` e o `secretario` Haiku |
| `operario-dados` | Haiku | Uma tarefa atômica de dados ou código | `operario-dados` + `operario-codigo` |

**Por que os operários mantiveram o nome:** a proposta previa `haiku-auxiliar` e `haiku-script`, mas 42 especialistas das empresas já chamam `operario-*`. Trocar o nome quebraria esses 42 arquivos; a função é a mesma.

**O que saiu:** os 4 contramestres, o despachante, o `operario-codigo` e o `secretario` Haiku. O nome `secretario` passa a ser o Python. "Contramestre" e "despachante" deixam de existir.

**Chefes:** `chefe-vitale` e `chefe-brisa` seguem em Opus (sem mudança; decisão de 29/11/2026). O limite de 3 níveis de subagente continua.

**Python dos agentes:** `C:/Users/SeuUsuario/.orquestria/venv/Scripts/python.exe` (a `.venv` citada antes não existia; corrigido em 29/11/2026).

## Regras ao delegar
- Briefing curto, apontando para arquivos. Contrato com critério de aceite verificável.
- O Haiku só recebe tarefa mecânica e conferível. Julgamento é do Sonnet.
- O retorno de cada agente é curto: Sonnet genérico ou especialista até 15 linhas, Haiku até 5.
- Os agentes embutidos `Explore`, `general-purpose` e `claude` ficam bloqueados (rodariam em Opus).
