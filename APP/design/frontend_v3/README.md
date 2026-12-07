# OrquestrIA v3 — Frontend demonstrativo

Este pacote contém uma primeira implementação navegável do frontend, baseada na direção visual aprovada.

## Executar
1. Extraia o ZIP.
2. Abra `index.html` em um navegador moderno.
3. Para desenvolvimento local, também pode servir a pasta com qualquer servidor estático.

## O que já funciona nesta prévia
- Navegação entre Início, Conversas, Tarefas, Kanban, Calendário e Memória.
- Barra lateral esquerda compacta.
- Faixa contextual superior com atalhos e indicadores.
- Painel direito com tarefas marcáveis, check-in de humor, eventos e status ilustrativo dos agentes.
- Composer de conversa com respostas explicitamente demonstrativas.
- Criação local de tarefas e tema claro/escuro.
- Layout responsivo para desktop, tablet e celular.

## Importante: integração ainda não realizada
Os dados são locais/demonstrativos. Esta versão NÃO:
- chama o motor Python;
- envia mensagens ao Claude ou a qualquer modelo;
- lê/escreve no Vault;
- cria eventos reais no Google Calendar;
- executa ações, altera permissões ou aprova operações.

## Diretriz obrigatória para integração
A interface deve consumir uma API/ponte explícita do Secretário Python. O frontend não define níveis P0/P1/P2, não executa ferramentas diretamente e não declara uma tarefa como concluída sem o estado/evidência retornados pelo backend.

## Arquivos
- `index.html`: estrutura e páginas.
- `styles.css`: identidade visual, layout e responsividade.
- `app.js`: interações demonstrativas e estado local.

Próxima etapa: adaptar componentes e rotas à estrutura real de `APP/`, após inspeção do código atual e definição dos endpoints/contratos de integração.

## Como este protótipo entra no app de verdade (adicionado em 04/12/2026)
- O `.exe` e o `.apk` do OrquestrIA são feitos em **Flutter** (`APP/lib/`). Este HTML **não roda dentro do app**: ele é a
  **referência visual aprovada** para a nova cara do app (meta "deixar o app bonito").
- A imagem de direção visual (gerada por IA) ficou fora do repositório público, porque trazia o nome real do dono; `index.html` é a prévia navegável (abra no navegador, sem servidor).
- A tradução para Flutter deve reaproveitar as telas que já existem e já falam com o motor:
  Início (`inicio.dart`), Conversa (`conversa.dart`), Kanban (`kanban.dart`), Humor (`humor.dart`),
  Metas (`metas.dart`) e Personalizar (`personalizar.dart`). Muda o visual; os dados continuam vindo do motor.
- Cores e fontes do protótipo (para virar o tema do Flutter): fundo `#070d1d`, painel `#0d1830`, azul `#398cff`,
  violeta `#9b65ff`, verde-água `#31d4b2`, amarelo `#ffc65b`, coral `#ff788b`; títulos em Space Grotesk, texto em DM Sans.
