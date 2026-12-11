<#
.SYNOPSIS
Starts the full local ForgeSight AI stack (Keycloak, Neon DB verification, FastAPI backend,
and React/Vite frontend) from a single VS Code integrated PowerShell terminal.
#>
[CmdletBinding()]
param(
    [switch]$Follow,
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $RepoRoot ".tools\run"
$StateFile = Join-Path $RunDir "forgesight-state.json"
$KcHome = Join-Path $RepoRoot ".tools\keycloak"
$KcPidFile = Join-Path $KcHome "keycloak.pid"
$KcStartScript = Join-Path $PSScriptRoot "keycloak-start.ps1"
$KcStopScript = Join-Path $PSScriptRoot "keycloak-stop.ps1"
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$ViteJs = Join-Path $RepoRoot "frontend\node_modules\vite\bin\vite.js"
$FrontendDir = Join-Path $RepoRoot "frontend"

$BackendOutLog = Join-Path $RunDir "backend.stdout.log"
$BackendErrLog = Join-Path $RunDir "backend.stderr.log"
$FrontendOutLog = Join-Path $RunDir "frontend.stdout.log"
$FrontendErrLog = Join-Path $RunDir "frontend.stderr.log"
$KcOutLog = Join-Path $KcHome "keycloak.stdout.log"

$KcHealthUrl = "http://127.0.0.1:9000/health/ready"
$KcDiscoveryUrl = "http://127.0.0.1:8180/realms/forgesight/.well-known/openid-configuration"
$BackendHealthUrl = "http://127.0.0.1:8000/api/v1/health"
$FrontendUrl = "http://127.0.0.1:5173/"

New-Item -ItemType Directory -Path $RunDir -Force | Out-Null
$EmptyStdin = Join-Path $RunDir "empty.stdin"
if (-not (Test-Path $EmptyStdin)) {
    [System.IO.File]::WriteAllBytes($EmptyStdin, [byte[]]@())
}

function Invoke-PowershellHidden {
    param([string[]]$Arguments)
    $p = Start-Process -FilePath "powershell.exe" `
        -ArgumentList $Arguments `
        -WorkingDirectory $RepoRoot `
        -RedirectStandardInput $EmptyStdin `
        -WindowStyle Hidden `
        -PassThru
    $null = $p.Handle
    while (-not $p.HasExited) {
        Start-Sleep -Milliseconds 250
    }
    $p.WaitForExit()
    return [int]$p.ExitCode
}

function Write-Tagged {
    param([string]$Tag, [string]$Message, [string]$Color = "Cyan")
    Write-Host "[$Tag] $Message" -ForegroundColor $Color
}

function Load-State {
    if (-not (Test-Path $StateFile)) {
        return @{}
    }
    try {
        $raw = Get-Content $StateFile -Raw -ErrorAction Stop
        if (-not $raw.Trim()) { return @{} }
        $parsed = $raw | ConvertFrom-Json
        $map = @{}
        foreach ($prop in $parsed.PSObject.Properties) {
            $map[$prop.Name] = $prop.Value
        }
        return $map
    } catch {
        return @{}
    }
}

function Save-State {
    param([hashtable]$State)
    ($State | ConvertTo-Json -Depth 5) | Set-Content -Path $StateFile -Encoding UTF8
}

function Test-TrackedProcessAlive {
    param($Entry)
    if ($null -eq $Entry -or -not $Entry.pid) { return $false }
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $([int]$Entry.pid)" -ErrorAction SilentlyContinue
    if (-not $proc) { return $false }
    if ($Entry.creationDate -and $proc.CreationDate.ToString() -ne [string]$Entry.creationDate) {
        return $false
    }
    if ($Entry.commandNeedle -and (-not $proc.CommandLine -or -not $proc.CommandLine.ToLowerInvariant().Contains(([string]$Entry.commandNeedle).ToLowerInvariant()))) {
        return $false
    }
    return $true
}

function Stop-TrackedEntry {
    param($Entry, [string]$Label)
    if (-not (Test-TrackedProcessAlive $Entry)) { return }
    $targetPid = [int]$Entry.pid
    $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $targetPid" -ErrorAction SilentlyContinue
    foreach ($child in $children) {
        Stop-Process -Id $child.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue
    Write-Tagged $Label "Cleaned up tracked process PID $targetPid." "Yellow"
}

function Test-HttpOk {
    param([string]$Url)
    try {
        $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
        return ($resp.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Get-ListeningPidOnPort {
    param([int]$Port)
    $conn = Get-NetTCPConnection -LocalAddress "127.0.0.1" -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $conn) { return [int]$conn.OwningProcess }
    $connAny = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $connAny) { return [int]$connAny.OwningProcess }
    return $null
}

function Print-LogTail {
    param([string]$Tag, [string]$Path, [int]$Lines = 5)
    if (Test-Path $Path) {
        Get-Content -Path $Path -Tail $Lines -ErrorAction SilentlyContinue | ForEach-Object {
            if ($_.Trim()) { Write-Host "  [$Tag] $_" -ForegroundColor DarkGray }
        }
    }
}

function Sync-DotEnvToProcess {
    param([string[]]$Paths)
    # Refresh process env from .env / .env.local so stale VS Code python.terminal.useEnvFile values do not override saved config.
    foreach ($filePath in $Paths) {
        if (-not (Test-Path $filePath)) { continue }
        foreach ($rawLine in (Get-Content -Path $filePath -ErrorAction SilentlyContinue)) {
            $line = $rawLine.Trim()
            if (-not $line -or $line.StartsWith("#")) { continue }
            if ($line.StartsWith("export ")) { $line = $line.Substring(7).Trim() }
            $eqIdx = $line.IndexOf("=")
            if ($eqIdx -lt 1) { continue }
            $key = $line.Substring(0, $eqIdx).Trim()
            $val = $line.Substring($eqIdx + 1).Trim()
            if (($val.StartsWith('"') -and $val.EndsWith('"') -and $val.Length -ge 2) -or
                ($val.StartsWith("'") -and $val.EndsWith("'") -and $val.Length -ge 2)) {
                $val = $val.Substring(1, $val.Length - 2)
            }
            [Environment]::SetEnvironmentVariable($key, $val, "Process")
        }
    }
}

# Pre-flight validation
if (-not (Test-Path $PythonExe)) {
    throw "Python virtual environment missing at $PythonExe. Run 'python -m venv .venv' and install backend dependencies."
}
if (-not (Test-Path $ViteJs)) {
    throw "Frontend Vite installation missing at $ViteJs. Run 'Set-Location frontend; npm.cmd ci'."
}
$DotEnvPath = Join-Path $RepoRoot ".env"
$DotEnvLocalPath = Join-Path $RepoRoot ".env.local"
if (-not (Test-Path $DotEnvPath)) {
    throw "Missing .env in repository root. Copy .env.development.example to .env and configure APP_API_KEY."
}
Sync-DotEnvToProcess -Paths @($DotEnvPath, $DotEnvLocalPath)

$CheckRuntimePy = Join-Path $PSScriptRoot "check_runtime.py"

$prevPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
$cfgCheckOut = & $PythonExe $CheckRuntimePy "env" 2>&1
$cfgExit = $LASTEXITCODE
$ErrorActionPreference = $prevPref
if ($cfgExit -ne 0) {
    $detail = ($cfgCheckOut | ForEach-Object { $_.ToString() }) -join " "
    throw "$detail Generate one with: python -c `"import secrets; print(secrets.token_urlsafe(48))`" and set APP_API_KEY= in .env."
}

$State = Load-State
$StartedByThisRun = @{
    keycloak = $false
    backend  = $false
    frontend = $false
}

function Rollback-ThisRun {
    Write-Tagged "CLEANUP" "Rolling back services started during this failed startup..." "Yellow"
    if ($StartedByThisRun.frontend -and $State.ContainsKey("frontend")) {
        Stop-TrackedEntry $State["frontend"] "FRONTEND"
        $State.Remove("frontend")
    }
    if ($StartedByThisRun.backend -and $State.ContainsKey("backend")) {
        Stop-TrackedEntry $State["backend"] "BACKEND"
        $State.Remove("backend")
    }
    Save-State $State
    if ($StartedByThisRun.keycloak) {
        $null = Invoke-PowershellHidden @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$KcStopScript`"")
        Write-Tagged "KEYCLOAK" "Stopped Keycloak started by this failed run." "Yellow"
    }
}

try {
    Write-Host ""
    Write-Host "=== ForgeSight AI Local Launcher (Single-Terminal Mode) ===" -ForegroundColor Green

    # 1. Start Keycloak & verify health + realm discovery
    $kcAlreadyHealthy = (Test-HttpOk $KcHealthUrl) -and (Test-HttpOk $KcDiscoveryUrl)
    if ($kcAlreadyHealthy) {
        Write-Tagged "KEYCLOAK" "Already running and healthy at http://127.0.0.1:8180" "Green"
    } else {
        $busyKcPort = Get-ListeningPidOnPort 8180
        if ($null -ne $busyKcPort) {
            throw "Port 8180 is already occupied by PID $busyKcPort, but Keycloak discovery is not healthy."
        }
        Write-Tagged "KEYCLOAK" "Starting Keycloak 26.8.2 on http://127.0.0.1:8180 ..." "Cyan"
        $StartedByThisRun.keycloak = $true
        $kcExit = Invoke-PowershellHidden @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$KcStartScript`"", "-TimeoutSeconds", "$TimeoutSeconds")
        if ($kcExit -ne 0) {
            throw "Keycloak startup script failed with exit code $kcExit."
        }
        # Also verify realm `forgesight` discovery (not only master)
        $kcDeadline = (Get-Date).AddSeconds(30)
        while (-not (Test-HttpOk $KcDiscoveryUrl)) {
            if ((Get-Date) -ge $kcDeadline) {
                throw "Keycloak started but realm 'forgesight' discovery endpoint did not respond at $KcDiscoveryUrl"
            }
            Start-Sleep -Seconds 1
        }
        $kcPid = if (Test-Path $KcPidFile) { (Get-Content $KcPidFile -First 1).Trim() } else { "managed" }
        $State["keycloak"] = @{ pidFile = $KcPidFile; managedPid = $kcPid; url = "http://127.0.0.1:8180" }
        Save-State $State
        Write-Tagged "KEYCLOAK" "Ready (forgesight realm OIDC discovery OK)." "Green"
    }

    # 2. Verify Neon / configured PostgreSQL database connectivity (with cold-start/DNS retry)
    Write-Tagged "DATABASE" "Verifying configured PostgreSQL (Neon) connectivity..." "Cyan"
    $prevPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $dbOut = & $PythonExe $CheckRuntimePy "db" 2>&1
    $dbExit = $LASTEXITCODE
    $ErrorActionPreference = $prevPref
    if ($dbExit -ne 0) {
        $detail = ($dbOut | ForEach-Object { $_.ToString() }) -join " "
        throw "Database connectivity check failed. Verify Neon credentials in .env.local and internet/DNS connectivity. Detail: $detail"
    }
    Write-Tagged "DATABASE" "Connected cleanly (Hosted Neon PostgreSQL verified; Alembic schema intact)." "Green"

    # 3. Start FastAPI Backend (avoid duplicate tracked instances)
    $existingBackend = $State["backend"]
    if ((Test-TrackedProcessAlive $existingBackend) -and (Test-HttpOk $BackendHealthUrl)) {
        Write-Tagged "BACKEND" "Already running (PID $($existingBackend.pid)) at http://127.0.0.1:8000" "Green"
    } else {
        $busyBackendPort = Get-ListeningPidOnPort 8000
        if ($null -ne $busyBackendPort) {
            throw "Port 8000 is already in use by external PID $busyBackendPort. Stop that process or run .\scripts\stop-forgesight.ps1 if stale."
        }
        Write-Tagged "BACKEND" "Starting FastAPI (uvicorn) on http://127.0.0.1:8000 ..." "Cyan"
        Remove-Item $BackendOutLog, $BackendErrLog -Force -ErrorAction SilentlyContinue
        $backendProc = Start-Process -FilePath $PythonExe `
            -ArgumentList @("-m", "uvicorn", "forgesight.api:app", "--app-dir", "backend\src", "--host", "127.0.0.1", "--port", "8000") `
            -WorkingDirectory $RepoRoot `
            -RedirectStandardInput $EmptyStdin `
            -RedirectStandardOutput $BackendOutLog `
            -RedirectStandardError $BackendErrLog `
            -WindowStyle Hidden `
            -PassThru
        $null = $backendProc.Handle

        $backendCim = Get-CimInstance Win32_Process -Filter "ProcessId = $($backendProc.Id)" -ErrorAction SilentlyContinue
        $State["backend"] = @{
            pid           = $backendProc.Id
            creationDate  = if ($backendCim) { $backendCim.CreationDate.ToString() } else { "" }
            commandNeedle = "forgesight.api:app"
            port          = 8000
        }
        $StartedByThisRun.backend = $true
        Save-State $State

        $beDeadline = (Get-Date).AddSeconds(45)
        $beReady = $false
        while ((Get-Date) -lt $beDeadline) {
            if ($backendProc.HasExited) {
                Print-LogTail "BACKEND" $BackendErrLog 15
                throw "FastAPI backend exited unexpectedly with code $($backendProc.ExitCode)."
            }
            if (Test-HttpOk $BackendHealthUrl) {
                $beReady = $true
                break
            }
            Start-Sleep -Milliseconds 500
        }
        if (-not $beReady) {
            Print-LogTail "BACKEND" $BackendErrLog 15
            throw "Timed out waiting for FastAPI health endpoint at $BackendHealthUrl"
        }
        Write-Tagged "BACKEND" "Ready (PID $($backendProc.Id), /api/v1/health = 200 OK)." "Green"
    }

    # 4. Start React / Vite Frontend (spawn node.exe + vite.js directly for clean PID tracking)
    $existingFrontend = $State["frontend"]
    if ((Test-TrackedProcessAlive $existingFrontend) -and (Test-HttpOk $FrontendUrl)) {
        Write-Tagged "FRONTEND" "Already running (PID $($existingFrontend.pid)) at http://127.0.0.1:5173/" "Green"
    } else {
        $busyFrontendPort = Get-ListeningPidOnPort 5173
        if ($null -ne $busyFrontendPort) {
            throw "Port 5173 is already in use by external PID $busyFrontendPort. Stop that process before starting ForgeSight."
        }
        Write-Tagged "FRONTEND" "Starting React + Vite on http://127.0.0.1:5173/ ..." "Cyan"
        Remove-Item $FrontendOutLog, $FrontendErrLog -Force -ErrorAction SilentlyContinue
        $nodeExe = (Get-Command node.exe -ErrorAction Stop).Source
        $frontendProc = Start-Process -FilePath $nodeExe `
            -ArgumentList @("node_modules\vite\bin\vite.js", "--host", "127.0.0.1", "--port", "5173", "--strictPort") `
            -WorkingDirectory $FrontendDir `
            -RedirectStandardInput $EmptyStdin `
            -RedirectStandardOutput $FrontendOutLog `
            -RedirectStandardError $FrontendErrLog `
            -WindowStyle Hidden `
            -PassThru
        $null = $frontendProc.Handle

        $frontendCim = Get-CimInstance Win32_Process -Filter "ProcessId = $($frontendProc.Id)" -ErrorAction SilentlyContinue
        $State["frontend"] = @{
            pid           = $frontendProc.Id
            creationDate  = if ($frontendCim) { $frontendCim.CreationDate.ToString() } else { "" }
            commandNeedle = "vite.js"
            port          = 5173
        }
        $StartedByThisRun.frontend = $true
        Save-State $State

        $feDeadline = (Get-Date).AddSeconds(45)
        $feReady = $false
        while ((Get-Date) -lt $feDeadline) {
            if ($frontendProc.HasExited) {
                Print-LogTail "FRONTEND" $FrontendErrLog 15
                throw "Vite frontend exited unexpectedly with code $($frontendProc.ExitCode)."
            }
            if (Test-HttpOk $FrontendUrl) {
                $feReady = $true
                break
            }
            Start-Sleep -Milliseconds 500
        }
        if (-not $feReady) {
            Print-LogTail "FRONTEND" $FrontendErrLog 15
            throw "Timed out waiting for Vite frontend at $FrontendUrl"
        }
        Write-Tagged "FRONTEND" "Ready (PID $($frontendProc.Id))." "Green"
    }

    # 5. Summary & startup log excerpt
    Write-Host ""
    Write-Host "=== ForgeSight AI Services Ready ===" -ForegroundColor Green
    @(
        [PSCustomObject]@{ Service = "Keycloak"; Status = "Running"; URL = "http://127.0.0.1:8180" },
        [PSCustomObject]@{ Service = "Database"; Status = "Connected (Neon PostgreSQL)"; URL = "Hosted (.env.local)" },
        [PSCustomObject]@{ Service = "Backend";  Status = "Running (PID $($State.backend.pid))"; URL = "http://127.0.0.1:8000" },
        [PSCustomObject]@{ Service = "Swagger";  Status = "OpenAPI Docs"; URL = "http://127.0.0.1:8000/docs" },
        [PSCustomObject]@{ Service = "Frontend"; Status = "Running (PID $($State.frontend.pid))"; URL = "http://127.0.0.1:5173/" }
    ) | Format-Table -AutoSize

    Write-Host "Recent Startup Logs:" -ForegroundColor Cyan
    Print-LogTail "KEYCLOAK" $KcOutLog 3
    Print-LogTail "BACKEND"  $BackendErrLog 4
    Print-LogTail "FRONTEND" $FrontendOutLog 4

    Write-Host ""
    Write-Host "Commands in this terminal:" -ForegroundColor White
    Write-Host "  Stream live logs (Ctrl+C stops all services): .\scripts\start-forgesight.ps1 -Follow"
    Write-Host "  Stop all services cleanly:                    .\scripts\stop-forgesight.ps1"
    Write-Host ""

    if ($Follow) {
        Write-Tagged "MONITOR" "Streaming service logs (press Ctrl+C to stop ForgeSight AI cleanly)..." "Cyan"
        $offsets = @{
            kc = if (Test-Path $KcOutLog) { (Get-Item $KcOutLog).Length } else { 0L }
            beOut = if (Test-Path $BackendOutLog) { (Get-Item $BackendOutLog).Length } else { 0L }
            beErr = if (Test-Path $BackendErrLog) { (Get-Item $BackendErrLog).Length } else { 0L }
            feOut = if (Test-Path $FrontendOutLog) { (Get-Item $FrontendOutLog).Length } else { 0L }
            feErr = if (Test-Path $FrontendErrLog) { (Get-Item $FrontendErrLog).Length } else { 0L }
        }
        function Read-AppendedLines {
            param([string]$Path, [string]$Key, [string]$Tag, [string]$Color)
            if (-not (Test-Path $Path)) { return }
            $len = (Get-Item $Path).Length
            if ($len -le $offsets[$Key]) { return }
            $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
            try {
                $null = $fs.Seek($offsets[$Key], [System.IO.SeekOrigin]::Begin)
                $sr = New-Object System.IO.StreamReader($fs)
                while ($null -ne ($line = $sr.ReadLine())) {
                    if ($line.Trim()) { Write-Host "[$Tag] $line" -ForegroundColor $Color }
                }
                $offsets[$Key] = $fs.Position
            } finally {
                $fs.Dispose()
            }
        }
        try {
            while ($true) {
                Read-AppendedLines $KcOutLog "kc" "KEYCLOAK" "DarkCyan"
                Read-AppendedLines $BackendOutLog "beOut" "BACKEND" "Green"
                Read-AppendedLines $BackendErrLog "beErr" "BACKEND" "DarkGreen"
                Read-AppendedLines $FrontendOutLog "feOut" "FRONTEND" "Magenta"
                Read-AppendedLines $FrontendErrLog "feErr" "FRONTEND" "DarkMagenta"
                Start-Sleep -Milliseconds 500
            }
        } finally {
            Write-Host ""
            Write-Tagged "SHUTDOWN" "Ctrl+C received -- stopping ForgeSight AI safely..." "Yellow"
            & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "stop-forgesight.ps1")
        }
    }
} catch {
    Write-Host ""
    Write-Tagged "ERROR" $_.Exception.Message "Red"
    Rollback-ThisRun
    exit 1
}
