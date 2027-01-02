<#
.SYNOPSIS
  Takes back what V.O.I.D. put outside its own folder: its icons and the container of its database. Keeps all data.
.DESCRIPTION
  Run by the uninstaller, before the program's folder is removed. Touches only what belongs to this very copy of
  V.O.I.D., because a PC can have a second one in another folder. The chats stay in the Docker volume void_void-pgdata.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\lib.ps1"
$ErrorActionPreference = 'Continue'

$shell = New-Object -ComObject WScript.Shell
foreach ($folder in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    $path = Join-Path $folder 'V.O.I.D.lnk'
    if (-not (Test-Path -LiteralPath $path)) { continue }
    if ($shell.CreateShortcut($path).Arguments -like "*`"$script:Root\scripts\launch.ps1`"*") {
        Remove-Item -LiteralPath $path
        Write-Ok "removed $path"
    } else { Write-Host "  kept  $path (it starts another copy of V.O.I.D.)" }
}

if (Test-Command 'docker') {
    $from = docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' $script:DbContainer 2>$null
    if ($LASTEXITCODE -eq 0 -and "$from" -eq (Join-Path $script:Root 'infra')) {
        docker rm -f $script:DbContainer | Out-Null
        Write-Ok 'removed the container of the database; the chats are kept in the volume void_void-pgdata'
    }
}
