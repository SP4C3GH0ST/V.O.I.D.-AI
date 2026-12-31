<#
.SYNOPSIS
  One-time (and repeatable) V.O.I.D. setup: dependencies, secrets, database, migrations, desktop build.
.DESCRIPTION
  Idempotent. Secrets are generated into Windows Credential Manager (service "VOID") and never printed.
  Does not change system settings, execution policy or anything outside the repository, Credential Manager,
  %LOCALAPPDATA%\VOID and the void-pgdata Docker volume.
#>
[CmdletBinding()]
param([switch]$SkipDesktopBuild)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root

Write-Step 'Prerequisites'
foreach ($cmd in 'node', 'npm', 'uv', 'docker', 'ollama') {
    if (-not (Test-Command $cmd)) { throw "Missing prerequisite: $cmd (see docs\OPERATIONS.md)" }
}
$node = (node --version).TrimStart('v')
if (-not (Test-NodeVersion)) { throw "Node 24.16+ or 26.1+ is required; found $node" }
docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) { throw 'Docker is not running. Start Docker Desktop and retry.' }
Write-Ok "node $node, uv, docker, ollama"

Write-Step 'Python environment (uv, Python 3.12)'
uv sync --frozen
if ($LASTEXITCODE -ne 0) { throw 'uv sync failed' }

Write-Step 'JavaScript workspaces'
npm ci --no-audit --no-fund
if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' }
if (-not (Test-Path 'node_modules\electron\dist\electron.exe')) {
    # Electron's own installer downloads the pinned release and verifies it against its checksums.json.
    node node_modules\electron\install.js
    if (-not (Test-Path 'node_modules\electron\dist\electron.exe')) { throw 'Electron binary download failed' }
}

Write-Step 'OpenClaw runtime (pinned)'
npm ci --prefix runtime\openclaw --no-audit --no-fund
if ($LASTEXITCODE -ne 0) { throw 'OpenClaw install failed' }
$version = node runtime\openclaw\node_modules\openclaw\openclaw.mjs --version
Write-Ok $version

Write-Step 'Secrets (Windows Credential Manager)'
foreach ($name in 'db-password', 'openclaw-gateway-token') {
    & $script:Python -m void.secrets ensure $name
    if ($LASTEXITCODE -ne 0) { throw "Could not create secret $name" }
    Write-Ok "$name present"
}

Write-Step 'PostgreSQL + pgvector (loopback only)'
New-Item -ItemType Directory -Force $script:LogDir | Out-Null
$null = Start-Database
Write-Ok 'database healthy'

Write-Step 'Migrations'
$env:VOID_DB_PASSWORD = Get-VoidSecret 'db-password'
try {
    & $script:Python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'migration of void failed' }
    & $script:Python -m alembic -x db=void_test upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'migration of void_test failed' }
} finally { Remove-Item Env:VOID_DB_PASSWORD -ErrorAction SilentlyContinue }
Write-Ok 'void and void_test at head'

Write-Step 'Local models'
foreach ($m in Get-ModelAdvice) {
    if ($m.installed) { Write-Ok "$($m.name) is here (for: $($m.why))" }
    elseif ($m.needed) { Write-Warn2 "$($m.name) is missing: run 'ollama pull $($m.name)'" }
    else { Write-Host "  $($m.name) would help here (for: $($m.why)): 'ollama pull $($m.name)'" }
}

if (-not $SkipDesktopBuild) {
    Write-Step 'Desktop build'
    npm run contracts
    if ($LASTEXITCODE -ne 0) { throw 'contract generation failed' }
    npm run build -w @void/desktop
    if ($LASTEXITCODE -ne 0) { throw 'desktop build failed' }
}

Write-Host "`nSetup complete. Start V.O.I.D. with: powershell -ExecutionPolicy RemoteSigned -File scripts\dev.ps1" -ForegroundColor Green
