param([Parameter(Mandatory=$true)][string]$UserId)
$ErrorActionPreference='Stop'
$nexusRoot=(Resolve-Path -LiteralPath (Split-Path $PSScriptRoot -Parent)).Path
function Assert-NexusPath([string]$Path) {
    $full=[IO.Path]::GetFullPath($Path)
    if (!$full.StartsWith($nexusRoot+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Path outside Nexus workspace.' }
    return $full
}
$nexusSource=Assert-NexusPath (Join-Path $nexusRoot 'runtime\game-release\NexusView')
$nexusDestination=Assert-NexusPath (Join-Path $nexusRoot 'dist\NexusView')
$nexusBackup=Assert-NexusPath (Join-Path $nexusRoot ('runtime\NexusView-backup-'+[Guid]::NewGuid().ToString('N')))
$nexusFailed=Assert-NexusPath (Join-Path $nexusRoot ('runtime\NexusView-failed-'+[Guid]::NewGuid().ToString('N')))
$nexusReport=Join-Path $nexusRoot 'runtime\gaming-install.json'
$nexusTaskName='NexusView-Logon-'+$UserId
$nexusOldMoved=$false;$nexusNewMoved=$false
@{success=$null;phase='installing'} | ConvertTo-Json | Set-Content -LiteralPath $nexusReport -Encoding UTF8
function Stop-NexusOwned {
    foreach ($process in (Get-Process NexusView,cloudflared -ErrorAction SilentlyContinue)) {
        try {
            if ($process.Path -and $process.Path.StartsWith($nexusDestination+'\',[StringComparison]::OrdinalIgnoreCase)) {
                Stop-Process -Id $process.Id -Force
                try { $null=$process.WaitForExit(5000) } catch {}
            }
        } catch { if (Get-Process -Id $process.Id -ErrorAction SilentlyContinue) { throw } }
    }
}
function Start-NexusOwned([switch]$Validation) {
    $task=Get-ScheduledTask -TaskName $nexusTaskName -ErrorAction SilentlyContinue
    if ($task) {
        $info=Get-ScheduledTaskInfo -TaskName $nexusTaskName
        @{last_result=$info.LastTaskResult;action_matches=($task.Actions.Execute -eq (Join-Path $nexusDestination 'NexusView.exe'))} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $nexusRoot 'runtime\startup-task-diagnostic.json') -Encoding UTF8
        $action=New-ScheduledTaskAction -Execute (Join-Path $nexusDestination 'NexusView.exe') -Argument '--tray' -WorkingDirectory $nexusRoot
        Set-ScheduledTask -TaskName $nexusTaskName -Action $action | Out-Null
    }
    if ([Security.Principal.WindowsIdentity]::GetCurrent().User.Value -eq $UserId) {
        $nexusStartupArgs=@('--tray')
        if ($Validation) { $nexusStartupArgs+= '--no-tunnel' }
        $process=Start-Process -FilePath (Join-Path $nexusDestination 'NexusView.exe') -ArgumentList $nexusStartupArgs -WorkingDirectory $nexusRoot -WindowStyle Hidden -PassThru
        Set-Content -LiteralPath (Join-Path $nexusRoot 'runtime\host.pid') -Value $process.Id
    } elseif ($task) { Start-ScheduledTask -TaskName $nexusTaskName }
    else { throw 'User logon task unavailable.' }
}
function Wait-NexusReady {
    for ($i=0;$i -lt 30;$i++) {
        $response=$null
        try {
            $request=[Net.HttpWebRequest]::Create('http://127.0.0.1:8080/game.js')
            $request.Proxy=$null;$request.Timeout=2000;$request.ReadWriteTimeout=2000
            $response=$request.GetResponse()
            if ([int]$response.StatusCode -eq 200) { return $true }
        } catch {} finally { if ($response) { $response.Close() } }
        Start-Sleep -Milliseconds 500
    }
    return $false
}
try {
    $exe=Get-Item -LiteralPath (Join-Path $nexusSource 'NexusView.exe')
    if ($exe.VersionInfo.FileVersion -ne '0.5.0.0') { throw 'Unexpected staged executable version.' }
    $staged=(Get-FileHash -LiteralPath (Join-Path $nexusSource '_internal\web\game.js')).Hash
    $source=(Get-FileHash -LiteralPath (Join-Path $nexusRoot 'web\game.js')).Hash
    if ($staged -ne $source) { throw 'Staged client does not match validated source.' }
    Stop-NexusOwned
    Move-Item -LiteralPath $nexusDestination -Destination $nexusBackup
    $nexusOldMoved=$true
    Move-Item -LiteralPath $nexusSource -Destination $nexusDestination
    $nexusNewMoved=$true
    Start-NexusOwned -Validation
    if (!(Wait-NexusReady)) { throw 'Updated host did not become ready.' }
    Stop-NexusOwned
    Start-NexusOwned
    if (!(Wait-NexusReady)) { throw 'Production host did not become ready.' }
    @{success=$true;version='0.5.0';backup=$nexusBackup} | ConvertTo-Json | Set-Content -LiteralPath $nexusReport -Encoding UTF8
} catch {
    $reason=$_.Exception.Message
    $restored=$false
    if ($nexusOldMoved) {
        try {
            if ($nexusNewMoved) { Stop-NexusOwned;Move-Item -LiteralPath $nexusDestination -Destination $nexusFailed }
            Move-Item -LiteralPath $nexusBackup -Destination $nexusDestination
            Start-NexusOwned;$restored=$true
        } catch {}
    }
    @{success=$false;error=$reason;restored=$restored} | ConvertTo-Json | Set-Content -LiteralPath $nexusReport -Encoding UTF8
    exit 1
}
