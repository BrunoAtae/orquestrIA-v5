---
titulo: Etapa 9 — PC como mãos locais
status: fechada
data: 2026-12-04
projeto: OrquestrIA v3 → plataforma multiusuário
relacionados: [Etapa 8](08_APP.md), [Etapa 1](01_INFRAESTRUTURA.md), [Índice](00_INDICE.md)
---

# Etapa 9 — PC como mãos locais

"Mãos locais" = coisas que só o computador do usuário consegue fazer: abrir programas, limpar e organizar pastas, executar a parte local de um trabalho do Maestro (ex.: organizar um diretório de pastas).

## Decisão final

- **O próprio app Windows (`.exe`) é as mãos locais.** A nuvem manda o pedido; o app executa naquele PC e devolve o resultado.
- **Construído para todos desde já:** todo PC é cadastrado e pertence a **um** usuário (o código atual já tem tabela de aparelhos — `SECRETARIO_ENGINE/nuvem/005_dispositivos.sql` — candidata a reaproveitar).
- **Chave geral no painel de administração:** "Mãos locais para todos os usuários" — **desligada**. Só o dono liga.
- **Hoje:** só o PC do dono está habilitado.
- **Futuro:** com a chave geral ligada, cada usuário ainda precisa ativar, no próprio app Windows, o botão **"permitir que o OrquestrIA use este PC"**. Funciona só com os dois ligados.

## Segurança fixa
- Cada usuário **só comanda o próprio PC**. Nunca o de outra pessoa.
- Ações perigosas (apagar, mover muitos arquivos, instalar) **sempre pedem OK**.
- Apagar = mandar para a **Lixeira**, nunca apagar de vez (já é assim no código atual).
- Pastas protegidas e limite de quantidade por pedido (já existem no código atual; preservar).
- Toda ação local vai para a Central de Atividades e para a auditoria.
- Se o PC estiver desligado, o pedido espera na fila e o usuário é avisado.

## Pendências desta etapa
- [ ] Listar quais ações locais atuais (`app/modulos/pc.py`, `aplicativos.py`, `limpeza.py`, `jogos.py`, `workers/spotify_tela.py`…) migram para o app Windows.
