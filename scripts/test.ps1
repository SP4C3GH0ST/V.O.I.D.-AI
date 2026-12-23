<#
.SYNOPSIS
  Run V.O.I.D.'s checks: lint, format, type checks, Python unit + integration tests, desktop tests.
.PARAMETER Live
  Also run live tests against a real OpenClaw gateway and Ollama (slow; needs qwen3:8b).
#>
[CmdletBinding()]
param([switch]$Live)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root
$failed = @()
function Run([string]$Name, [scriptblock]$Block) {
    Write-Step $Name
    & $Block
    if ($LASTEXITCODE -ne 0) { $script:failed += $Name; Write-Bad $Name } else { Write-Ok $Name }
}

if (-not (Test-Postgres)) { Invoke-Compose @('up', '-d', '--wait') }
$env:VOID_DB_PASSWORD = Get-VoidSecret 'db-password'
try {
    Run 'ruff lint' { uv run ruff check . }
    Run 'ruff format' { uv run ruff format --check . }
    Run 'mypy (strict)' { uv run mypy void services tests }
    Run 'pytest (unit + integration)' { uv run pytest -q }
    if ($Live) { Run 'pytest (live gateway)' { uv run pytest -q -m live tests/live } }
} finally { Remove-Item Env:VOID_DB_PASSWORD -ErrorAction SilentlyContinue }
Run 'typescript' { npm run typecheck --silent }
Run 'vitest' { npm test --silent }

Write-Host ''
if ($failed) { Write-Host "Failed: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host 'All checks passed.' -ForegroundColor Green
