<#
.SYNOPSIS
  Put the V.O.I.D. icon on this user's desktop and Start menu. Safe to run again.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\lib.ps1"
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    $link = $shell.CreateShortcut((Join-Path $folder 'V.O.I.D.lnk'))
    $link.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $link.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File `"$PSScriptRoot\launch.ps1`""
    $link.WorkingDirectory = $script:Root
    $link.IconLocation = "$(Join-Path $script:Root 'apps\desktop\assets\void.ico'),0"
    $link.WindowStyle = 7
    $link.Description = 'Start V.O.I.D.'
    $link.Save()
    Write-Ok (Join-Path $folder 'V.O.I.D.lnk')
}
