# Shared helpers for the V.O.I.D. PowerShell scripts. Dot-source: . "$PSScriptRoot\lib.ps1"
$ErrorActionPreference = 'Stop'
# Native tools write progress to stderr; that must not abort the script.
$PSNativeCommandUseErrorActionPreference = $false
$script:Root = Split-Path -Parent $PSScriptRoot
$script:DataDir = Join-Path $env:LOCALAPPDATA 'VOID'
$script:RunDir = Join-Path $script:DataDir 'run'
$script:LogDir = Join-Path $script:DataDir 'logs'
$script:Compose = Join-Path $script:Root 'infra\compose.yaml'
$script:Project = 'void'
$script:DbContainer = 'void-postgres-1'
$script:Python = Join-Path $script:Root '.venv\Scripts\python.exe'
$script:NodeMin = [version]'24.16.0'
$script:UpdateMutex = 'Local\VOID-update'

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
    $ErrorActionPreference = 'Continue'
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
    $ErrorActionPreference = 'Continue'
    try { & docker compose -p $script:Project -f $script:Compose @Arguments } finally { Remove-Item Env:VOID_DB_PASSWORD -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw "docker compose $($Arguments -join ' ') failed" }
}

function Test-Postgres {
    $ErrorActionPreference = 'Continue'  # In here only: PowerShell 5.1 takes any line on stderr for a failure.
    $state = docker inspect -f '{{.State.Health.Status}}' $script:DbContainer 2>$null
    return ($LASTEXITCODE -eq 0 -and $state -eq 'healthy')
}

function Test-PortAnswers([int]$Port) {
    $client = New-Object Net.Sockets.TcpClient
    try { return $client.ConnectAsync('127.0.0.1', $Port).Wait(2000) -and $client.Connected } catch { return $false } finally { $client.Dispose() }
}

# False when another program has the port, or when Windows has reserved it.
function Test-PortFree([int]$Port) {
    $listener = New-Object Net.Sockets.TcpListener ([Net.IPAddress]::Loopback), $Port
    try { $listener.Start(); return $true } catch { return $false } finally { $listener.Stop() }
}

# The port the running database can really be reached on, or 0. After a restart of the PC, Docker can bring the
# container back without its port, because Windows hands out blocks of high ports to other services at every boot.
function Get-DatabasePort {
    if (-not (Test-Postgres)) { return 0 }
    $ErrorActionPreference = 'Continue'
    $said = docker port $script:DbContainer 5432 2>$null | Select-Object -First 1
    if ("$said" -match ':(\d+)$' -and (Test-PortAnswers ([int]$Matches[1]))) { return [int]$Matches[1] }
    return 0
}

# Starts the database when it is not reachable and tells this process and its children where it is.
# The data lives in a volume of its own, so making the container again keeps all of it.
function Start-Database {
    $port = Get-DatabasePort
    if (-not $port) {
        # Below 49152, where Windows does not reserve blocks. The last one is where older versions had it.
        $port = 25432, 25433, 35432, 15432, 55432 | Where-Object { Test-PortFree $_ } | Select-Object -First 1
        if (-not $port) { throw 'No free port was found for the database.' }
        $env:VOID_DB_PORT = "$port"
        Invoke-Compose @('up', '-d', '--force-recreate', '--wait')
        if (-not (Test-PortAnswers $port)) { throw "The database is running but cannot be reached on port $port." }
    }
    $env:VOID_DB_PORT = "$port"
    return $port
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

# True while update.ps1 is at work.
function Test-Updating {
    $held = $null
    if (-not [Threading.Mutex]::TryOpenExisting($script:UpdateMutex, [ref]$held)) { return $false }
    $held.Dispose()
    return $true
}

# True while Windows itself is going down. Then nothing new is begun.
function Test-WindowsEnding {
    Add-Type -Namespace Void -Name Session -MemberDefinition '[DllImport("user32.dll")] public static extern int GetSystemMetrics(int index);'
    return [Void.Session]::GetSystemMetrics(0x2000) -ne 0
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
    # From a slow drive a large model takes longer than the five minutes Ollama waits by itself.
    if (-not $env:OLLAMA_LOAD_TIMEOUT) { $env:OLLAMA_LOAD_TIMEOUT = '20m' }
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

# What V.O.I.D. told Ollama last time: the talking model of this PC, with the settings it is tuned to.
function Get-WarmOrder {
    $file = Join-Path $env:LOCALAPPDATA 'VOID\warm-model.json'
    if (-not (Test-Path -LiteralPath $file)) { return $null }
    try {
        $order = Get-Content -LiteralPath $file -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
        if ($order.model -match '^[\w./:-]{1,160}$' -and $order.options.num_ctx) { return $order }
    } catch { Write-Verbose "no warm order: $_" }
    return $null
}

# Which models suit this PC: { name, gb, why, needed, installed, licence }. Empty until setup.ps1 has run.
function Get-ModelAdvice {
    if (-not (Test-Path -LiteralPath $script:Python)) { return @() }
    Push-Location $script:Root
    try { return @(& $script:Python -m void.models | ForEach-Object { $_ | ConvertFrom-Json }) } finally { Pop-Location }
}

# Models that came out after the ones V.O.I.D. was tried with, and fit this PC. Nothing when the library is out of reach.
function Get-NewModels {
    $table = Join-Path ([IO.Path]::GetTempPath()) "void-models-$PID.tsv"
    $facts = "$table.ini"
    Push-Location $script:Root
    try {
        [IO.File]::WriteAllLines($table, @(& $script:Python -m void.models.table))
        & "$PSScriptRoot\check-pc.ps1" -Facts $facts *> $null
        $pc = Get-Content -LiteralPath $facts -Raw
        $size = @{}
        foreach ($what in 'card_gb', 'memory_gb') { $size[$what] = if ($pc -match "(?m)^$what=([\d.]+)") { [double]$Matches[1] } else { 0 } }
        return @(& "$PSScriptRoot\new-models.ps1" -Table $table -Card $size.card_gb -Memory $size.memory_gb | ConvertFrom-Csv -Delimiter "`t")
    } catch { return @() } finally { Pop-Location; Remove-Item -LiteralPath $table, $facts -ErrorAction SilentlyContinue }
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
    $order = if ($Model) { $null } else { Get-WarmOrder }
    if ($order.then) {
        # The large model can still be on the graphics card from before. Then nothing has to be loaded.
        try {
            $now = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/ps' -TimeoutSec 3
            if (@($now.models.name) -contains $order.then) { Write-Ok "$($order.then) is loaded"; return }
        } catch { Write-Verbose "Ollama did not say what is loaded: $_" }
    }
    if (-not $Model) { $Model = if ($order) { $order.model } else { Get-PreferredModel } }
    New-Item -ItemType Directory -Force -Path $script:LogDir | Out-Null
    # Same ctx as void.runtime.assistant.CONTEXT_TOKENS (12k) — mismatched ctx forces a full reload.
    $payload = if ($order) { $order | ConvertTo-Json -Compress -Depth 5 }
    else { '{"model":"' + $Model + '","keep_alive":"24h","prompt":"","stream":false,"options":{"num_ctx":12288}}' }
    # One file, written again each time: curl reads it after this script has moved on, so nobody could delete it.
    $body = Join-Path $script:LogDir 'model-warm.json'
    Set-Content -LiteralPath $body -Value $payload -Encoding ASCII
    $log = Join-Path $script:LogDir 'model-warm.log'
    Start-Process -FilePath 'curl.exe' -WindowStyle Hidden -ArgumentList @(
        '-sS', '-X', 'POST', 'http://127.0.0.1:11434/api/generate',
        # Start-Process does not quote what holds a space, and a Windows user name may hold one.
        '-H', '"Content-Type: application/json"',
        '--data-binary', "`"@$body`"",
        '--max-time', '600',
        '-o', "`"$log`""
    ) | Out-Null
    # V.O.I.D. reads a large model into the memory first. This one is on its way already, so it leaves it alone.
    $env:VOID_WARMING = $Model
    Write-Ok "loading $Model in the background (keep 24h)"
}
