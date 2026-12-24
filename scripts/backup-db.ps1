<#
.SYNOPSIS
  Back up V.O.I.D.'s local PostgreSQL database to %LOCALAPPDATA%\VOID\backups and prune old dumps.
.PARAMETER KeepDays
  Number of days of backups to keep (default 14).
#>
[CmdletBinding()]
param([int]$KeepDays = 14)
. "$PSScriptRoot\lib.ps1"

$backupDir = Join-Path $script:DataDir 'backups'
New-Item -ItemType Directory -Force $backupDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outFile = Join-Path $backupDir "void-$stamp.sql"

if (-not (Test-Postgres)) { throw 'PostgreSQL container is not running.' }
& docker exec void-postgres-1 pg_dump -U void -d void > $outFile
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $outFile) -or (Get-Item $outFile).Length -eq 0) {
    throw 'pg_dump failed to produce a backup file.'
}

$cutoff = (Get-Date).AddDays(-$KeepDays)
Get-ChildItem $backupDir -Filter 'void-*.sql' | Where-Object { $_.LastWriteTime -lt $cutoff } | Remove-Item -Force
Write-Ok "backup written to $outFile ($([math]::Round((Get-Item $outFile).Length / 1KB, 1)) KB)"
