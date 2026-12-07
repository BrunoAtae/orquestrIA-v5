---
titulo: F4 App — Ações locais que migram para o app Windows
status: proposta para o dono decidir (pendência 9 do Plano Mestre)
data: 2026-12-04
relacionados: [Plano da F4](F4_APP.md), [Mãos locais](../09_MAOS_LOCAIS.md)
---

# Ações locais: o que migra para o app Windows

Hoje o app Windows (modo nuvem) só sabe **`abrir_pasta`** e **`abrir_programa`** (este, só programas que o usuário cadastrar no próprio app). O resto fica como está no motor do PC até o dono decidir.

| Ação atual | Onde está | Proposta | Motivo |
|---|---|---|---|
| Abrir programa | `app/modulos/aplicativos.py` | **Migra** (já feito: `abrir_programa`, lista fechada) | Seguro e só do próprio PC |
| Abrir pasta | `app/modulos/pc.py` | **Migra** (já feito: `abrir_pasta`) | Seguro |
| Limpar pastas (mandar para a Lixeira) | `app/modulos/limpeza.py` | **Migra depois**, com Lixeira, pastas protegidas, limite e OK pedido no servidor antes | Apagar pede OK (regra 8) |
| Organizar diretório (Maestro, parte `pc`) | F6 → `criar_trabalho_pc` | **Migra depois** junto com a limpeza | Mover muitos arquivos pede OK |
| Jogos (abrir) | `app/modulos/jogos.py` | **Migra** como `abrir_programa` (o usuário cadastra) | É abrir programa |
| Spotify pela tela | `app/workers/spotify_tela.py` | **Aposenta**: vira integração pela API oficial (F7) | Etapa 10 |
| Mãos do Windows com o Claude (`/pc`) | `app/modulos/pc.py` + `app/maos/` | **Fica no PC do dono** por ora | Usa a assinatura do dono; não é para outros usuários |
