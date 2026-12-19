<#
Creates the desktop shortcut "Screen Time", which opens the dashboard.
No administrator rights are needed. Run it again after moving the project folder.
  -Folder  Create the shortcut in this folder instead of on the desktop.
#>
param([string]$Folder = [Environment]::GetFolderPath('Desktop'))

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $project '.venv\Scripts\pythonw.exe'
$script = Join-Path $project 'run.py'

if (-not (Test-Path $pythonw)) {
    Write-Host "Not installed: .venv was not found in $project." -ForegroundColor Red
    Write-Host 'Create it first, see "Getting started" in README.md.'
    exit 1
}

$path = Join-Path $Folder 'Screen Time.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = "`"$script`" --dashboard"
$shortcut.WorkingDirectory = $project
$shortcut.IconLocation = "$(Join-Path $project 'app\dashboard\static\screen_time.ico'),0"
$shortcut.Description = 'Opens the Screen Time dashboard'
$shortcut.Save()
Write-Host "Shortcut created: $path"
exit 0
