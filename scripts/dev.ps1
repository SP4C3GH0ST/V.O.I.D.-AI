<#
.SYNOPSIS
  Start V.O.I.D. for local use: database, API (which supervises OpenClaw), then the desktop shell.
.DESCRIPTION
  A fresh owner token is generated for every launch and handed to the API and the desktop main process
  through their environments only. Closing the window (or Ctrl+C here) shuts the API down gracefully;
  the OpenClaw gateway always exits with the API.
.PARAMETER Fixture
  Use the labelled fixture runtime instead of OpenClaw (no model is called; the UI shows FIXTURE MODE).
.PARAMETER NoBuild
  Skip rebuilding the desktop shell.
#>
[CmdletBinding()]
param([switch]$Fixture, [switch]$NoBuild)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root
New-Item -ItemType Directory -Force $script:RunDir, $script:LogDir | Out-Null
$pidFile = Join-Path $script:RunDir 'dev.json'
$apiUrl = 'http://127.0.0.1:8765'

# A previous session that died without cleanup leaves a PID file; stop only processes that are still ours.
if (Test-Path $pidFile) {
    $old = Get-Content $pidFile -Raw | ConvertFrom-Json
    foreach ($p in @($old.api, $old.desktop)) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$p" -ErrorAction SilentlyContinue
        if ($proc -and $proc.CommandLine -match 'services\.api|electron') {
            Write-Warn2 "stopping leftover VOID process $p"
            Stop-Process -Id $p -Force -ErrorAction SilentlyContinue
        }
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}
if (Test-PortListening 8765) { throw 'Port 8765 is in use. Is V.O.I.D. already running?' }

Write-Step 'Database'
Write-Ok "postgres healthy on 127.0.0.1:$(Start-Database)"
if (-not $Fixture) {
    Write-Step 'Ollama'
    if (-not (Start-OllamaIfNeeded)) { throw 'Ollama is not reachable on 127.0.0.1:11434.' }
    Write-Ok 'ollama reachable on 127.0.0.1:11434'
    # Kick Gemma off before migrations so loading overlaps with schema work.
    Start-ModelWarmup
}
$env:VOID_DB_PASSWORD = Get-VoidSecret 'db-password'
try {
    # Alembic logs progress on stderr, which PowerShell 5.1 would treat as a failure.
    $ErrorActionPreference = 'Continue'
    & $script:Python -m alembic upgrade head *> (Join-Path $script:LogDir 'migrate.log')
    if ($LASTEXITCODE -ne 0) { throw "database migration failed; see $script:LogDir\migrate.log" }
} finally {
    $ErrorActionPreference = 'Stop'
    Remove-Item Env:VOID_DB_PASSWORD -ErrorAction SilentlyContinue
}
Write-Ok 'schema up to date'

if (-not $NoBuild) {
    Write-Step 'Desktop build'
    npm run build -w @void/desktop *> (Join-Path $script:LogDir 'desktop-build.log')
    if ($LASTEXITCODE -ne 0) { throw "desktop build failed; see $script:LogDir\desktop-build.log" }
    Write-Ok 'built'
}

$token = New-RandomToken
$api = $null
$desktop = $null
try {
    Write-Step "API ($(if ($Fixture) { 'FIXTURE runtime' } else { 'local model with tools' }))"
    $env:VOID_API_TOKEN = $token
    $env:VOID_RUNTIME = if ($Fixture) { 'fixture' } else { 'assistant' }
    $api = Start-Process -PassThru -WindowStyle Hidden -FilePath $script:Python -ArgumentList '-m', 'services.api' `
        -RedirectStandardOutput (Join-Path $script:LogDir 'api.out.log') -RedirectStandardError (Join-Path $script:LogDir 'api.log')
    Remove-Item Env:VOID_RUNTIME
    if (-not (Wait-Http "$apiUrl/healthz" 60)) { throw "API did not start; see $script:LogDir\api.log" }
    Write-Ok "listening on $apiUrl (pid $($api.Id))"

    Write-Step 'Desktop'
    $voidExe = Get-VoidDesktopExe
    $env:VOID_API_URL = $apiUrl
    $desktop = Start-Process -PassThru -FilePath $voidExe -ArgumentList "`"$(Join-Path $script:Root 'apps\desktop')`""
    Remove-Item Env:VOID_API_TOKEN, Env:VOID_API_URL
    @{ api = $api.Id; desktop = $desktop.Id; started = (Get-Date).ToString('o') } | ConvertTo-Json | Set-Content $pidFile
    Write-Ok "window open (pid $($desktop.Id)). Close it to stop V.O.I.D."
    $desktop.WaitForExit()
}
finally {
    Remove-Item Env:VOID_API_TOKEN, Env:VOID_API_URL, Env:VOID_RUNTIME -ErrorAction SilentlyContinue
    if ($desktop -and -not $desktop.HasExited) { Stop-Process -Id $desktop.Id -ErrorAction SilentlyContinue }
    if ($api -and -not $api.HasExited) {
        Write-Step 'Stopping API'
        try {
            Invoke-RestMethod -Method Post "$apiUrl/v1/system/shutdown" -Headers @{ Authorization = "Bearer $token" } -TimeoutSec 5 | Out-Null
        } catch { Write-Warn2 'graceful shutdown request failed' }
        if (-not $api.WaitForExit(20000)) {
            Write-Warn2 'API did not exit in time; terminating (the gateway exits with it)'
            Stop-Process -Id $api.Id -Force -ErrorAction SilentlyContinue
        }
        Write-Ok 'stopped'
    }
    Remove-Item $pidFile -ErrorAction SilentlyContinue
    $token = $null
    # Chosen in the window: "Update now" or "When I close V.O.I.D."
    if (-not $Fixture -and (Test-Path -LiteralPath (Join-Path $script:DataDir 'update\plan.json')) -and -not (Test-WindowsEnding)) {
        Write-Step 'Update'
        Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList '-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "`"$PSScriptRoot\update.ps1`""
    }
}
