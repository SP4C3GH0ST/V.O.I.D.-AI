<#
.SYNOPSIS
  One-time (and repeatable) V.O.I.D. setup: dependencies, secrets, database, migrations, desktop build.
.PARAMETER FilesOnly
  Only the packages and the window, without secrets, database and models. For try-package.ps1 on a PC without Docker.
.DESCRIPTION
  Idempotent. Secrets are generated into Windows Credential Manager (service "VOID") and never printed.
  Does not change system settings, execution policy or anything outside the repository, Credential Manager,
  %LOCALAPPDATA%\VOID and the void-pgdata Docker volume.
#>
[CmdletBinding()]
param([switch]$SkipDesktopBuild, [switch]$FilesOnly)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root

Write-Step 'Prerequisites'
foreach ($cmd in @('node', 'npm', 'uv') + $(if (-not $FilesOnly) { 'docker', 'ollama' })) {
    if (-not (Test-Command $cmd)) { throw "Missing prerequisite: $cmd (see docs\OPERATIONS.md)" }
}
$node = (node --version).TrimStart('v')
if (-not (Test-NodeVersion)) { throw "Node 24.16+ or 26.1+ is required; found $node" }
if (-not $FilesOnly) {
    docker info --format '{{.ServerVersion}}' *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Docker is not running. Start Docker Desktop and retry.' }
}
Write-Ok "node $node and the other programs"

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

# Before the database: after a fault up to here, an update can go back to the old version.
if (-not $SkipDesktopBuild) {
    Write-Step 'Desktop build'
    npm run contracts
    if ($LASTEXITCODE -ne 0) { throw 'contract generation failed' }
    npm run build -w @void/desktop
    if ($LASTEXITCODE -ne 0) { throw 'desktop build failed' }
}

if ($FilesOnly) { exit 0 }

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
    # The empty test database first. What does not work there never reaches the chats.
    & $script:Python -m alembic -x db=void_test upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'migration of void_test failed' }
    & $script:Python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw 'migration of void failed' }
} finally { Remove-Item Env:VOID_DB_PASSWORD -ErrorAction SilentlyContinue }
Write-Ok 'void and void_test at head'

Write-Step 'Local models'
foreach ($m in Get-ModelAdvice) {
    if ($m.installed) { Write-Ok "$($m.name) is here (for: $($m.why))" }
    elseif ($m.needed) { Write-Warn2 "$($m.name) is missing: run 'ollama pull $($m.name)'" }
    else { Write-Host "  $($m.name) would help here (for: $($m.why)): 'ollama pull $($m.name)'" }
}

Write-Host "`nSetup complete. Start V.O.I.D. with: powershell -ExecutionPolicy RemoteSigned -File scripts\dev.ps1" -ForegroundColor Green
