# OrquestrIA - gera o app do Windows (.exe) SEMPRE do mesmo jeito e no MESMO lugar.
#
# O que faz, em ordem (para no primeiro erro, com a frase do que fazer):
#   1. Confere a pasta: não monta dentro do Google Drive nem da Área de Trabalho (lá o build sai quebrado);
#      rodado lá, monta sozinho pela cópia certa (%USERPROFILE%\dev\orquestria-app).
#   2. Atualiza o código (só avanço simples; nunca apaga mudança sua). Funciona também na pasta "solta" (worktree).
#   3. Escolhe o modo: PC (padrão; o visual novo, falando com o motor deste PC) ou nuvem (-Modo nuvem; as abas do
#      servidor, que exige APP\nuvem.json com o endereço do servidor e a chave PÚBLICA do Supabase).
#   4. flutter pub get, flutter analyze e flutter test (com -Rapido, pula só os testes).
#   5. Monta o .exe com a versão, o código (commit) e a hora da montagem, que aparecem no app.
#   6. Copia para a pasta fixa  %USERPROFILE%\OrquestrIA-App  e grava VERSAO.txt.
#   7. Atualiza o atalho "OrquestrIA (PC)" da Área de Trabalho para essa pasta fixa.
#   8. Gera o .zip para anexar numa Release do GitHub (APP\build\OrquestrIA-windows-vX.Y.Z.zip).
#
# Uso (no PowerShell, dentro da cópia do repositório fora do Drive, ex.: C:\Users\<voce>\dev\orquestria-app):
#   powershell -ExecutionPolicy Bypass -File scripts\gerar_app_windows.ps1
#   ... -Modo nuvem      monta o modo nuvem (abas do servidor) em vez do visual do PC
#   ... -Rapido          pula o flutter test (o analyze continua)
#   ... -SemAtualizar    não atualiza o código
#   ... -Destino D:\Apps\OrquestrIA   outra pasta fixa
# Ou dê dois cliques em scripts\gerar_app_windows.bat.

[CmdletBinding()]
param(
    [ValidateSet('pc', 'nuvem')]
    [string]$Modo = 'pc',
    [switch]$Rapido,
    [switch]$SemAtualizar,
    [string]$Destino = (Join-Path $env:USERPROFILE 'OrquestrIA-App')
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

function Passo([string]$texto) { Write-Host ""; Write-Host "==> $texto" -ForegroundColor Cyan }
function Ok([string]$texto) { Write-Host "    OK: $texto" -ForegroundColor Green }
function Aviso([string]$texto) { Write-Host "    ATENÇÃO: $texto" -ForegroundColor Yellow }
function Parar([string]$texto) {
    Write-Host ""
    Write-Host "PAREI: $texto" -ForegroundColor Red
    Write-Host "Nada foi trocado na pasta $Destino." -ForegroundColor Red
    exit 1
}
function Rodar([string]$exe, [string[]]$argumentos, [string]$seFalhar) {
    & $exe @argumentos
    if ($LASTEXITCODE -ne 0) { Parar $seFalhar }
}

$raiz = Split-Path -Parent $PSScriptRoot
$app = Join-Path $raiz 'APP'
if (-not (Test-Path (Join-Path $app 'pubspec.yaml'))) { Parar "não achei APP\pubspec.yaml perto deste script ($raiz)." }

# ---- 1. pasta certa ------------------------------------------------------------------------------------------------
Passo "1/8 Conferindo a pasta"
$desktop = [Environment]::GetFolderPath('Desktop')
function PastaRuim([string]$p) {
    return ($p -match '(?i)Meu Drive|My Drive|Google Drive|GoogleDrive') -or
           ($desktop -and $p.StartsWith($desktop, [System.StringComparison]::OrdinalIgnoreCase))
}
if (PastaRuim $raiz) {
    # Rodou na cópia do Drive/Área de Trabalho (lá a pasta build\ é sincronizada e o .exe sai antigo ou quebrado).
    # Em vez de parar, monta pela cópia certa, fora do Drive, se ela existir (05/12/2026).
    $certa = Join-Path $env:USERPROFILE 'dev\orquestria-app'
    if ((PastaRuim $certa) -or -not (Test-Path (Join-Path $certa 'APP\pubspec.yaml'))) {
        Parar ("esta cópia fica no Drive ou na Área de Trabalho ($raiz) e não achei a cópia certa em $certa. " +
               "Peça ao Claude para criar a cópia fora do Drive.")
    }
    Aviso "esta é a cópia da Área de Trabalho/Drive; vou montar pela cópia certa: $certa"
    $cfgAqui = Join-Path $app 'nuvem.json'
    $cfgLa = Join-Path $certa 'APP\nuvem.json'
    if ((Test-Path $cfgAqui) -and -not (Test-Path $cfgLa)) {
        Copy-Item $cfgAqui $cfgLa
        Ok "levei o APP\nuvem.json desta cópia para a cópia certa"
    }
    $raiz = $certa
    $app = Join-Path $raiz 'APP'
}
Ok $raiz

# ---- 2. código atualizado ------------------------------------------------------------------------------------------
Passo "2/8 Atualizando o código"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Parar "o Git não está instalado (git-scm.com)." }
Push-Location $raiz
try {
    # Arquivos que o próprio Flutter reescreve a cada montagem (pub get). Não são mudança sua: voltam ao do Git
    # antes de atualizar (senão o pull trava, como em 05/12/2026) e não contam como '+local' no rótulo.
    $gerados = @('APP/pubspec.lock', 'APP/windows/flutter/generated_plugin_registrant.cc',
                 'APP/windows/flutter/generated_plugin_registrant.h', 'APP/windows/flutter/generated_plugins.cmake')
    $ramo = (git rev-parse --abbrev-ref HEAD).Trim()
    $solta = ($ramo -eq 'HEAD')  # pasta "solta" (worktree): o main está aberto em outra pasta
    if (-not $solta -and $ramo -ne 'main') { Aviso "você está no ramo '$ramo', não no 'main'. O app vai sair desse ramo." }
    if ($SemAtualizar) {
        Aviso "pulei a atualização do código (-SemAtualizar)."
    } else {
        $mudados = @(git diff --name-only -- $gerados)
        if ($mudados.Count -gt 0) {
            git checkout -- $mudados
            Ok "arquivos gerados pelo Flutter voltaram ao do Git (ele os refaz na montagem)"
        }
        if ($solta) {
            # não dá para abrir o main aqui; busca o main e avança esta pasta até ele (só avanço simples)
            git fetch origin main
            if ($LASTEXITCODE -ne 0) { Parar "não consegui buscar o código novo (internet?)." }
            git merge --ff-only FETCH_HEAD
        } else {
            git pull --ff-only
        }
        if ($LASTEXITCODE -ne 0) {
            Parar "o código não conseguiu avançar sozinho (há mudança local ou o ramo divergiu). Nada foi apagado. Peça ajuda ao Claude."
        }
    }
    $commit = (git rev-parse --short HEAD).Trim()
    $sujo = [bool](git status --porcelain --untracked-files=no | Where-Object { $gerados -notcontains $_.Substring(3) })
    if ($sujo) {
        $commit = "$commit+local"
        Aviso "há arquivos mudados e não salvos no Git; o rótulo vai mostrar '+local'."
    }
} finally { Pop-Location }
Ok "código $commit"

# ---- 3. configuração da nuvem --------------------------------------------------------------------------------------
# Modo PC (padrão, 05/12/2026): o visual novo (área de trabalho), que fala com o motor deste PC. Não usa a nuvem.
# Modo nuvem: as abas do servidor (Railway). Só ele precisa do APP\nuvem.json.
$servidor = '(modo PC: o motor deste computador)'
$definesModo = @()
if ($Modo -eq 'pc') {
    Passo "3/8 Modo PC (visual novo; para o modo nuvem: -Modo nuvem)"
    Ok "não precisa do APP\nuvem.json"
} else {
Passo "3/8 Modo nuvem: conferindo APP\nuvem.json"
$cfgArq = Join-Path $app 'nuvem.json'
if (-not (Test-Path $cfgArq)) {
    Parar "falta APP\nuvem.json. Copie APP\nuvem.exemplo.json para APP\nuvem.json e preencha os 3 campos."
}
try { $cfg = Get-Content $cfgArq -Raw -Encoding UTF8 | ConvertFrom-Json } catch { Parar "APP\nuvem.json não é um JSON válido." }
foreach ($campo in 'ORQUESTRIA_API', 'SUPABASE_URL', 'SUPABASE_CHAVE_PUBLICA') {
    $valor = [string]$cfg.$campo
    if (-not $valor -or $valor -match 'SEU-') { Parar "preencha $campo em APP\nuvem.json (está vazio ou com o exemplo)." }
}
if (-not ([string]$cfg.ORQUESTRIA_API).StartsWith('https://')) { Parar "ORQUESTRIA_API precisa começar com https://." }
if (([string]$cfg.SUPABASE_CHAVE_PUBLICA) -match 'service_role|sb_secret') {
    Parar "SUPABASE_CHAVE_PUBLICA parece a chave SECRETA. No app vai só a chave pública (sb_publishable_...)."
}
Ok "servidor $($cfg.ORQUESTRIA_API)"
$servidor = [string]$cfg.ORQUESTRIA_API
$definesModo = @('--dart-define-from-file=nuvem.json')
}

# ---- 4. Flutter: dependências, análise e testes --------------------------------------------------------------------
Passo "4/8 Conferindo o app (Flutter)"
$flutter = (Get-Command flutter -ErrorAction SilentlyContinue).Source
if (-not $flutter) {
    $padrao = Join-Path $env:USERPROFILE 'dev\flutter\bin\flutter.bat'
    if (Test-Path $padrao) { $flutter = $padrao } else { Parar "não achei o Flutter (nem no PATH, nem em $padrao)." }
}
$versao = ((Select-String -Path (Join-Path $app 'pubspec.yaml') -Pattern '^version:\s*([0-9]+\.[0-9]+\.[0-9]+)').Matches[0].Groups[1].Value)
if (-not $versao) { Parar "não achei a versão em APP\pubspec.yaml." }
Push-Location $app
try {
    Rodar $flutter @('pub', 'get') "o flutter pub get falhou (internet?)."
    Rodar $flutter @('analyze') "o flutter analyze achou problema no código. O .exe não foi gerado."
    if ($Rapido) { Aviso "pulei o flutter test (-Rapido)." }
    else { Rodar $flutter @('test') "algum teste do app falhou. O .exe não foi gerado." }
} finally { Pop-Location }
Ok "versão $versao"

# ---- 5. montar o .exe ----------------------------------------------------------------------------------------------
Passo "5/8 Montando o .exe (demora alguns minutos)"
$quando = Get-Date -Format 'dd/MM HH:mm'
Push-Location $app
try {
    Rodar $flutter (@('build', 'windows', '--release') + $definesModo +
                    @("--dart-define=VERSAO_COMMIT=$commit", "--dart-define=VERSAO_DATA=$quando")) "a montagem do .exe falhou."
} finally { Pop-Location }
$saida = Join-Path $app 'build\windows\x64\runner\Release'
$exeNome = 'orquestria_app.exe'
if (-not (Test-Path (Join-Path $saida $exeNome))) { Parar "a montagem terminou, mas não achei $exeNome em $saida." }
Ok $saida

# ---- 6. copiar para a pasta fixa -----------------------------------------------------------------------------------
Passo "6/8 Copiando para $Destino"
$destinoCheio = [System.IO.Path]::GetFullPath($Destino)
$aberto = Get-Process -Name 'orquestria_app' -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($destinoCheio, [System.StringComparison]::OrdinalIgnoreCase) }
if ($aberto) { Parar "o OrquestrIA está aberto. Feche o app e rode este script de novo." }
New-Item -ItemType Directory -Force -Path $destinoCheio | Out-Null
# /MIR deixa a pasta igual à montagem nova (tira arquivo velho que sobrou); só mexe dentro de $Destino
robocopy $saida $destinoCheio /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Parar "a cópia para $destinoCheio falhou (robocopy código $LASTEXITCODE)." }
$rotulo = "v$versao · $commit · $quando"
@(
    "OrquestrIA (app do Windows)"
    "Versão:   $versao"
    "Código:   $commit"
    "Montado:  $(Get-Date -Format 'dd/MM/yyyy HH:mm')"
    "Modo:     $Modo"
    "Servidor: $servidor"
    "Origem:   $raiz"
    "No app aparece: $rotulo"
) | Set-Content -Path (Join-Path $destinoCheio 'VERSAO.txt') -Encoding UTF8
Ok "$destinoCheio\$exeNome"

# ---- 7. atalho da Área de Trabalho ---------------------------------------------------------------------------------
Passo "7/8 Atualizando o atalho da Área de Trabalho"
if ($desktop) {
    $atalho = Join-Path $desktop 'OrquestrIA (PC).lnk'
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut($atalho)
    $lnk.TargetPath = Join-Path $destinoCheio $exeNome
    $lnk.WorkingDirectory = $destinoCheio
    $lnk.IconLocation = (Join-Path $destinoCheio $exeNome) + ',0'
    $lnk.Description = "OrquestrIA $rotulo"
    $lnk.Save()
    Ok $atalho
} else {
    Aviso "não achei a Área de Trabalho; o atalho não foi mexido."
}

# ---- 8. .zip para a Release do GitHub ------------------------------------------------------------------------------
Passo "8/8 Gerando o .zip para a Release"
$zip = Join-Path $app "build\OrquestrIA-windows-v$versao.zip"
if (Test-Path $zip) { [System.IO.File]::Delete($zip) }
Compress-Archive -Path (Join-Path $saida '*') -DestinationPath $zip
Ok $zip

Write-Host ""
$onde = if ($Modo -eq 'pc') { 'no canto de baixo, à direita' } else { 'embaixo do título' }
Write-Host "PRONTO. Abra pelo atalho 'OrquestrIA (PC)'. No app, $onde, deve aparecer:" -ForegroundColor Green
Write-Host "    $rotulo" -ForegroundColor Green
Write-Host "Se aparecer outra coisa, você abriu um .exe antigo." -ForegroundColor Green
