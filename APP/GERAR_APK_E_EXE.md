---
id: gerar-apk-e-exe
tipo: guia
status: ativo
atualizado: 2026-12-05
relacionados: [Plano F4](../planning/frentes/F4_APP.md)
---

# Como gerar o app (Android `.apk` e Windows `.exe`)

Rode tudo de dentro da pasta `APP` (ou `client`, depois da Leva 0), **fora da Área de Trabalho** se o Drive sincronizar a pasta `build/` (ver `README.md`).

## 1. Conferir antes
```
flutter pub get
flutter analyze
flutter test
```
Só siga se os três terminarem sem erro.

## 2. Modo nuvem ou modo de hoje
- **Modo de hoje** (porta local no PC, caixa da nuvem no celular): gere sem `ORQUESTRIA_API`, como sempre.
- **Modo nuvem** (API do servidor da F3): os três valores ficam em `nuvem.json` (`ORQUESTRIA_API`, `SUPABASE_URL` e `SUPABASE_CHAVE_PUBLICA`, a **pública**; nunca a secreta) e entram com `--dart-define-from-file=nuvem.json`.
- **Para ver as telas sem servidor:** `--dart-define=ORQUESTRIA_API=simulada`.

## 3. Android (`.apk`)
```
flutter build apk --release --dart-define-from-file=nuvem.json
```
O arquivo fica em `build/app/outputs/flutter-apk/app-release.apk`. Passe para o celular e instale (o Android pede para permitir "instalar apps desconhecidos").

**Chave de assinatura:** guarde o arquivo `.jks` e as senhas **fora do Git** e com cópia em lugar seguro. Se perder, não dá para atualizar o app já instalado (só desinstalando).

## 4. Windows (`.exe`): use o script, sempre

**Jeito certo (05/12/2026):** na cópia do repositório **fora do Drive e da Área de Trabalho**
(ex.: `C:\Users\<voce>\dev\orquestria-app`), dê dois cliques em `scripts\gerar_app_windows.bat`
(ou rode `powershell -ExecutionPolicy Bypass -File scripts\gerar_app_windows.ps1`).

Antes da primeira vez: copie `nuvem.exemplo.json` para `nuvem.json` (nesta pasta `APP`) e preencha os 3 campos:
`ORQUESTRIA_API` (endereço do servidor), `SUPABASE_URL` e `SUPABASE_CHAVE_PUBLICA` (a **pública**). O `nuvem.json`
não vai para o Git.

O script, em ordem, para no primeiro erro dizendo o que fazer:
1. recusa montar no Drive ou na Área de Trabalho (lá o `.exe` sai antigo ou quebrado);
2. `git pull` (só avanço simples; nunca apaga mudança sua);
3. confere o `nuvem.json` (inclusive se você colou a chave secreta por engano);
4. `flutter pub get`, `flutter analyze` e `flutter test` (`-Rapido` pula só os testes);
5. monta o `.exe` com a versão, o código (commit) e a hora da montagem;
6. copia para a **pasta fixa** `%USERPROFILE%\OrquestrIA-App` e grava `VERSAO.txt` lá;
7. aponta o atalho **"OrquestrIA (PC)"** da Área de Trabalho para essa pasta fixa;
8. gera `build\OrquestrIA-windows-vX.Y.Z.zip` para anexar na Release do GitHub.

**Como saber qual versão está aberta:** no topo do app, embaixo do título, aparece
`v1.0.0 · a1b2c3d · 05/12 14:32` (versão · código · hora da montagem). Se aparecer `· teste`, o app foi montado sem
o script; se aparecer `+local`, foi montado com mudanças que ainda não estavam salvas no Git.

Montar à mão (só se o script não servir):
```
flutter build windows --release --dart-define-from-file=nuvem.json
```
A pasta pronta fica em `build/windows/x64/runner/Release/`. Compacte a pasta inteira em `.zip` (o `.exe` precisa dos arquivos ao lado dele).

Na primeira vez, o Windows mostra **"O Windows protegeu o computador"** (o app não tem certificado pago). Clique em **Mais informações → Executar assim mesmo**.

## 5. Publicar a versão nova (o app avisa sozinho)
1. Suba o número em `pubspec.yaml` (`version: 1.0.1+2`) **e** em `lib/v1/entrada_v1.dart` (`versaoDoApp = '1.0.1'`). Um teste confere que os dois batem.
2. No GitHub: **Releases → Draft a new release**, tag `v1.0.1`, anexe o `.apk` e o `.zip`.
3. O app (modo nuvem) consulta a última Release uma vez por dia e mostra "Versão nova disponível" com o link.

Tudo que vai por `--dart-define` pode ser lido de dentro do app: **só** a URL e a chave pública.
