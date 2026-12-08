param(
    [string]$UserId = ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
)
$ErrorActionPreference = 'Stop'
$nexusRoot = Split-Path $PSScriptRoot -Parent
$nexusExe = (Resolve-Path -LiteralPath (Join-Path $nexusRoot 'dist\NexusView\NexusView.exe')).Path
$nexusTaskName = 'NexusView-Logon-' + $UserId
$nexusResultPath = Join-Path $nexusRoot 'runtime\startup-registration.json'
try {
    $nexusAction = New-ScheduledTaskAction -Execute $nexusExe -Argument '--tray' -WorkingDirectory $nexusRoot
    $nexusTrigger = New-ScheduledTaskTrigger -AtLogOn -User $UserId
    $nexusPrincipal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Highest
    $nexusSettings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
    $nexusTask = Register-ScheduledTask -TaskName $nexusTaskName -Action $nexusAction -Trigger $nexusTrigger -Principal $nexusPrincipal -Settings $nexusSettings -Description 'Start Nexus View in the system tray when this user logs on.' -Force
    @{
        registered = $true
        tray = ($nexusTask.Actions.Arguments -eq '--tray')
        elevated = ([string]$nexusTask.Principal.RunLevel -in @('Highest','1'))
        enabled = $nexusTask.Settings.Enabled
    } | ConvertTo-Json | Set-Content -LiteralPath $nexusResultPath -Encoding UTF8
} catch {
    @{ registered = $false; error = $_.Exception.Message } | ConvertTo-Json | Set-Content -LiteralPath $nexusResultPath -Encoding UTF8
    exit 1
}
