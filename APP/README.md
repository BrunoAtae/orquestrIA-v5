# App do OrquestrIA

App de PC (Windows) e, a partir da Fase 3, de celular (Android), feito em Flutter.
Conversa com o motor pela porta local (`main.py porta`, `http://127.0.0.1:8766`).
Roteiro e motivos: `ROTEIRO_APP.md` e P-56 no Vault.

**Situação (Fase 1, 02/12/2026):** kanban com as tarefas de `/tarefas` (atualiza a cada 30 s). O cartão se move
arrastando com o mouse ou pelo menu ⋮ ("Mover para..."); "Em espera" pergunta o motivo. Cada movimento vira um pedido
para o motor (`POST /tarefas/{id}/mover`): o cartão já aparece no lugar novo girando e, se o motor recusar, volta com
a frase dele. De "Feito" para "Em espera" não vale (primeiro volte para "A fazer").

**Fase 2 (02/12/2026):** aba **Humor** (barra na lateral; embaixo, se a janela for estreita). Escolhe de 1 a 5,
escreve uma frase se quiser e toca em "Registrar": vira pedido para o motor (`POST /humor`), o mesmo caderno do
`/humor` do Telegram. Mostra as médias de 7 e 30 dias e os registros recentes (`GET /humor`).

Aba **Metas**: cartões com barra de progresso e prazo ("faltam N dias"). "Nova meta" pede o nome, o alvo (número e
unidade, ou "feita ou não") e o prazo (dia/mês/ano). O "+" soma (número negativo corrige), o menu ⋮ conclui ou
arquiva e "Reabrir" desfaz. Tudo vira pedido para o motor (`/metas`), o mesmo caderno do `/meta` do Telegram.

**Personalizar** (sempre a última da barra): cor (6 opções), tema (igual ao Windows, claro ou escuro) e quais blocos
aparecem e em que ordem (pelo menos um fica). Vale na hora e fica só neste aparelho, em
`<casa>/.orquestria/app/preferencias.json` (o motor não participa; arquivo torto = padrão).

**Nova cara do app (04/12/2026):** a direção visual aprovada está em `design/frontend_v3/` (uma prévia em HTML
que abre no navegador). É referência para o visual do Flutter; não roda dentro do app.

**Área de trabalho (visual novo, 04/12/2026):** com a janela a partir de 1000 px (abaixo de 1400 px ela fica mais compacta), o app abre
como na imagem: barra de ícones à esquerda, faixa do topo (Agenda, Tarefas, Projetos, Humor), o painel do Maestro com o
robô e a caixa de conversa, e na direita Minhas Tarefas, Meu Humor, Próximos Eventos e Agentes. Código em `lib/visual/`.
Tudo vem da porta do motor: "Agenda/Próximos Eventos" são as tarefas a fazer com hora marcada; "Projetos" são as metas
ativas; o círculo da tarefa pede ao motor para movê-la para "Feito"; a caixa do Maestro manda pela aba Conversa.
Com a janela menor (e no celular), continua o layout de sempre.

## Comandos (dentro desta pasta)
```
flutter analyze                    confere o código
flutter test                       testes
flutter run -d windows             abre o app em modo de desenvolvimento
flutter build windows --release    gera build/windows/x64/runner/Release/orquestria_app.exe
```

Flutter fica em `C:/Users/SeuUsuario/dev/flutter` (fora do Drive). Trabalhe numa cópia fora da Área de Trabalho
(`git worktree`): a pasta `build/` tem centenas de MB e a Área de Trabalho é sincronizada pelo Drive.
