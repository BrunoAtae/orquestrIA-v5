# Início automático do Secretário v3 (Fase 7): tarefa "SecretarioV3" no Agendador do Windows.
#   Instalar:  powershell -ExecutionPolicy Bypass -File scripts\inicio_automatico.ps1 -Instalar
#   Remover:   powershell -ExecutionPolicy Bypass -File scripts\inicio_automatico.ps1 -Remover
#   Ver:       powershell -ExecutionPolicy Bypass -File scripts\inicio_automatico.ps1
# Segunda instalação (PLANTA, seção 14): -Nome SecretarioCasa -Config C:\...\config.toml (tarefa e config próprios).
# Liga ao entrar no Windows (1 min depois, para a rede e o Drive subirem), sem janela (pythonw),
# pelo supervisor (religa o motor se cair). Não precisa de administrador. Não mexe na tarefa da v2.
param([switch]$Instalar, [switch]$Remover, [string]$Nome = "SecretarioV3", [string]$Config = "")

$Py = "C:\Users\SeuUsuario\.orquestria\venv\Scripts\pythonw.exe"
$Motor = (Resolve-Path (Join-Path $PSScriptRoot "..\SECRETARIO_ENGINE")).Path

if ($Remover) {
    Unregister-ScheduledTask -TaskName $Nome -Confirm:$false -ErrorAction SilentlyContinue
    Write-Output "Tarefa $Nome removida (se existia). O motor em execução continua até: main.py parar"
    exit 0
}
if ($Instalar) {
    if (-not (Test-Path $Py)) { Write-Output "Não achei $Py"; exit 1 }
    if ($Config -and -not (Test-Path $Config)) { Write-Output "Não achei o config $Config"; exit 1 }
    $argumento = if ($Config) { "main.py --config `"$((Resolve-Path $Config).Path)`" supervisor" } else { "main.py supervisor" }
    $acao = New-ScheduledTaskAction -Execute $Py -Argument $argumento -WorkingDirectory $Motor
    $gatilho = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
    $gatilho.Delay = "PT1M"
    $ajustes = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    $quem = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $Nome -Action $acao -Trigger $gatilho -Settings $ajustes -Principal $quem `
        -Description "$Nome`: supervisor do motor (OrquestrIA v3, Fase 7)" -Force -ErrorAction Stop | Out-Null
    Write-Output "Tarefa $Nome instalada: liga 1 min depois de entrar no Windows."
    exit 0
}
$t = Get-ScheduledTask -TaskName $Nome -ErrorAction SilentlyContinue
if ($t) { Write-Output "Tarefa $Nome existe. Estado: $($t.State)." } else { Write-Output "Tarefa $Nome não existe." }
