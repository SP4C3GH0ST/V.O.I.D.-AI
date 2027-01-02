<#
.SYNOPSIS
  Installs V.O.I.D. on a Windows PC, from missing programs to the desktop icon. Safe to run again.
.DESCRIPTION
  Started by "Install VOID.cmd". It first shows what is there and what is missing, then asks before each program or
  model it would add. Programs come from winget. The rest is done by setup.ps1, setup_voice.py and make-shortcut.ps1.
  The Windows setup program asks all of this beforehand and writes the answers down. Then nothing is asked twice.
.PARAMETER Choices
  The file with those answers: { language, pictures, voice, files, programs, fetch }. The first four are folders, and every
  one of them can be left out.
.PARAMETER Check
  Only show what is there and what is missing. Changes nothing.
.PARAMETER Yes
  Answer yes to every question except the optional models.
.PARAMETER OnlyFolders
  Put the chosen folders in place and stop. For try-package.ps1, on a PC that is thrown away afterwards.
#>
[CmdletBinding()]
param([switch]$Check, [switch]$Yes, [string]$Choices = '', [switch]$OnlyFolders)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root
if (-not $Choices) { $Choices = Join-Path $script:DataDir 'setup.json' }
$chosen = if (Test-Path -LiteralPath $Choices) { Get-Content -LiteralPath $Choices -Raw -Encoding UTF8 | ConvertFrom-Json }

$programs = @(
    @{ Name = 'Node.js'; Command = 'node'; Id = 'OpenJS.NodeJS.LTS'; Why = 'runs the window' }
    @{ Name = 'uv'; Command = 'uv'; Id = 'astral-sh.uv'; Why = 'brings its own Python' }
    @{ Name = 'Docker Desktop'; Command = 'docker'; Id = 'Docker.DockerDesktop'; Why = 'holds the database' }
    @{ Name = 'Ollama'; Command = 'ollama'; Id = 'Ollama.Ollama'; Why = 'runs the language models on this PC' }
)
function Update-ProcessPath {
    # A program that was just installed is on the PATH of new windows only.
    $env:Path = @([Environment]::GetEnvironmentVariable('Path', 'Machine'), [Environment]::GetEnvironmentVariable('Path', 'User')) -join ';'
}

function Confirm-Step([string]$Question, [switch]$Optional) {
    if ($Yes) { return -not $Optional }
    $hint = if ($Optional) { '[y/N]' } else { '[Y/n]' }
    $answer = (Read-Host "$Question $hint").Trim().ToLowerInvariant()
    if (-not $answer) { return -not $Optional }
    return $answer -in 'y', 'yes'
}

# Where Ollama keeps models already, or nothing. Those stay where they are.
function Get-OllamaFolder {
    $named = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User'), [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'Machine')
    foreach ($folder in $named + (Join-Path $env:USERPROFILE '.ollama\models')) {
        if ($folder -and (Get-ChildItem -LiteralPath (Join-Path $folder 'blobs') -ErrorAction SilentlyContinue | Select-Object -First 1)) { return $folder }
    }
}

# Before Ollama is installed or started, so that it never writes to the old place.
function Set-OllamaFolder([string]$Folder) {
    New-Item -ItemType Directory -Force $Folder | Out-Null
    if ($has = Get-OllamaFolder) {
        Write-Ok "language models: they stay with Ollama's others in $has"
        return
    }
    if ([Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User') -ne $Folder) {
        [Environment]::SetEnvironmentVariable('OLLAMA_MODELS', $Folder, 'User')
        # It has no model yet, and reads the folder only when it starts.
        Get-Process 'ollama app', 'ollama' -ErrorAction SilentlyContinue | Stop-Process -Force
    }
    $env:OLLAMA_MODELS = $Folder
    Write-Ok "language models: $Folder"
}

# Where hearing, speaking, pictures and videos look for their models. Needs the Python environment.
function Set-ModelFolders {
    $places = @(foreach ($kind in 'voice', 'pictures') { if ($chosen.$kind) { "--$kind"; $chosen.$kind } })
    if (-not $places) { return }
    & $script:Python -m void.personal @places | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "These folders could not be used for the models: $($places -join ' ')" }
}

function Test-Program($Program) {
    if (-not (Test-Command $Program.Command)) { return $false }
    return ($Program.Command -ne 'node') -or (Test-NodeVersion)
}

function Wait-Docker([int]$TimeoutSec) {
    $end = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $end) {
        docker info --format '{{.ServerVersion}}' *> $null
        if ($LASTEXITCODE -eq 0) { return $true }
        Start-Sleep -Seconds 3
    }
    return $false
}

Write-Host "`nV.O.I.D. on this PC`n" -ForegroundColor Yellow

Write-Step 'Programs'
$missing = @()
foreach ($p in $programs) {
    if (Test-Program $p) { Write-Ok $p.Name } else { Write-Warn2 "$($p.Name) is missing ($($p.Why))"; $missing += $p }
}

Write-Step 'This PC'
# Room is counted only before the first time. The setup program has counted it already, drive by drive.
$where = if (-not $chosen -and -not (Test-Path -LiteralPath $script:Python)) { @{ Folder = $script:Root } } else { @{} }
& "$PSScriptRoot\check-pc.ps1" @where
$weak = $LASTEXITCODE -eq 3

Write-Step 'Language models'
$models = Get-ModelAdvice
if (-not $models) { Write-Host '  chosen for this PC once V.O.I.D. is set up' }
foreach ($m in $models) {
    if ($m.installed) { Write-Ok $m.name }
    else { Write-Warn2 "$($m.name) is missing ($($m.gb) GB, for: $($m.why)$(if (-not $m.needed) { '; optional' }))" }
}

if ($Check) { Write-Host "`nNothing was changed." ; exit 0 }
if ($weak -and -not $chosen -and -not $Yes -and -not (Confirm-Step 'This PC is below the minimum. Go on all the same?' -Optional)) {
    Write-Host "`nNothing was changed."
    exit 1
}
if (Test-PortListening 8765) { throw 'V.O.I.D. is running. Close its window first, then start this again.' }

if ($chosen.language -or $chosen.files) {
    Write-Step 'Folders'
    if ($chosen.language) { Set-OllamaFolder $chosen.language }
    if ($chosen.files) {
        $personal = New-Item -ItemType Directory -Force (Join-Path $script:DataDir 'personal')
        New-Item -ItemType Directory -Force $chosen.files | Out-Null
        [IO.File]::WriteAllText((Join-Path $personal.FullName 'files.json'), (@{ folder = $chosen.files } | ConvertTo-Json))
        Write-Ok "what V.O.I.D. makes for you: $($chosen.files)"
    }
}
if ($OnlyFolders) { Set-ModelFolders; exit 0 }

if ($missing) {
    if (-not (Test-Command 'winget')) {
        throw "winget is not on this PC. Install 'App Installer' from the Microsoft Store, or install by hand: $($missing.Name -join ', ')."
    }
    foreach ($p in $missing) {
        if (-not $chosen.programs -and -not (Confirm-Step "Install $($p.Name) ($($p.Id)) with winget?")) { throw "$($p.Name) is needed. Nothing else was installed." }
        winget install --id $p.Id -e --source winget --accept-source-agreements --accept-package-agreements
        Update-ProcessPath
        if (-not (Test-Program $p)) {
            Write-Warn2 "$($p.Name) is installed but not ready yet. Restart the PC, then start this again; it goes on from here."
            exit 2
        }
    }
}

Write-Step 'Docker'
if (-not (Wait-Docker 3)) {
    $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (Test-Path -LiteralPath $desktop) { Start-Process -FilePath $desktop -WindowStyle Minimized }
    Write-Host '  waiting for Docker Desktop; accept its terms if it asks'
    if (-not (Wait-Docker 240)) {
        Write-Warn2 'Docker does not answer yet. A first install often needs a restart of the PC. Then start this again.'
        exit 2
    }
}
Write-Ok 'running'

Write-Step 'Ollama'
if (-not (Start-OllamaIfNeeded)) { throw 'Ollama does not start. Open it from the Start menu, then start this again.' }
Write-Ok 'running'

& "$PSScriptRoot\setup.ps1"

Set-ModelFolders

Write-Step 'Language models for this PC'
$advice = @(Get-ModelAdvice | Where-Object { -not $_.installed })
if ($null -ne $chosen.fetch) { $advice = @($advice | Where-Object { $_.needed -or "language:$($_.name)" -in $chosen.fetch }) }
foreach ($m in $advice) {
    if ($null -eq $chosen.fetch -and -not (Confirm-Step "Download $($m.name) ($($m.gb) GB, licence $($m.licence), for: $($m.why))?" -Optional:(-not $m.needed))) { continue }
    ollama pull $m.name
    if ($LASTEXITCODE -ne 0) { throw "$($m.name) could not be downloaded. Start this again to go on." }
}
# Newer ones than V.O.I.D. was tried with: what was ticked in the setup program, or what is said yes to here.
$newer = @($chosen.fetch | Where-Object { $_ -match '^language:[a-z0-9][a-z0-9._-]*:[a-z0-9._-]+$' } | ForEach-Object { $_ -replace '^language:' })
if ($null -eq $chosen.fetch -and -not $Yes) {
    foreach ($m in @(Get-NewModels)) {
        Write-Host "  new, and not tried with V.O.I.D. yet: $($m.name), for: $($m.why)`n    $($m.about)"
        if (Confirm-Step "Download $($m.name) ($($m.gb) GB, licence: $($m.terms))?" -Optional) { $newer += $m.id }
    }
}
$here = @(ollama list | Select-Object -Skip 1 | ForEach-Object { ($_ -split '\s+')[0] })
foreach ($name in $newer | Where-Object { $_ -notin $here }) {
    ollama pull $name
    if ($LASTEXITCODE -ne 0) { Write-Warn2 "$name could not be downloaded; V.O.I.D. offers it again under Settings, Models" }
}
foreach ($id in @($chosen.fetch | Where-Object { $_ -match '^(picture|video):' } | ForEach-Object { $_ -replace '^\w+:' })) {
    & $script:Python -m void.pictures get $id
    if ($LASTEXITCODE -ne 0) { Write-Warn2 "$id is not complete; V.O.I.D. offers it again under Settings, Models" }
}
Write-Host '  more of them, and models for pictures and videos, are in V.O.I.D. under Settings, Models'

Write-Step 'Speech and voice (about 2.5 GB the first time)'
& $script:Python "$PSScriptRoot\setup_voice.py"
if ($LASTEXITCODE -ne 0) { Write-Warn2 'the voice files are not complete; V.O.I.D. works without them, and running this again adds them' }

Write-Step 'Desktop icon'
& "$PSScriptRoot\make-shortcut.ps1"
& "$PSScriptRoot\doctor.ps1"
Write-Host "`nReady. Start V.O.I.D. with the icon on the desktop." -ForegroundColor Green
