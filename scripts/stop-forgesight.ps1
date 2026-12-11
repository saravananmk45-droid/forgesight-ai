<#
.SYNOPSIS
Safely stops only the ForgeSight AI frontend, backend, and local Keycloak processes started
by start-forgesight.ps1 without touching unrelated Node.js, Python, Java, or PostgreSQL processes.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $RepoRoot ".tools\run"
$StateFile = Join-Path $RunDir "forgesight-state.json"
$KcStopScript = Join-Path $PSScriptRoot "keycloak-stop.ps1"

function Write-Tagged {
    param([string]$Tag, [string]$Message, [string]$Color = "Cyan")
    Write-Host "[$Tag] $Message" -ForegroundColor $Color
}

function Stop-VerifiedTrackedProcess {
    param($Entry, [string]$Tag)
    if ($null -eq $Entry -or -not $Entry.pid) {
        Write-Tagged $Tag "No tracked process entry found." "DarkGray"
        return "Not running"
    }
    $targetPid = [int]$Entry.pid
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $targetPid" -ErrorAction SilentlyContinue
    if (-not $proc) {
        Write-Tagged $Tag "Process PID $targetPid already exited." "DarkGray"
        return "Stopped"
    }
    if ($Entry.creationDate -and $proc.CreationDate.ToString() -ne [string]$Entry.creationDate) {
        Write-Tagged $Tag "Skipping PID $targetPid because creation timestamp changed (PID reused by another process)." "Yellow"
        return "Skipped (PID reused)"
    }
    $needle = ([string]$Entry.commandNeedle).ToLowerInvariant()
    if ($needle -and (-not $proc.CommandLine -or -not $proc.CommandLine.ToLowerInvariant().Contains($needle))) {
        Write-Tagged $Tag "Skipping PID $targetPid because command line does not match ForgeSight ($needle)." "Yellow"
        return "Skipped (Command mismatch)"
    }

    # Terminate tracked process tree (parent + direct children only)
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $targetPid" -ErrorAction SilentlyContinue
    foreach ($child in $children) {
        Stop-Process -Id $child.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue

    $deadline = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $deadline) {
        if (-not (Get-Process -Id $targetPid -ErrorAction SilentlyContinue)) { break }
        Start-Sleep -Milliseconds 200
    }
    Write-Tagged $Tag "Stopped ForgeSight process PID $targetPid cleanly." "Green"
    return "Stopped (PID $targetPid)"
}

$State = @{}
if (Test-Path $StateFile) {
    try {
        $raw = Get-Content $StateFile -Raw -ErrorAction Stop
        if ($raw.Trim()) {
            $parsed = $raw | ConvertFrom-Json
            foreach ($prop in $parsed.PSObject.Properties) {
                $State[$prop.Name] = $prop.Value
            }
        }
    } catch {
        $State = @{}
    }
}

Write-Host ""
Write-Host "=== ForgeSight AI Safe Shutdown ===" -ForegroundColor Cyan

$feStatus = Stop-VerifiedTrackedProcess $State["frontend"] "FRONTEND"
$beStatus = Stop-VerifiedTrackedProcess $State["backend"] "BACKEND"

$kcStopOut = Join-Path $RunDir "kc-stop.log"
New-Item -ItemType Directory -Path $RunDir -Force | Out-Null
$EmptyStdin = Join-Path $RunDir "empty.stdin"
if (-not (Test-Path $EmptyStdin)) {
    [System.IO.File]::WriteAllBytes($EmptyStdin, [byte[]]@())
}
$kcStopProc = Start-Process -FilePath "powershell.exe" `
    -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$KcStopScript`"") `
    -WorkingDirectory $RepoRoot `
    -RedirectStandardInput $EmptyStdin `
    -RedirectStandardOutput $kcStopOut `
    -WindowStyle Hidden -PassThru
while (-not $kcStopProc.HasExited) {
    Start-Sleep -Milliseconds 200
}
if (Test-Path $kcStopOut) {
    Get-Content $kcStopOut -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.Trim()) { Write-Tagged "KEYCLOAK" $_ "Green" }
    }
    Remove-Item $kcStopOut -Force -ErrorAction SilentlyContinue
}
$kcStillUp = $false
try {
    $null = Invoke-WebRequest -Uri "http://127.0.0.1:8180/realms/master/.well-known/openid-configuration" -UseBasicParsing -TimeoutSec 2
    $kcStillUp = $true
} catch {
    $kcStillUp = $false
}
$kcStatus = if ($kcStillUp) { "Still reachable (check manually)" } else { "Stopped" }

if (Test-Path $StateFile) {
    Remove-Item $StateFile -Force -ErrorAction SilentlyContinue
}

Write-Host ""
@(
    [PSCustomObject]@{ Service = "Frontend"; Status = $feStatus; DataImpact = "None" },
    [PSCustomObject]@{ Service = "Backend";  Status = $beStatus; DataImpact = "None" },
    [PSCustomObject]@{ Service = "Keycloak"; Status = $kcStatus; DataImpact = "Realm/users preserved" },
    [PSCustomObject]@{ Service = "Database"; Status = "Hosted Neon untouched"; DataImpact = "All data preserved" }
) | Format-Table -AutoSize
