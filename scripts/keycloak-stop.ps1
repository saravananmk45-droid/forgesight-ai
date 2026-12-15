<#
.SYNOPSIS
Stops the local ForgeSight AI Keycloak development server started by keycloak-start.ps1.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$KcHome = Join-Path $RepoRoot ".tools\keycloak"
$PidFile = Join-Path $KcHome "keycloak.pid"
$Stopped = @()

if (Test-Path $PidFile) {
    $PidRaw = (Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1)
    if ($PidRaw -and ($PidRaw -match '^\d+$')) {
        $TargetPid = [int]$PidRaw
        # Stop child Java processes spawned by cmd.exe kc.bat launcher
        $Children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $TargetPid" -ErrorAction SilentlyContinue
        foreach ($Child in $Children) {
            Stop-Process -Id $Child.ProcessId -Force -ErrorAction SilentlyContinue
            $Stopped += $Child.ProcessId
        }
        Stop-Process -Id $TargetPid -Force -ErrorAction SilentlyContinue
        $Stopped += $TargetPid
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

# Clean up any leftover java process running out of .tools\keycloak
$KcNeedle = $KcHome.ToLowerInvariant()
Get-CimInstance Win32_Process -Filter "Name = 'java.exe'" -ErrorAction SilentlyContinue | ForEach-Object {
    if ($_.CommandLine -and $_.CommandLine.ToLowerInvariant().Contains($KcNeedle)) {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        $Stopped += $_.ProcessId
    }
}

# kc.bat can exit after launching Java, so the PID file may no longer identify
# the process that owns the local Keycloak listener. Resolve that listener by
# its dedicated loopback port and verify the Keycloak discovery response first.
$Discovery = $null
try {
    $request = [System.Net.HttpWebRequest]::Create("http://127.0.0.1:8180/realms/master/.well-known/openid-configuration")
    $request.Proxy = $null
    $request.Timeout = 2000
    $response = $request.GetResponse()
    $reader = New-Object System.IO.StreamReader($response.GetResponseStream())
    $Discovery = $reader.ReadToEnd() | ConvertFrom-Json
    $reader.Dispose()
    $response.Close()
} catch {
    $Discovery = $null
}
if ($Discovery -and $Discovery.issuer -eq "http://127.0.0.1:8180/realms/master") {
    $listenerLines = netstat -ano -p tcp | Where-Object {
        $_ -match '^\s*TCP\s+127\.0\.0\.1:8180\s+\S+\s+LISTENING\s+(\d+)\s*$'
    }
    foreach ($line in $listenerLines) {
        if ($line -match '(\d+)\s*$') {
            $listenerPid = [int]$Matches[1]
            Stop-Process -Id $listenerPid -Force -ErrorAction SilentlyContinue
            $Stopped += $listenerPid
        }
    }
}

$UniqueStopped = $Stopped | Select-Object -Unique
if ($UniqueStopped.Count -gt 0) {
    Write-Output "Stopped local Keycloak processes: $($UniqueStopped -join ', ')"
} else {
    Write-Output "No running local Keycloak process found."
}
