<#
Registers the tracker in Task Scheduler, so that it starts when you sign in.
No administrator rights are needed. Run it again to update an existing task.
  -StartNow  Also start the tracker now.
#>
param([switch]$StartNow)

$ErrorActionPreference = 'Stop'
$taskName = 'ScreenTimeTracker'
$project = Split-Path -Parent $PSScriptRoot
$script = Join-Path $project 'run.py'
$python = Join-Path $project '.venv\Scripts\python.exe'
$pythonw = Join-Path $project '.venv\Scripts\pythonw.exe'

if (-not ((Test-Path $python) -and (Test-Path $pythonw))) {
    Write-Host "Not installed: .venv was not found in $project." -ForegroundColor Red
    Write-Host 'Create it first, see "Getting started" in README.md.'
    exit 1
}
& $python $script --status | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Not installed: the tracker does not work in this .venv (see the message above).' -ForegroundColor Red
    Write-Host 'After a Python update, create .venv again, see "Getting started" in README.md.'
    exit 1
}

$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$script`" --supervise" -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
# By default, Task Scheduler ends a task after 72 hours and when the charger is unplugged.
# Its restart setting only helps if the program cannot be started. After a crash, the
# supervisor (run.py --supervise) restarts the tracker.
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -Priority 5 `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Principal $principal -Settings $settings -Force `
    -Description 'Records screen time locally. Windows Screen Time Tracker.' | Out-Null
Write-Host 'Autostart installed. The tracker starts when you sign in.'

if ($StartNow) {
    & (Join-Path $PSScriptRoot 'start_tracker.ps1')
    exit $LASTEXITCODE
}
Write-Host 'To start it now, run scripts\start_tracker.ps1.'
exit 0
