<#
.SYNOPSIS
  Run V.O.I.D.'s checks: lint, format, type checks, Python unit + integration tests, desktop tests.
.PARAMETER Live
  Also run live tests against a real OpenClaw gateway and Ollama (slow; needs qwen3:8b).
.PARAMETER Ui
  Also run the desktop UI harness (Playwright + Electron, fixture runtime, void_test database). It opens
  visible windows for about a minute; leave them alone while it runs. Screenshots land in
  apps\desktop\test-results\screens.
#>
[CmdletBinding()]
param([switch]$Live, [switch]$Ui)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root
$failed = @()
function Run([string]$Name, [scriptblock]$Block) {
    Write-Step $Name
    & $Block
    if ($LASTEXITCODE -ne 0) { $script:failed += $Name; Write-Bad $Name } else { Write-Ok $Name }
}

New-Item -ItemType Directory -Force $script:LogDir | Out-Null
$null = Start-Database
$env:VOID_DB_PASSWORD = Get-VoidSecret 'db-password'
try {
    Run 'ruff lint' { uv run ruff check . }
    Run 'ruff format' { uv run ruff format --check . }
    Run 'mypy (strict)' { uv run mypy void services tests }
    Run 'pytest (unit + integration)' { uv run pytest -q }
    if ($Live) { Run 'pytest (live gateway)' { uv run pytest -q -m live tests/live } }
    if ($Ui) {
        Run 'desktop build' { npm run build -w @void/desktop *> (Join-Path $script:LogDir 'desktop-build.log') }
        Run 'desktop UI harness (T02)' { npm run e2e -w @void/desktop }
    }
} finally { Remove-Item Env:VOID_DB_PASSWORD -ErrorAction SilentlyContinue }
Run 'typescript' { npm run typecheck --silent }
Run 'vitest' { npm test --silent }

Write-Host ''
if ($failed) { Write-Host "Failed: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host 'All checks passed.' -ForegroundColor Green
