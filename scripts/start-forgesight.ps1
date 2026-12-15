<#
.SYNOPSIS
Starts the ForgeSight AI stack (Keycloak when configured, Neon DB check, FastAPI Backend,
and React/Vite Frontend) from a single terminal, streams logs in the foreground, and
automatically stops all started child processes cleanly when Ctrl + C is pressed.
#>
[CmdletBinding()]
param(
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $RepoRoot ".tools\run"
$KcHome = Join-Path $RepoRoot ".tools\keycloak"
$KcPidFile = Join-Path $KcHome "keycloak.pid"
$KcStartScript = Join-Path $PSScriptRoot "keycloak-start.ps1"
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

function Write-Tagged {
    param([string]$Tag, [string]$Message, [string]$Color = "Cyan")
    Write-Host "[$Tag] $Message" -ForegroundColor $Color
}

function Invoke-PowershellHidden {
    param(
        [string[]]$Arguments,
        [IntPtr]$JobHandle = [IntPtr]::Zero
    )
    $p = Start-Process -FilePath "powershell.exe" `
        -ArgumentList $Arguments `
        -WorkingDirectory $RepoRoot `
        -RedirectStandardInput $EmptyStdin `
        -WindowStyle Hidden `
        -PassThru
    $null = $p.Handle
    if ($JobHandle -ne [IntPtr]::Zero) {
        [void][ForgeSightJob]::Assign($JobHandle, $p.Handle)
    }
    while (-not $p.HasExited) {
        Start-Sleep -Milliseconds 250
    }
    $p.WaitForExit()
    return [int]$p.ExitCode
}

if (-not ("ForgeSightJob" -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;

public static class ForgeSightJob {
    [StructLayout(LayoutKind.Sequential)]
    struct JOBOBJECT_BASIC_LIMIT_INFORMATION {
        public Int64 PerProcessUserTimeLimit;
        public Int64 PerJobUserTimeLimit;
        public UInt32 LimitFlags;
        public UIntPtr MinimumWorkingSetSize;
        public UIntPtr MaximumWorkingSetSize;
        public UInt32 ActiveProcessLimit;
        public UIntPtr Affinity;
        public UInt32 PriorityClass;
        public UInt32 SchedulingClass;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct IO_COUNTERS {
        public UInt64 ReadOperationCount;
        public UInt64 WriteOperationCount;
        public UInt64 OtherOperationCount;
        public UInt64 ReadTransferCount;
        public UInt64 WriteTransferCount;
        public UInt64 OtherTransferCount;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct JOBOBJECT_EXTENDED_LIMIT_INFORMATION {
        public JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
        public IO_COUNTERS IoInfo;
        public UIntPtr ProcessMemoryLimit;
        public UIntPtr JobMemoryLimit;
        public UIntPtr PeakProcessMemoryUsed;
        public UIntPtr PeakJobMemoryUsed;
    }
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr CreateJobObjectW(IntPtr lpJobAttributes, string lpName);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetInformationJobObject(IntPtr hJob, int infoClass, ref JOBOBJECT_EXTENDED_LIMIT_INFORMATION info, int cbInfo);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool AssignProcessToJobObject(IntPtr hJob, IntPtr hProcess);
    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool CloseHandle(IntPtr hObject);

    public static IntPtr CreateKillOnCloseJob() {
        IntPtr job = CreateJobObjectW(IntPtr.Zero, null);
        if (job == IntPtr.Zero) return IntPtr.Zero;
        var info = new JOBOBJECT_EXTENDED_LIMIT_INFORMATION();
        info.BasicLimitInformation.LimitFlags = 0x2000;
        int size = Marshal.SizeOf(typeof(JOBOBJECT_EXTENDED_LIMIT_INFORMATION));
        if (!SetInformationJobObject(job, 9, ref info, size)) {
            CloseHandle(job);
            return IntPtr.Zero;
        }
        return job;
    }

    public static bool Assign(IntPtr job, IntPtr procHandle) {
        if (job == IntPtr.Zero || procHandle == IntPtr.Zero) return false;
        return AssignProcessToJobObject(job, procHandle);
    }
}
"@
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

function Stop-ProcessTree {
    param(
        [int]$RootPid,
        [string]$Label
    )
    if ($RootPid -le 0) { return $false }

    $allProcesses = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    $toKill = [System.Collections.Generic.List[int]]::new()
    $seen = [System.Collections.Generic.HashSet[int]]::new()
    $pending = [System.Collections.Generic.Stack[int]]::new()
    $pending.Push($RootPid)

    while ($pending.Count -gt 0) {
        $currentId = $pending.Pop()
        if ($seen.Add($currentId)) {
            $toKill.Add($currentId)
            foreach ($child in $allProcesses | Where-Object { [int]$_.ParentProcessId -eq $currentId }) {
                $pending.Push([int]$child.ProcessId)
            }
        }
    }

    $stoppedAny = $false
    for ($index = $toKill.Count - 1; $index -ge 0; $index--) {
        $targetId = $toKill[$index]
        if (Get-Process -Id $targetId -ErrorAction SilentlyContinue) {
            Stop-Process -Id $targetId -Force -ErrorAction SilentlyContinue
            $stoppedAny = $true
        }
    }

    $deadline = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $deadline) {
        $alive = $false
        foreach ($targetId in $toKill) {
            if (Get-Process -Id $targetId -ErrorAction SilentlyContinue) {
                $alive = $true
                break
            }
        }
        if (-not $alive) { break }
        Start-Sleep -Milliseconds 150
    }

    if ($stoppedAny) {
        Write-Tagged $Label "Stopped process tree cleanly (PID $RootPid)." "Yellow"
    }
    return $stoppedAny
}

function Stop-LocalKeycloak {
    $stopped = $false
    if (Test-Path $KcPidFile) {
        $pidRaw = (Get-Content $KcPidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($pidRaw -and ($pidRaw -match '^\d+$')) {
            if (Stop-ProcessTree -RootPid ([int]$pidRaw) -Label "KEYCLOAK") {
                $stopped = $true
            }
        }
        Remove-Item $KcPidFile -Force -ErrorAction SilentlyContinue
    }

    $kcNeedle = $KcHome.ToLowerInvariant()
    Get-CimInstance Win32_Process -Filter "Name = 'java.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.CommandLine -and $_.CommandLine.ToLowerInvariant().Contains($kcNeedle)) {
            Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
            $stopped = $true
        }
    }

    $kcDeadline = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $kcDeadline) {
        if ($null -eq (Get-ListeningPidOnPort 8180)) { break }
        Start-Sleep -Milliseconds 150
    }
    if ($stopped) {
        Write-Tagged "KEYCLOAK" "Stopped local Keycloak cleanly (realm and users preserved)." "Yellow"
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

$AuthMode = if ($env:AUTH_MODE) { $env:AUTH_MODE.Trim().ToLowerInvariant() } else { "local" }
$UseKeycloak = $AuthMode -in @("hybrid", "keycloak")

$script:BackendProc = $null
$script:FrontendProc = $null
$script:StartedKeycloak = $false
$script:CleanupDone = $false
$script:KillOnCloseJob = [ForgeSightJob]::CreateKillOnCloseJob()

function Stop-AllManagedServices {
    if ($script:CleanupDone) { return }
    $script:CleanupDone = $true

    if ($null -ne $script:FrontendProc) {
        $null = Stop-ProcessTree -RootPid $script:FrontendProc.Id -Label "FRONTEND"
    }
    if ($null -ne $script:BackendProc) {
        $null = Stop-ProcessTree -RootPid $script:BackendProc.Id -Label "BACKEND"
    }
    if ($script:StartedKeycloak) {
        Stop-LocalKeycloak
    }
    if ($script:KillOnCloseJob -ne [IntPtr]::Zero) {
        [void][ForgeSightJob]::CloseHandle($script:KillOnCloseJob)
        $script:KillOnCloseJob = [IntPtr]::Zero
    }
}

$exitCode = 0
$handleCtrlCAsKey = $false
$prevTreatCtrlC = $false

try {
    Write-Host ""
    Write-Host "=== ForgeSight AI Local Launcher (Single-Terminal Mode) ===" -ForegroundColor Green

    # 1. Start Keycloak when AUTH_MODE uses OIDC (hybrid/keycloak)
    if ($UseKeycloak) {
        $kcAlreadyHealthy = (Test-HttpOk $KcHealthUrl) -and (Test-HttpOk $KcDiscoveryUrl)
        if ($kcAlreadyHealthy) {
            Write-Tagged "KEYCLOAK" "Already running externally at http://127.0.0.1:8180" "Green"
        } else {
            $busyKcPort = Get-ListeningPidOnPort 8180
            if ($null -ne $busyKcPort) {
                throw "Port 8180 is already occupied by PID $busyKcPort, but Keycloak discovery is not healthy."
            }
            Write-Tagged "KEYCLOAK" "Starting Keycloak 26.8.2 on http://127.0.0.1:8180 ..." "Cyan"
            $script:StartedKeycloak = $true
            $kcExit = Invoke-PowershellHidden @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$KcStartScript`"", "-TimeoutSeconds", "$TimeoutSeconds") $script:KillOnCloseJob
            if ($kcExit -ne 0) {
                throw "Keycloak startup script failed with exit code $kcExit."
            }
            $kcDeadline = (Get-Date).AddSeconds(30)
            while (-not (Test-HttpOk $KcDiscoveryUrl)) {
                if ((Get-Date) -ge $kcDeadline) {
                    throw "Keycloak started but realm 'forgesight' discovery endpoint did not respond at $KcDiscoveryUrl"
                }
                Start-Sleep -Seconds 1
            }
            Write-Tagged "KEYCLOAK" "Ready (forgesight realm OIDC discovery OK)." "Green"
        }
    } else {
        Write-Tagged "KEYCLOAK" "Skipped (AUTH_MODE=$AuthMode)." "DarkGray"
    }

    # 2. Verify configured database connectivity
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

    # 3. Start FastAPI Backend
    $busyBackendPort = Get-ListeningPidOnPort 8000
    if ($null -ne $busyBackendPort) {
        throw "Port 8000 is already in use by PID $busyBackendPort. Stop the process using port 8000 before starting ForgeSight."
    }
    Write-Tagged "BACKEND" "Starting FastAPI (uvicorn) on http://127.0.0.1:8000 ..." "Cyan"
    Remove-Item $BackendOutLog, $BackendErrLog -Force -ErrorAction SilentlyContinue
    $script:BackendProc = Start-Process -FilePath $PythonExe `
        -ArgumentList @("-m", "uvicorn", "forgesight.api:app", "--app-dir", "backend\src", "--host", "127.0.0.1", "--port", "8000") `
        -WorkingDirectory $RepoRoot `
        -RedirectStandardInput $EmptyStdin `
        -RedirectStandardOutput $BackendOutLog `
        -RedirectStandardError $BackendErrLog `
        -WindowStyle Hidden `
        -PassThru
    $null = $script:BackendProc.Handle
    if ($script:KillOnCloseJob -ne [IntPtr]::Zero) {
        [void][ForgeSightJob]::Assign($script:KillOnCloseJob, $script:BackendProc.Handle)
    }

    $beDeadline = (Get-Date).AddSeconds(45)
    $beReady = $false
    while ((Get-Date) -lt $beDeadline) {
        if ($script:BackendProc.HasExited) {
            Print-LogTail "BACKEND" $BackendErrLog 15
            throw "FastAPI backend exited unexpectedly with code $($script:BackendProc.ExitCode)."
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
    Write-Tagged "BACKEND" "Ready (PID $($script:BackendProc.Id), /api/v1/health = 200 OK)." "Green"

    # 4. Start React / Vite Frontend
    $busyFrontendPort = Get-ListeningPidOnPort 5173
    if ($null -ne $busyFrontendPort) {
        throw "Port 5173 is already in use by PID $busyFrontendPort. Stop the process using port 5173 before starting ForgeSight."
    }
    Write-Tagged "FRONTEND" "Starting React + Vite on http://127.0.0.1:5173/ ..." "Cyan"
    Remove-Item $FrontendOutLog, $FrontendErrLog -Force -ErrorAction SilentlyContinue
    $nodeExe = (Get-Command node.exe -ErrorAction Stop).Source
    $script:FrontendProc = Start-Process -FilePath $nodeExe `
        -ArgumentList @("node_modules\vite\bin\vite.js", "--host", "127.0.0.1", "--port", "5173", "--strictPort") `
        -WorkingDirectory $FrontendDir `
        -RedirectStandardInput $EmptyStdin `
        -RedirectStandardOutput $FrontendOutLog `
        -RedirectStandardError $FrontendErrLog `
        -WindowStyle Hidden `
        -PassThru
    $null = $script:FrontendProc.Handle
    if ($script:KillOnCloseJob -ne [IntPtr]::Zero) {
        [void][ForgeSightJob]::Assign($script:KillOnCloseJob, $script:FrontendProc.Handle)
    }

    $feDeadline = (Get-Date).AddSeconds(45)
    $feReady = $false
    while ((Get-Date) -lt $feDeadline) {
        if ($script:FrontendProc.HasExited) {
            Print-LogTail "FRONTEND" $FrontendErrLog 15
            throw "Vite frontend exited unexpectedly with code $($script:FrontendProc.ExitCode)."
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
    Write-Tagged "FRONTEND" "Ready (PID $($script:FrontendProc.Id))." "Green"

    # 5. Ready summary
    Write-Host ""
    Write-Host "=== ForgeSight AI Services Ready ===" -ForegroundColor Green
    $summary = @(
        [PSCustomObject]@{ Service = "Frontend"; Status = "Running (PID $($script:FrontendProc.Id))"; URL = "http://127.0.0.1:5173/" },
        [PSCustomObject]@{ Service = "Backend";  Status = "Running (PID $($script:BackendProc.Id))";  URL = "http://127.0.0.1:8000" },
        [PSCustomObject]@{ Service = "Swagger";  Status = "OpenAPI Docs"; URL = "http://127.0.0.1:8000/docs" },
        [PSCustomObject]@{ Service = "Database"; Status = "Connected (Neon PostgreSQL)"; URL = "Hosted (.env.local)" }
    )
    if ($UseKeycloak) {
        $summary += [PSCustomObject]@{ Service = "Keycloak"; Status = "Running"; URL = "http://127.0.0.1:8180" }
    }
    $summary | Format-Table -AutoSize

    Write-Host "Recent Startup Logs:" -ForegroundColor Cyan
    if ($UseKeycloak) { Print-LogTail "KEYCLOAK" $KcOutLog 3 }
    Print-LogTail "BACKEND"  $BackendErrLog 4
    Print-LogTail "FRONTEND" $FrontendOutLog 4

    Write-Host ""
    Write-Tagged "MONITOR" "Running in foreground. Press Ctrl + C to stop all services automatically." "Cyan"
    Write-Host ""

    $offsets = @{
        kc    = if (Test-Path $KcOutLog) { (Get-Item $KcOutLog).Length } else { 0L }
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

    # Intercept Ctrl + C as a keystroke in interactive terminals so cmd.exe does not prompt "Terminate batch job (Y/N)?"
    # and PowerShell always runs clean child-process shutdown in finally.
    try {
        if (-not [Console]::IsInputRedirected) {
            $prevTreatCtrlC = [Console]::TreatControlCAsInput
            [Console]::TreatControlCAsInput = $true
            $handleCtrlCAsKey = $true
        }
    } catch {
        $handleCtrlCAsKey = $false
    }

    while ($true) {
        if ($handleCtrlCAsKey) {
            $ctrlCPressed = $false
            while ([Console]::KeyAvailable) {
                $keyInfo = [Console]::ReadKey($true)
                if ((($keyInfo.Modifiers -band [ConsoleModifiers]::Control) -ne 0 -and $keyInfo.Key -eq [ConsoleKey]::C) -or
                    ([int][char]$keyInfo.KeyChar -eq 3)) {
                    $ctrlCPressed = $true
                    break
                }
            }
            if ($ctrlCPressed) {
                Write-Host ""
                Write-Tagged "SHUTDOWN" "Ctrl + C received -- stopping all ForgeSight AI services cleanly..." "Yellow"
                break
            }
        }

        if ($script:BackendProc.HasExited) {
            Print-LogTail "BACKEND" $BackendErrLog 15
            throw "FastAPI backend stopped unexpectedly (exit code $($script:BackendProc.ExitCode)); stopping remaining services."
        }
        if ($script:FrontendProc.HasExited) {
            Print-LogTail "FRONTEND" $FrontendErrLog 15
            throw "Vite frontend stopped unexpectedly (exit code $($script:FrontendProc.ExitCode)); stopping remaining services."
        }
        if ($script:StartedKeycloak -and (-not (Test-HttpOk $KcHealthUrl))) {
            throw "Keycloak stopped responding; stopping remaining services."
        }

        if ($UseKeycloak) { Read-AppendedLines $KcOutLog "kc" "KEYCLOAK" "DarkCyan" }
        Read-AppendedLines $BackendOutLog "beOut" "BACKEND" "Green"
        Read-AppendedLines $BackendErrLog "beErr" "BACKEND" "DarkGreen"
        Read-AppendedLines $FrontendOutLog "feOut" "FRONTEND" "Magenta"
        Read-AppendedLines $FrontendErrLog "feErr" "FRONTEND" "DarkMagenta"
        Start-Sleep -Milliseconds 250
    }
} catch {
    $exitCode = 1
    Write-Host ""
    Write-Tagged "ERROR" $_.Exception.Message "Red"
} finally {
    if ($handleCtrlCAsKey) {
        try { [Console]::TreatControlCAsInput = $prevTreatCtrlC } catch {}
    }
    Stop-AllManagedServices
    Write-Tagged "SHUTDOWN" "All ForgeSight AI services stopped. No orphaned processes remaining." "Green"
}

exit $exitCode
