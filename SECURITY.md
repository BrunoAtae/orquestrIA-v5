# Política de segurança

*English summary: please do not report vulnerabilities in public issues. Use GitHub's private vulnerability
reporting (Security tab → "Report a vulnerability"). This is a closed portfolio project: fixes are best effort.*

## Versões cobertas
O OrquestrIA é um projeto de portfólio encerrado em dezembro de 2026. Só o branch `main` é considerado; não há
versões publicadas com suporte.

| Versão | Suporte |
|---|---|
| `main` | correções de segurança no melhor esforço |
| qualquer outra | sem suporte |

## Como relatar uma vulnerabilidade
**Não abra issue pública** com detalhes de uma falha.

1. Use o relato privado do GitHub: aba **Security** → **Report a vulnerability**.
2. Se essa opção não aparecer, abra uma issue **sem detalhes técnicos**, só pedindo um canal privado de contato.

Inclua, se puder: o que é afetado (arquivo, rota da API, migração SQL), como reproduzir, o impacto esperado e uma
sugestão de correção.

## O que esperar
- Confirmação de recebimento em até 14 dias, no melhor esforço.
- Como o projeto está encerrado, a correção pode não acontecer; nesse caso, o problema fica registrado como
  limitação conhecida.
- Crédito a quem relatou, se a pessoa quiser.

## Escopo
Dentro do escopo: o código deste repositório (motor Python, API FastAPI, migrações SQL, app Flutter, Dockerfile e
workflows).

Fora do escopo: os serviços de terceiros (Supabase, Railway, Google, Spotify, Anthropic) e qualquer instalação
operada por outra pessoa a partir deste código.

## Segredos
Este repositório não guarda chaves, tokens nem dados de usuários; o gitleaks roda limpo nos arquivos e no
histórico. Se você encontrar algo que pareça um segredo real, relate pelo canal privado acima.
