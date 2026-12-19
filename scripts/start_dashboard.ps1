# Opens the dashboard in the browser. Its server ends by itself after the last tab is closed.

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $project '.venv\Scripts\pythonw.exe'
$script = Join-Path $project 'run.py'

if (-not (Test-Path $pythonw)) {
    Write-Host "Cannot open the dashboard: .venv was not found in $project." -ForegroundColor Red
    Write-Host 'Create it first, see "Getting started" in README.md.'
    exit 1
}
Start-Process -FilePath $pythonw -ArgumentList "`"$script`" --dashboard" -WorkingDirectory $project
Write-Host 'The dashboard opens in your browser in a few seconds.'
exit 0
