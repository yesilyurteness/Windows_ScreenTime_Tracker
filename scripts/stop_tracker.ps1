# Stops the tracker and saves the open interval. It starts again at the next sign-in.

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    Write-Host "Cannot stop the tracker: .venv was not found in $project." -ForegroundColor Red
    exit 1
}
& $python (Join-Path $project 'run.py') --stop
exit $LASTEXITCODE
