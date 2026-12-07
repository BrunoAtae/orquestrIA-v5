---
id: player-pc-design
tipo: design
status: aguardando-aprovacao
atualizado: 2026-12-05
relacionados: [Área de trabalho](../../../APP/lib/visual/area_trabalho.dart)
---

# Player do Spotify no app do PC (caminho A)

## Para quê
O Alex quer trocar e pausar a música **ao vivo** sem digitar no chat, vendo **o que está tocando agora**, com o
menor atraso possível. Só no **PC**: no celular ele usa o app do Spotify (o controle já fica fixo na notificação).

## Metas
- Cartão "Tocando agora" na coluna da direita da área de trabalho, **abaixo de "Agentes em Atividade"**.
- Mostra "Música" e "Artista" (lidos do título da janela do Spotify do PC) e o estado: tocando, pausado, Spotify
  fechado.
- Três botões: **anterior ⏮, pausar/tocar ⏯, próxima ⏭**. Resposta na hora (tecla de mídia do Windows).
- Nome atualiza em ~1 s depois da troca.

## Fora (não-metas)
- Player no celular; capa, barra de progresso e volume (precisariam da API do Spotify: caminho B, fica para depois).
- Escolher música pelo cartão (isso continua no chat: "toca X").

## Anti-metas (seria falha mesmo funcionando)
- Atraso perceptível ao apertar um botão (passar pela fila de pedidos do motor).
- Cartão mostrando música inventada ou velha como se fosse a atual.
- Perguntar ao motor sem parar com o app minimizado (gasto à toa).

## Abordagens consideradas
- **A, escolhida:** título da janela do Spotify + teclas de mídia, pela porta local. Instantâneo, grátis, sem
  internet. Limite: só o Spotify deste PC; sem capa nem progresso.
- **B:** API do Spotify pelo servidor da nuvem. Igual em todo aparelho, com capa; ~1 a 2 s de atraso e login da
  nuvem no app do PC. Fica para depois se fizer falta.
- **C:** A + B juntos. Mais trabalho; descartado agora.

## Como (decisões)
- **Porta do motor** (`SECRETARIO_ENGINE/app/api/porta.py`), com a mesma senha das outras rotas:
  - `GET /spotify/agora` → `{"estado": "tocando"|"parado"|"fechado"|"desconhecido", "musica": str, "artista": str}`.
    Usa `titulos_do_spotify()` / `classificar_titulos()` já existentes; "Artista - Música" é separado no primeiro
    " - ". Só lê; não grava nada.
  - `POST /spotify/tecla` com `{"tecla": "play_pause"|"proxima"|"anterior"}` → aperta a tecla de mídia
    (`apertar_tecla_midia`) e devolve o `agora` lido logo depois.
  - **Chamada minha:** a tecla é apertada **direto pela porta**, sem virar pedido para o motor. Motivo: pela fila o
    botão levaria segundos (anti-meta), e a tecla de mídia é inofensiva e desfazível (é o mesmo que o teclado do PC
    faz). As outras rotas que mudam algo continuam virando pedido.
- **App** (`APP/lib/porta.dart` e `APP/lib/visual/area_trabalho.dart`):
  - Interface nova e separada `FontePlayer` (`agoraNoSpotify()`, `apertarTecla(String)`), que só a `PortaDoMotor`
    implementa: os falsos dos testes e a fonte da nuvem não mudam, e o cartão só aparece quando a fonte é um
    `FontePlayer`.
  - Cartão `_CartaoPlayer` no visual dos outros cartões da direita (`_Cartao`, `_TituloCartao`).
  - Pergunta a cada **1 s** enquanto o cartão está na tela e o app não está minimizado; para quando sai da tela.
  - Ao apertar, mostra o novo estado na hora com o que a rota devolveu.
  - Pausado: mostra a última música lida com "pausado". Fechado: "Spotify fechado" e botões apagados.
    Porta fora do ar: "Player indisponível", sem número nem nome inventado.

## Fica com quem construir
- Visual fino do cartão (ícones, tamanhos), seguindo a paleta de `APP/lib/visual/paleta.dart`.
- Testes: rotas da porta com teclado e janelas falsos; cartão com `FontePlayer` falso (estado, botões, sem porta).
