<#
.SYNOPSIS
  Puts a newer version of V.O.I.D. in place, and the old one back when anything goes wrong.
.DESCRIPTION
  dev.ps1 starts it after the window was closed, when the owner chose that in the window. What to do is in plan.json,
  written by void/updates.py. The chats are saved first. The old version stays in .before-update until the new one is
  ready, and launch.ps1 puts it back if the PC was switched off in between. Chats, settings, models and files that
  V.O.I.D. made are somewhere else and are not touched. How it went is in result.json and update.log.
.PARAMETER Folder
  Where plan.json is. %LOCALAPPDATA%\VOID\update when it is left out.
.PARAMETER Restore
  Only put the old version back, after an update that was cut off.
.PARAMETER FilesOnly
  Without the database, for try-package.ps1.
#>
[CmdletBinding()]
param([string]$Folder = '', [switch]$Restore, [switch]$FilesOnly)
. "$PSScriptRoot\lib.ps1"
. "$PSScriptRoot\start-screen.ps1"
Set-Location $script:Root
if (-not $Folder) { $Folder = Join-Path $script:DataDir 'update' }
$log = Join-Path $Folder 'update.log'
$before = Join-Path $script:Root '.before-update'
# Made on this PC by setup.ps1. They are moved aside, which takes no time, and made anew.
$made = '.venv', 'node_modules', 'apps\desktop\node_modules', 'packages\contracts\node_modules', 'runtime\openclaw\node_modules',
'apps\desktop\dist', 'apps\desktop\dist-electron'
# What a setup program brings. Anything else in the folder belongs to the owner and stays as it is.
$program = 'apps', 'docs', 'infra', 'installer', 'migrations', 'packages', 'runtime', 'scripts', 'services', 'void'

function Write-Log([string]$Text) { Add-Content -LiteralPath $log -Value "$(Get-Date -Format s) $Text" -Encoding UTF8 }

function Invoke-Logged([string]$Program, [string[]]$Arguments, [string]$Fault) {
    $ErrorActionPreference = 'Continue'  # In here only: PowerShell 5.1 takes any line on stderr for a failure.
    Write-Log "$Program $($Arguments -join ' ')"
    & $Program @Arguments 2>&1 | ForEach-Object { "$_" } | Add-Content -LiteralPath $log -Encoding UTF8
    if ($LASTEXITCODE -ne 0) { throw $Fault }
}

# rd takes away the links that npm makes to folders of V.O.I.D. and does not go into them.
function Remove-Tree([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    foreach ($try in 1..10) {
        cmd.exe /d /c rd /s /q "`"$Path`"" 2>$null
        if (-not (Test-Path -LiteralPath $Path)) { return }
        Start-Sleep -Seconds 1
    }
    throw "$Path is still in use by another program."
}

function Move-Aside([string]$From, [string]$To) {
    foreach ($try in 1..15) {
        try { Move-Item -LiteralPath $From -Destination $To; return } catch { $why = $_ }
        Start-Sleep -Seconds 1
    }
    throw "$From is still in use by another program. $why"
}

function Copy-Tree([string]$From, [string]$To, [string[]]$More = @()) {
    robocopy $From $To /E /XJ /XD node_modules dist dist-electron .venv __pycache__ /R:3 /W:1 /NFL /NDL /NJH /NJS /NP @More | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "$From could not be copied." }
}

# The old version as it was. Can be cut off and started again.
function Undo-Update {
    foreach ($i in 0..($made.Count - 1)) {
        $kept = Join-Path $before "made\$i"
        if (-not (Test-Path -LiteralPath $kept)) { continue }
        $place = Join-Path $script:Root $made[$i]
        Remove-Tree $place
        Move-Aside $kept $place
    }
    if (Test-Path -LiteralPath "$before\commit") {
        Invoke-Logged 'git' @('reset', '--quiet', '--keep', (Get-Content -LiteralPath "$before\commit" -Raw).Trim()) 'git could not go back'
    } elseif (Test-Path -LiteralPath "$before\saved") {
        foreach ($name in $program) {
            if (Test-Path -LiteralPath "$before\files\$name") { Copy-Tree "$before\files\$name" (Join-Path $script:Root $name) @('/PURGE') }
        }
        Get-ChildItem -LiteralPath "$before\root" -File -Force | Copy-Item -Destination $script:Root -Force
    }
    Remove-Tree $before
}

function Write-Result([string]$Version, [bool]$Ok, [string]$Message) {
    Write-Log $(if ($Ok) { "updated to $Version" } else { "not updated: $Message" })
    [IO.File]::WriteAllText((Join-Path $Folder 'result.json'), (@{ version = $Version; ok = $Ok; message = $Message } | ConvertTo-Json))
}

New-Item -ItemType Directory -Force $Folder | Out-Null
$first = $false
$one = New-Object Threading.Mutex($true, $script:UpdateMutex, [ref]$first)
if (-not $first) { exit 0 }

if ($Restore) {
    Open-StartScreen 'Putting the old version back...'
    try {
        Write-Log 'the last update was cut off'
        Undo-Update
        Write-Result '' $false 'The update was cut off, so the old version was put back. Nothing is lost.'
    } finally { Close-StartScreen; $one.Dispose() }
    exit 0
}

$planFile = Join-Path $Folder 'plan.json'
if (-not (Test-Path -LiteralPath $planFile)) { $one.Dispose(); exit 0 }
Remove-Item -LiteralPath $log, (Join-Path $Folder 'open'), (Join-Path $Folder 'result.json') -ErrorAction SilentlyContinue
Open-StartScreen 'Updating V.O.I.D.'
$plan = $null; $touched = $false
try {
    $plan = Get-Content -LiteralPath $planFile -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($plan.version -notmatch '^\d{1,4}\.\d{1,4}\.\d{1,4}$') { throw 'The plan for the update is not readable.' }
    $setup = Join-Path $Folder "VOID-Setup-$($plan.version).exe"
    if (-not $plan.git) {
        # Checked when it was fetched. That can be days ago, so it is checked again.
        $is = (Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash
        if ($is -ne $plan.sha256) { throw 'The setup program is not the one that was fetched.' }
    }
    foreach ($try in 1..30) { if (Test-PortListening 8765) { Start-Sleep -Seconds 1 } }
    if (Test-PortListening 8765) { throw 'V.O.I.D. is still open.' }

    if (-not $FilesOnly) {
        $start.Text = 'Saving your chats...'
        if (-not (Test-Postgres)) { throw 'Docker is not running, so your chats could not be saved before the update.' }
        Invoke-Logged 'powershell.exe' @('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "$PSScriptRoot\backup-db.ps1") 'Your chats could not be saved before the update.'
    }

    $start.Text = 'Keeping the old version...'
    if (Test-Path -LiteralPath $before) { Undo-Update }
    New-Item -ItemType Directory -Force "$before\made" | Out-Null
    $touched = $true
    if ($plan.git) {
        [IO.File]::WriteAllText("$before\commit", "$(git rev-parse HEAD)")
    } else {
        New-Item -ItemType Directory -Force "$before\files", "$before\root" | Out-Null
        foreach ($name in $program) { if (Test-Path -LiteralPath $name) { Copy-Tree (Join-Path $script:Root $name) "$before\files\$name" } }
        Get-ChildItem -LiteralPath $script:Root -File -Force | Copy-Item -Destination "$before\root"
        New-Item -ItemType File "$before\saved" | Out-Null
    }
    foreach ($i in 0..($made.Count - 1)) {
        $place = Join-Path $script:Root $made[$i]
        if (Test-Path -LiteralPath $place) { Move-Aside $place (Join-Path $before "made\$i") }
    }

    $start.Text = "Installing version $($plan.version)..."
    if ($plan.git) {
        Invoke-Logged 'git' @('fetch', '--quiet', 'origin', "refs/tags/v$($plan.version):refs/tags/v$($plan.version)") 'The new version could not be fetched with Git.'
        $is = "$(git rev-parse --verify --quiet "v$($plan.version)^{commit}")".Trim()
        if ($plan.commit -notmatch '^[0-9a-f]{40}$' -or $is -ne $plan.commit) { throw 'The new version on GitHub is not the one that was signed.' }
        Invoke-Logged 'git' @('merge', '--quiet', '--ff-only', $plan.commit) 'This copy has versions of its own, so Git cannot put the new one on top.'
    } else {
        Write-Log $setup
        $ran = Start-Process -FilePath $setup -Wait -PassThru -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/NoChoices=1',
            "/DIR=`"$script:Root`"", "/LOG=`"$Folder\setup.log`"")
        if ($ran.ExitCode -ne 0) { throw "The setup program ended with fault $($ran.ExitCode)." }
    }
    $now = [regex]::Match((Get-Content -LiteralPath 'pyproject.toml' -Raw), '(?m)^version = "([\d.]+)"').Groups[1].Value
    if ($now -ne $plan.version) { throw "The new files are of version $now, not $($plan.version)." }

    $start.Text = 'Preparing it. This takes a few minutes...'
    $more = if ($FilesOnly) { @('-FilesOnly') } else { @() }
    Invoke-Logged 'powershell.exe' (@('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', (Join-Path $script:Root 'scripts\setup.ps1')) + $more) 'The new version could not be prepared on this PC.'

    $touched = $false
    Write-Result $plan.version $true ''
    try { Remove-Tree $before } catch { Write-Log "$_" }
} catch {
    $why = "$($_.Exception.Message)"
    Write-Log "$_ $($_.ScriptStackTrace)"
    if ($touched) {
        $start.Text = 'Putting the old version back...'
        try { Undo-Update } catch { Write-Log "$_"; $why += " Putting the old version back did not work at once either; the next start tries it again." }
    }
    Write-Result "$($plan.version)" $false "$why The old version is in place, and nothing of yours is lost. Details: $log"
} finally {
    Remove-Item -LiteralPath $planFile -ErrorAction SilentlyContinue
    Remove-Item -Path (Join-Path $Folder 'VOID-Setup-*.exe') -ErrorAction SilentlyContinue
    Close-StartScreen
    $one.Dispose()
}
# Also when the owner pressed the icon in the meantime.
if (-not $FilesOnly -and ($plan.reopen -or (Test-Path -LiteralPath (Join-Path $Folder 'open')))) {
    Remove-Item -LiteralPath (Join-Path $Folder 'open') -ErrorAction SilentlyContinue
    Remove-Item Env:VOID_WARMING -ErrorAction SilentlyContinue
    Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList '-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "`"$script:Root\scripts\launch.ps1`""
}
