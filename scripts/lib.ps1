# Shared helpers for the V.O.I.D. PowerShell scripts. Dot-source: . "$PSScriptRoot\lib.ps1"
$ErrorActionPreference = 'Stop'
# Native tools write progress to stderr; that must not abort the script.
$PSNativeCommandUseErrorActionPreference = $false
$script:Root = Split-Path -Parent $PSScriptRoot
$script:DataDir = Join-Path $env:LOCALAPPDATA 'VOID'
$script:RunDir = Join-Path $script:DataDir 'run'
$script:LogDir = Join-Path $script:DataDir 'logs'
$script:Compose = Join-Path $script:Root 'infra\compose.yaml'
$script:Python = Join-Path $script:Root '.venv\Scripts\python.exe'
$script:NodeMin = [version]'24.16.0'

function Write-Step([string]$Text) { Write-Host "== $Text" -ForegroundColor Cyan }
function Write-Ok([string]$Text) { Write-Host "  ok    $Text" -ForegroundColor Green }
function Write-Warn2([string]$Text) { Write-Host "  warn  $Text" -ForegroundColor Yellow }
function Write-Bad([string]$Text) { Write-Host "  FAIL  $Text" -ForegroundColor Red }

function Test-Command([string]$Name) { [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

# What the pinned OpenClaw runtime runs on: Node 24 from 24.16, or 26.1 and newer. Node 25 is not supported.
function Test-NodeVersion {
    if (-not (Test-Command 'node')) { return $false }
    $v = [version]((node --version).TrimStart('v'))
    return ($v -ge $script:NodeMin -and $v.Major -eq 24) -or $v -ge [version]'26.1.0'
}

function Get-VoidSecret([string]$Name) {
    $value = & $script:Python -m void.secrets get $Name 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $value) { throw "Secret '$Name' is missing; run scripts\setup.ps1" }
    return $value
}

function New-RandomToken {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

# Runs docker compose with the DB password present only in this process for the duration of the call.
function Invoke-Compose([string[]]$Arguments) {
    $env:VOID_DB_PASSWORD = Get-VoidSecret 'db-password'
    try { & docker compose -f $script:Compose @Arguments } finally { Remove-Item Env:VOID_DB_PASSWORD -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw "docker compose $($Arguments -join ' ') failed" }
}

function Test-Postgres {
    $state = docker inspect -f '{{.State.Health.Status}}' void-postgres-1 2>$null
    return ($LASTEXITCODE -eq 0 -and $state -eq 'healthy')
}

function Wait-Http([string]$Url, [int]$TimeoutSec = 60) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try { Invoke-RestMethod -Uri $Url -TimeoutSec 3 | Out-Null; return $true } catch { Start-Sleep -Milliseconds 500 }
    }
    return $false
}

function Test-PortListening([int]$Port) {
    [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Test-Ollama {
    try {
        Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

function Start-OllamaIfNeeded {
    if (Test-Ollama) { return $true }
    # Prefer keeping models resident — VOID also passes keep_alive=24h on every warm/chat.
    $env:OLLAMA_KEEP_ALIVE = '24h'
    $ollamaApp = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
    if (Test-Path $ollamaApp) {
        Start-Process -FilePath $ollamaApp -WindowStyle Minimized
    } elseif (Test-Command 'ollama') {
        Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
    } else {
        return $false
    }
    return (Wait-Http 'http://127.0.0.1:11434/api/tags' 60)
}

# Load the owner's preferred model into VRAM while the database and API come up.
# From a slow disk the first chat otherwise waits minutes.
function Get-PreferredModel([string]$Fallback = 'gemma4:12b') {
    $pref = Join-Path $env:LOCALAPPDATA 'VOID\preferred-model.txt'
    if (-not (Test-Path -LiteralPath $pref)) { return $Fallback }
    $name = (Get-Content -LiteralPath $pref -Raw -ErrorAction SilentlyContinue).Trim()
    if ($name -match '^(gemma4:12b|qwen3:8b|qwen3:14b)$') { return $name }
    return $Fallback
}

# Same folder as electron.exe (needs electron.asar / resources). Renamed so the taskbar says V.O.I.D.
function Get-VoidDesktopExe {
    $dist = Join-Path $script:Root 'node_modules\electron\dist'
    $electron = Join-Path $dist 'electron.exe'
    $voidExe = Join-Path $dist 'VOID.exe'
    if (-not (Test-Path -LiteralPath $electron)) { throw "Electron is missing at $electron" }
    $needCopy = -not (Test-Path -LiteralPath $voidExe)
    if (-not $needCopy) {
        $needCopy = (Get-Item -LiteralPath $electron).LastWriteTimeUtc -gt (Get-Item -LiteralPath $voidExe).LastWriteTimeUtc
    }
    if ($needCopy) {
        Copy-Item -LiteralPath $electron -Destination $voidExe -Force
    }
    return $voidExe
}

function Start-ModelWarmup([string]$Model = '') {
    if (-not (Test-Ollama)) { return }
    if (-not $Model) { $Model = Get-PreferredModel }
    New-Item -ItemType Directory -Force -Path $script:LogDir | Out-Null
    # Same ctx as void.runtime.assistant.CONTEXT_TOKENS (12k) — mismatched ctx forces a full reload.
    $payload = '{"model":"' + $Model + '","keep_alive":"24h","prompt":"","stream":false,"options":{"num_ctx":12288}}'
    $tmp = Join-Path $env:TEMP ('void-warm-' + [guid]::NewGuid().ToString('n') + '.json')
    Set-Content -Path $tmp -Value $payload -Encoding ASCII
    $log = Join-Path $script:LogDir 'model-warm.log'
    Start-Process -FilePath 'curl.exe' -WindowStyle Hidden -ArgumentList @(
        '-sS', '-X', 'POST', 'http://127.0.0.1:11434/api/generate',
        '-H', 'Content-Type: application/json',
        '--data-binary', "@$tmp",
        '--max-time', '600',
        '-o', $log
    ) | Out-Null
    Write-Ok "loading $Model in the background (12k ctx, keep 24h)"
}
