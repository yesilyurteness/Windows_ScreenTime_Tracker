# Starts the tracker in the background through its Task Scheduler task.

$ErrorActionPreference = 'Stop'
$taskName = 'ScreenTimeTracker'
$project = Split-Path -Parent $PSScriptRoot

if (-not (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue)) {
    Write-Host 'Autostart is not installed. Run scripts\install_autostart.ps1 first.' -ForegroundColor Red
    exit 1
}
Start-ScheduledTask -TaskName $taskName
Write-Host 'Start requested. Status after 5 seconds:'
Start-Sleep -Seconds 5
& (Join-Path $project '.venv\Scripts\python.exe') (Join-Path $project 'run.py') --status
exit $LASTEXITCODE
