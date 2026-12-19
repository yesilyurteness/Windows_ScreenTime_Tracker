# Stops the tracker and removes its Task Scheduler task. Recorded data is kept.

$ErrorActionPreference = 'Stop'
$taskName = 'ScreenTimeTracker'

& (Join-Path $PSScriptRoot 'stop_tracker.ps1')
if ($LASTEXITCODE -ne 0) {
    Write-Host 'The tracker may still be running until you sign out. Removing the task anyway.' -ForegroundColor Yellow
}

if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Host 'Autostart removed.'
} else {
    Write-Host 'Autostart was not installed.'
}

$data = Join-Path $env:LOCALAPPDATA 'ScreenTimeTracker'
Write-Host ''
Write-Host 'Your recorded data and the logs were NOT deleted. Unless you changed config.yaml, they are in:'
Write-Host "  $data"
Write-Host 'To delete them permanently:'
Write-Host "  Remove-Item -Recurse `"$data`""
exit 0
