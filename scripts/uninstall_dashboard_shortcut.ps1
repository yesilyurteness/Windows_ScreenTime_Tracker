<#
Removes the desktop shortcut "Screen Time". The dashboard and your data are kept.
  -Folder  The folder that was used for the installation, if it was not the desktop.
#>
param([string]$Folder = [Environment]::GetFolderPath('Desktop'))

$ErrorActionPreference = 'Stop'
$path = Join-Path $Folder 'Screen Time.lnk'

if (Test-Path $path) {
    Remove-Item $path
    Write-Host "Shortcut removed: $path"
} else {
    Write-Host 'The shortcut was not installed.'
}
exit 0
