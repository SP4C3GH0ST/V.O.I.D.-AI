<#
.SYNOPSIS
  Read-only health report for a V.O.I.D. installation. Exits 1 if anything required is missing.
.DESCRIPTION
  Never prints secret values; only whether they exist. Changes nothing.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root
$failures = 0
function Check([string]$Name, [scriptblock]$Test, [string]$Fix, [switch]$Optional) {
    $result = $null
    try { $result = & $Test } catch { $result = $false }
    if ($result) { Write-Ok "$Name$(if ($result -is [string]) { ": $result" })" }
    elseif ($Optional) { Write-Warn2 "$Name - $Fix" }
    else { Write-Bad "$Name - $Fix"; $script:failures++ }
}

Write-Step 'Toolchain'
Check 'node' { if (Test-NodeVersion) { (node --version) } } 'install Node 24.16+ or 26.1+'
Check 'uv' { (uv --version) } 'install uv'
Check 'python venv (3.12)' { if (Test-Path $script:Python) { (& $script:Python --version) } } 'run scripts\setup.ps1'
Check 'electron binary' { Test-Path 'node_modules\electron\dist\electron.exe' } 'run scripts\setup.ps1'
Check 'desktop build' { Test-Path 'apps\desktop\dist-electron\main.js' } 'run npm run build -w @void/desktop'
Check 'openclaw (pinned 2026.12.17)' { $v = node runtime\openclaw\node_modules\openclaw\openclaw.mjs --version 2>$null; if ($v -match '2026\.12\.17') { $v } } 'run scripts\setup.ps1'

Write-Step 'Services'
Check 'docker engine' { docker info --format '{{.ServerVersion}}' 2>$null } 'start Docker Desktop'
Check 'postgres container healthy' { Test-Postgres } 'run scripts\dev.ps1 (starts it) or scripts\setup.ps1'
Check 'postgres bound to loopback only' {
    $ports = docker port $script:DbContainer 5432 2>$null
    $ports -and -not ($ports | Where-Object { $_ -notmatch '^127\.0\.0\.1:' })
} 'compose must publish it on 127.0.0.1 only'
Check 'postgres reachable' { $p = Get-DatabasePort; if ($p) { "127.0.0.1:$p" } } 'close V.O.I.D. and start it again; it picks a free port'
Check 'ollama reachable' { (Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 3).version } 'start the Ollama app'
Check 'model gemma4:12b' { (ollama list 2>$null) -match 'gemma4:12b' } 'ollama pull gemma4:12b'
Check 'model qwen3:8b (on demand)' { (ollama list 2>$null) -match 'qwen3:8b' } 'ollama pull qwen3:8b' -Optional
Check 'model qwen3:14b (on demand)' { (ollama list 2>$null) -match 'qwen3:14b' } 'ollama pull qwen3:14b' -Optional

Write-Step 'Secrets (presence only)'
foreach ($name in 'db-password', 'openclaw-gateway-token') {
    Check $name { & $script:Python -m void.secrets get $name *> $null; $LASTEXITCODE -eq 0 } 'run scripts\setup.ps1'
}

Write-Step 'Ports'
Check 'api port 8765' { if (Test-PortListening 8765) { 'in use (VOID already running?)' } else { 'free' } } ''
Check 'gateway port 18789' { if (Test-PortListening 18789) { 'in use (VOID already running?)' } else { 'free' } } ''

Write-Host ''
if ($failures) { Write-Host "$failures required check(s) failed." -ForegroundColor Red; exit 1 }
Write-Host 'All required checks passed.' -ForegroundColor Green
