<#
.SYNOPSIS
Compiles the local ForgeSight Keycloak credential-verification SPI and deploys it to .tools/keycloak/providers.
#>
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SpiRoot = Join-Path $RepoRoot "keycloak\spi"
$KcMainLib = Join-Path $RepoRoot ".tools\keycloak\lib\lib\main"
$ProvidersDir = Join-Path $RepoRoot ".tools\keycloak\providers"
$BuildDir = Join-Path $RepoRoot ".tools\run\spi-build"

$JavaBin = $null
if ($env:JAVA_HOME) {
    $Candidate = $env:JAVA_HOME.TrimEnd('\', '/')
    if ($Candidate.EndsWith('\bin') -or $Candidate.EndsWith('/bin')) { $Candidate = Split-Path -Parent $Candidate }
    if (Test-Path (Join-Path $Candidate "bin\javac.exe")) { $JavaBin = Join-Path $Candidate "bin" }
}
if (-not $JavaBin) {
    $JavacCmd = Get-Command javac.exe -ErrorAction Stop
    $JavaBin = Split-Path -Parent $JavacCmd.Source
}

$JavacExe = Join-Path $JavaBin "javac.exe"
$JarExe = Join-Path $JavaBin "jar.exe"

if (Test-Path $BuildDir) { Remove-Item $BuildDir -Recurse -Force }
New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
New-Item -ItemType Directory -Path $ProvidersDir -Force | Out-Null

$Classpath = Join-Path $KcMainLib "*"
$Sources = Get-ChildItem -Path (Join-Path $SpiRoot "src\main\java") -Recurse -Filter "*.java" | ForEach-Object { $_.FullName }

& $JavacExe --release 21 -encoding UTF-8 -cp $Classpath -d $BuildDir @Sources
if ($LASTEXITCODE -ne 0) { throw "SPI javac compilation failed ($LASTEXITCODE)" }

Copy-Item -Path (Join-Path $SpiRoot "src\main\resources\*") -Destination $BuildDir -Recurse -Force
$OutJar = Join-Path $ProvidersDir "forgesight-auth-spi.jar"
& $JarExe --create --file $OutJar -C $BuildDir .
if ($LASTEXITCODE -ne 0) { throw "SPI jar creation failed ($LASTEXITCODE)" }

Remove-Item $BuildDir -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "KEYCLOAK_SPI_BUILT=$OutJar"
