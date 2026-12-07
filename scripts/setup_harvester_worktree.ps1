<#
.SYNOPSIS
    One-time setup for ZRC Harvester v1.0 isolated git worktree, 24/7 Windows Task Scheduler hourly job,
    and Desktop Mission Control UI shortcut.
#>
param(
    [string]$MainRepo = "d:\PROJECTS\zyren-research-center",
    [string]$WorktreeDir = "d:\PROJECTS\zrc-harvester-wt",
    [string]$Topic = "path-tracing-neural-rendering",
    [switch]$RegisterSchedule,
    [switch]$CreateDesktopShortcut
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $WorktreeDir)) {
    Write-Output "Creating isolated harvester git worktree at $WorktreeDir..."
    git -C $MainRepo worktree add $WorktreeDir harvester
}

$EnvSrc = Join-Path $MainRepo ".env"
$EnvDst = Join-Path $WorktreeDir ".env"
if ((Test-Path $EnvSrc) -and (-not (Test-Path $EnvDst))) {
    Copy-Item -Path $EnvSrc -Destination $EnvDst -Force
    Write-Output "Copied .env safely to $EnvDst."
}

$HarvesterDir = Join-Path $WorktreeDir "harvester"
Write-Output "Syncing isolated Python 3.12 virtual environment via uv..."
Push-Location $HarvesterDir
try {
    uv sync --all-extras
} finally {
    Pop-Location
}

if ($RegisterSchedule) {
    $UvPath = (Get-Command uv).Source
    $TaskCmd = "`"$UvPath`" run --directory `"$HarvesterDir`" zrc-harvest run --once --auto-promote --topic $Topic --zrc-root `"$MainRepo`""
    Write-Output "Registering Windows Task Scheduler hourly task 'ZRC-Harvester-Hourly' (with --auto-promote)..."
    schtasks /Create /F /SC HOURLY /MO 1 /TN "ZRC-Harvester-Hourly" /TR $TaskCmd
}

if ($CreateDesktopShortcut) {
    $Desktop = [Environment]::GetFolderPath("Desktop")
    $ShortcutPath = Join-Path $Desktop "ZRC Harvester Mission Control.lnk"
    $UvPath = (Get-Command uv).Source
    $WshShell = New-Object -ComObject WScript.Shell
    $Shortcut = $WshShell.CreateShortcut($ShortcutPath)
    $Shortcut.TargetPath = $UvPath
    $Shortcut.Arguments = "run --directory `"$HarvesterDir`" zrc-harvest ui --zrc-root `"$MainRepo`""
    $Shortcut.WorkingDirectory = $HarvesterDir
    $Shortcut.Description = "Open ZRC Harvester v1.0 Mission Control Web UI (http://127.0.0.1:8787)"
    $Shortcut.Save()
    Write-Output "Created Desktop shortcut: $ShortcutPath"
}

Write-Output "ZRC Harvester v1.0 setup complete."
