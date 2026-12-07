# Ícone do Secretário v3 na bandeja do Windows (Jarvis, parte 4, 26/11/2026; pendência P-25).
# Verde = motor ligado (sinal de vida há menos de 3 min). Vermelho = parado ou travado.
# Menu: ver a saúde (diagnóstico), abrir a pasta de registros, ligar, parar e fechar o ícone.
# Só usa o próprio Windows (Windows Forms): nada é baixado. Só lê o system_status.json; quem escreve é o Python.
# Ligar sozinho ao entrar no Windows: bandeja.ps1 -Instalar   |   tirar: bandeja.ps1 -Remover
# Segunda instalação (PLANTA, seção 14): -Nome SecretarioCasa -Config C:\...\config.toml (o mesmo -Nome da tarefa).
param([switch]$Instalar, [switch]$Remover, [string]$Nome = "SecretarioV3", [string]$Config = "")

$ErrorActionPreference = "Stop"
$atalho = Join-Path ([Environment]::GetFolderPath("Startup")) "$Nome-Bandeja.cmd"
if ($Config) { $Config = (Resolve-Path $Config).Path }
if ($Instalar) {
    $extra = " -Nome ""$Nome""" + $(if ($Config) { " -Config ""$Config""" } else { "" })
    "@start """" powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File ""$PSCommandPath""$extra" |
        Set-Content -Path $atalho -Encoding ascii
    Write-Output "Instalado: o ícone liga sozinho ao entrar no Windows ($atalho)."
    exit 0
}
if ($Remover) {
    Remove-Item -LiteralPath $atalho -ErrorAction SilentlyContinue
    Write-Output "Removido: o ícone não liga mais sozinho."
    exit 0
}

$criado = $false
$trava = New-Object System.Threading.Mutex($true, "$($Nome)Bandeja", [ref]$criado)
if (-not $criado) { exit 0 }  # já tem um ícone aberto

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$motor = Join-Path $PSScriptRoot "..\SECRETARIO_ENGINE"
$py = Join-Path $env:USERPROFILE ".orquestria\venv\Scripts\python.exe"
$opcao = if ($Config) { @("--config", $Config) } else { @() }
# os caminhos vêm da configuração desta instalação (main.py caminhos), nunca escritos aqui
$caminhos = (& $py (Join-Path $motor "main.py") @opcao caminhos | Out-String) | ConvertFrom-Json
$status = $caminhos.status
$logs = $caminhos.logs
$rotulo = if ($Nome -eq "SecretarioV3") { "Secretário v3" } else { $Nome }

function Novo-Icone([System.Drawing.Color]$cor) {
    $bmp = New-Object System.Drawing.Bitmap 16, 16
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = "AntiAlias"
    $g.Clear([System.Drawing.Color]::Transparent)
    $g.FillEllipse((New-Object System.Drawing.SolidBrush $cor), 1, 1, 14, 14)
    $g.DrawEllipse((New-Object System.Drawing.Pen ([System.Drawing.Color]::White), 1), 1, 1, 13, 13)
    $g.Dispose()
    return [System.Drawing.Icon]::FromHandle($bmp.GetHicon())
}
$verde = Novo-Icone ([System.Drawing.Color]::FromArgb(40, 167, 69))
$vermelho = Novo-Icone ([System.Drawing.Color]::FromArgb(220, 53, 69))

$icone = New-Object System.Windows.Forms.NotifyIcon
$icone.Icon = $vermelho
$icone.Text = $rotulo
$icone.Visible = $true

function Ler-Estado {
    try {
        $d = Get-Content -LiteralPath $status -Raw -Encoding UTF8 | ConvertFrom-Json
        $batida = [datetimeoffset]::Parse($d.motor.batida)
        $idade = ([datetimeoffset]::Now - $batida).TotalMinutes
        $ligado = ($idade -lt 3) -and (-not $d.motor.desligado_em)
        return @{ Ligado = $ligado; Texto = ("$rotulo`: " + $(if ($ligado) { "ligado" } else { "PARADO" })) }
    } catch {
        return @{ Ligado = $false; Texto = "$rotulo`: sem notícia do motor" }
    }
}

function Atualizar {
    $e = Ler-Estado
    $icone.Icon = $(if ($e.Ligado) { $verde } else { $vermelho })
    $icone.Text = $e.Texto.Substring(0, [Math]::Min(63, $e.Texto.Length))
}

function Rodar-Motor([string]$comando) {
    $env:PYTHONIOENCODING = "utf-8"
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $saida = & $py (Join-Path $motor "main.py") @opcao $comando 2>&1 | Out-String
    return $saida.Trim()
}

$menu = New-Object System.Windows.Forms.ContextMenuStrip
$itemSaude = $menu.Items.Add("Ver a saúde (diagnóstico)")
$itemSaude.add_Click({
    $txt = Rodar-Motor "diagnostico"
    [System.Windows.Forms.MessageBox]::Show($txt, "$rotulo — saúde") | Out-Null
})
$itemLogs = $menu.Items.Add("Abrir a pasta de registros")
$itemLogs.add_Click({ Start-Process explorer.exe $logs })
[void]$menu.Items.Add("-")
$itemLigar = $menu.Items.Add("Ligar o Secretário")
$itemLigar.add_Click({
    schtasks /Run /TN $Nome | Out-Null
    $icone.ShowBalloonTip(3000, $rotulo, "Ligando... o ícone fica verde em até 1 minuto.", "Info")
})
$itemParar = $menu.Items.Add("Parar o Secretário")
$itemParar.add_Click({
    $r = [System.Windows.Forms.MessageBox]::Show("Parar o Secretário? Ele para de responder no Telegram até você ligar de novo.",
        $rotulo, "YesNo", "Question")
    if ($r -eq "Yes") { Rodar-Motor "parar" | Out-Null }
})
[void]$menu.Items.Add("-")
$itemSair = $menu.Items.Add("Fechar este ícone (o Secretário continua)")
$itemSair.add_Click({ $icone.Visible = $false; [System.Windows.Forms.Application]::Exit() })
$icone.ContextMenuStrip = $menu
$icone.add_DoubleClick({ $itemSaude.PerformClick() })

$relogio = New-Object System.Windows.Forms.Timer
$relogio.Interval = 30000
$relogio.add_Tick({ Atualizar })
$relogio.Start()
Atualizar

[System.Windows.Forms.Application]::Run()
$icone.Dispose()
$trava.ReleaseMutex()
