<#
.SYNOPSIS
Starts the local ForgeSight AI Keycloak development server on 127.0.0.1:8180.
#>
[CmdletBinding()]
param(
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$KcHome = Join-Path $RepoRoot ".tools\keycloak"
$KcBat = Join-Path $KcHome "bin\kc.bat"
$PidFile = Join-Path $KcHome "keycloak.pid"
$OutLog = Join-Path $KcHome "keycloak.stdout.log"
$ErrLog = Join-Path $KcHome "keycloak.stderr.log"
$SecretsEnvFile = Join-Path $RepoRoot ".env.keycloak.local"
$HealthUrl = "http://127.0.0.1:9000/health/ready"
$DiscoveryUrl = "http://127.0.0.1:8180/realms/master/.well-known/openid-configuration"

if (-not (Test-Path $KcBat)) {
    throw "Keycloak binary not found at $KcBat. Install Keycloak into .tools/keycloak first."
}

# Normalize JAVA_HOME so kc.bat finds $JAVA_HOME\bin\java.exe cleanly
$JavaExe = $null
if ($env:JAVA_HOME) {
    $Candidate = $env:JAVA_HOME.TrimEnd('\', '/')
    if ($Candidate.EndsWith('\bin') -or $Candidate.EndsWith('/bin')) {
        $Candidate = Split-Path -Parent $Candidate
    }
    if (Test-Path (Join-Path $Candidate "bin\java.exe")) {
        $env:JAVA_HOME = $Candidate
        $JavaExe = Join-Path $Candidate "bin\java.exe"
    }
}
if (-not $JavaExe) {
    $FoundJava = Get-Command java.exe -ErrorAction SilentlyContinue
    if ($FoundJava) {
        $JavaHomeDir = Split-Path -Parent (Split-Path -Parent $FoundJava.Source)
        if (Test-Path (Join-Path $JavaHomeDir "bin\java.exe")) {
            $env:JAVA_HOME = $JavaHomeDir
            $JavaExe = Join-Path $JavaHomeDir "bin\java.exe"
        }
    }
}
if (-not $JavaExe) {
    throw "Java runtime not found. Set JAVA_HOME to the JDK root directory."
}

function Test-KeycloakReady {
    try {
        $healthResp = Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 2
        if ($healthResp.StatusCode -ne 200) {
            return $false
        }
        $discResp = Invoke-WebRequest -Uri $DiscoveryUrl -UseBasicParsing -TimeoutSec 2
        return ($discResp.StatusCode -eq 200)
    } catch {
        return $false
    }
}

if (Test-KeycloakReady) {
    Write-Output "Keycloak is already running and ready at http://127.0.0.1:8180"
    exit 0
}

# Load bootstrap variables cleanly from ignored .env.keycloak.local without printing secrets
if (Test-Path $SecretsEnvFile) {
    Get-Content $SecretsEnvFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $key = $parts[0].Trim()
            $val = $parts[1].Trim()
            if ($key -in @("KC_BOOTSTRAP_ADMIN_USERNAME", "KC_BOOTSTRAP_ADMIN_PASSWORD")) {
                [Environment]::SetEnvironmentVariable($key, $val, "Process")
            }
        }
    }
}

$KcArgs = @(
    "start-dev",
    "--http-host=127.0.0.1",
    "--http-port=8180",
    "--http-management-host=127.0.0.1",
    "--http-management-port=9000",
    "--health-enabled=true",
    "--hostname=http://127.0.0.1:8180"
)

$EmptyStdin = Join-Path $KcHome "keycloak.stdin.empty"
if (-not (Test-Path $EmptyStdin)) {
    [System.IO.File]::WriteAllBytes($EmptyStdin, [byte[]]@())
}

$Proc = Start-Process -FilePath "cmd.exe" `
    -ArgumentList (@("/c", "`"$KcBat`"") + $KcArgs) `
    -WorkingDirectory $KcHome `
    -RedirectStandardInput $EmptyStdin `
    -RedirectStandardOutput $OutLog `
    -RedirectStandardError $ErrLog `
    -WindowStyle Hidden `
    -PassThru

$Proc.Id | Set-Content -Path $PidFile -Encoding ASCII

# Clear bootstrap secrets from current process memory immediately after child spawn
[Environment]::SetEnvironmentVariable("KC_BOOTSTRAP_ADMIN_PASSWORD", $null, "Process")

$Deadline = (Get-Date).AddSeconds($TimeoutSeconds)
while ((Get-Date) -lt $Deadline) {
    if ($Proc.HasExited) {
        throw "Keycloak process exited unexpectedly with code $($Proc.ExitCode). Inspect $ErrLog and $OutLog."
    }
    if (Test-KeycloakReady) {
        $listenerLine = netstat -ano -p tcp | Where-Object {
            $_ -match '^\s*TCP\s+127\.0\.0\.1:8180\s+\S+\s+LISTENING\s+\d+\s*$'
        } | Select-Object -First 1
        if ($listenerLine -match '(\d+)\s*$') {
            [int]$listenerPid = $Matches[1]
            $listenerPid | Set-Content -Path $PidFile -Encoding ASCII
        }
        Write-Output "Keycloak started locally (PID $($Proc.Id)) on http://127.0.0.1:8180 (Health: $HealthUrl)"
        exit 0
    }
    Start-Sleep -Seconds 2
}

throw "Timed out after $TimeoutSeconds seconds waiting for Keycloak readiness at $HealthUrl"
