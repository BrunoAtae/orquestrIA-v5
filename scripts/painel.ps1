# Painel do Maestro (etapa 4, 27/11/2026): abre o painel local, só de leitura, numa janela do Edge.
# 1) Liga o servidor do painel (main.py painel), se ainda não estiver ligado. Ele escuta só em 127.0.0.1.
# 2) Lê a senha da sessão (~/.orquestria/painel/senha; muda a cada vez que o painel liga).
# 3) Abre o Edge em modo aplicativo (janela própria, sem barra de endereço).
# O painel só mostra. Aprovar e negar continuam no Telegram.
# Atalho na Área de Trabalho: painel.ps1 -Instalar   |   tirar: painel.ps1 -Remover
# Segunda instalação (PLANTA, seção 14): -Config C:\...\config.toml -Atalho "Painel da Casa" (porta e senha vêm do config).
param([switch]$Instalar, [switch]$Remover, [int]$Porta = 0, [string]$Config = "", [string]$Atalho = "Painel do Maestro")

$ErrorActionPreference = "Stop"
$atalho = Join-Path ([Environment]::GetFolderPath("Desktop")) "$Atalho.lnk"
if ($Config) { $Config = (Resolve-Path $Config).Path }
if ($Instalar) {
    $ws = New-Object -ComObject WScript.Shell
    $lnk = $ws.CreateShortcut($atalho)
    $lnk.TargetPath = "powershell.exe"
    $lnk.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`"" +
        $(if ($Config) { " -Config `"$Config`"" } else { "" })
    $lnk.WorkingDirectory = $PSScriptRoot
    $edgeIcone = Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"
    if (Test-Path $edgeIcone) { $lnk.IconLocation = "$edgeIcone,0" }
    $lnk.Description = "Painel do Maestro (só leitura)"
    $lnk.Save()
    Write-Output "Atalho criado na Área de Trabalho: $atalho"
    exit 0
}
if ($Remover) {
    Remove-Item -LiteralPath $atalho -ErrorAction SilentlyContinue
    Write-Output "Atalho removido."
    exit 0
}

function Test-Painel([int]$p) {
    $c = New-Object System.Net.Sockets.TcpClient
    try { $c.Connect("127.0.0.1", $p); return $true } catch { return $false } finally { $c.Dispose() }
}

$motor = Join-Path $PSScriptRoot "..\SECRETARIO_ENGINE"
$pyw = Join-Path $env:USERPROFILE ".orquestria\venv\Scripts\pythonw.exe"
$py = Join-Path $env:USERPROFILE ".orquestria\venv\Scripts\python.exe"
$opcao = if ($Config) { @("--config", $Config) } else { @() }
# porta e pasta privada vêm da configuração desta instalação (main.py caminhos)
$caminhos = (& $py (Join-Path $motor "main.py") @opcao caminhos | Out-String) | ConvertFrom-Json
if ($Porta -eq 0) { $Porta = [int]$caminhos.painel_porta }
$senhaArq = Join-Path $caminhos.pasta_privada "painel\senha"

if (-not (Test-Painel $Porta)) {
    $argumentos = @("main.py") + $(if ($Config) { @("--config", "`"$Config`"") } else { @() }) + @("painel", "--porta", "$Porta")
    Start-Process -FilePath $pyw -ArgumentList $argumentos -WorkingDirectory $motor -WindowStyle Hidden
    for ($i = 0; $i -lt 40 -and -not (Test-Painel $Porta); $i++) { Start-Sleep -Milliseconds 250 }
    if (-not (Test-Painel $Porta)) {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show("O painel não ligou na porta $Porta. Rode 'python main.py painel' para ver o erro.", "Painel do Maestro") | Out-Null
        exit 1
    }
}
$senha = (Get-Content -LiteralPath $senhaArq -Raw -Encoding ascii).Trim()
$url = "http://127.0.0.1:$Porta/#t=$senha"

$edge = @((Join-Path ${env:ProgramFiles(x86)} "Microsoft\Edge\Application\msedge.exe"),
          (Join-Path $env:ProgramFiles "Microsoft\Edge\Application\msedge.exe")) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($edge) {
    Start-Process -FilePath $edge -ArgumentList @("--app=$url", "--window-size=1100,860")
} else {
    Start-Process $url  # sem Edge: abre no navegador padrão
}
