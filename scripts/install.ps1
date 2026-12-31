<#
.SYNOPSIS
  Installs V.O.I.D. on a Windows PC, from missing programs to the desktop icon. Safe to run again.
.DESCRIPTION
  Started by "Install VOID.cmd". It first shows what is there and what is missing, then asks before each program or
  model it would add. Programs come from winget. The rest is done by setup.ps1, setup_voice.py and make-shortcut.ps1.
.PARAMETER Check
  Only show what is there and what is missing. Changes nothing.
.PARAMETER Yes
  Answer yes to every question except the optional models.
#>
[CmdletBinding()]
param([switch]$Check, [switch]$Yes)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root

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
if ([Environment]::OSVersion.Version.Build -lt 22000) { Write-Warn2 'made for Windows 11; older versions are not tested' }

Write-Step 'Programs'
$missing = @()
foreach ($p in $programs) {
    if (Test-Program $p) { Write-Ok $p.Name } else { Write-Warn2 "$($p.Name) is missing ($($p.Why))"; $missing += $p }
}

Write-Step 'Hardware'
$gpu = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object Name -match 'NVIDIA' | Select-Object -First 1
if ($gpu) { Write-Ok $gpu.Name } else { Write-Warn2 'no NVIDIA graphics card found: V.O.I.D. works, but answers and speech are much slower' }
$models = Get-ModelAdvice
$free = [math]::Round((Get-PSDrive -Name (Split-Path -Qualifier $script:Root).TrimEnd(':')).Free / 1GB)
$need = [math]::Ceiling(($models | Where-Object { $_.needed -and -not $_.installed } | ForEach-Object { $_.gb } | Measure-Object -Sum).Sum)
if (-not (Test-Path $script:Python)) { $need += 20 }
if ($free -ge $need) { Write-Ok "$free GB free" } else { Write-Warn2 "$free GB free; about $need GB is needed" }

Write-Step 'Language models'
if (-not $models) { Write-Host '  chosen for this PC once V.O.I.D. is set up' }
foreach ($m in $models) {
    if ($m.installed) { Write-Ok $m.name }
    else { Write-Warn2 "$($m.name) is missing ($($m.gb) GB, for: $($m.why)$(if (-not $m.needed) { '; optional' }))" }
}

if ($Check) { Write-Host "`nNothing was changed." ; exit 0 }
if (Test-PortListening 8765) { throw 'V.O.I.D. is running. Close its window first, then start this again.' }

if ($missing) {
    if (-not (Test-Command 'winget')) {
        throw "winget is not on this PC. Install 'App Installer' from the Microsoft Store, or install by hand: $($missing.Name -join ', ')."
    }
    foreach ($p in $missing) {
        if (-not (Confirm-Step "Install $($p.Name) ($($p.Id)) with winget?")) { throw "$($p.Name) is needed. Nothing else was installed." }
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

Write-Step 'Language models for this PC'
foreach ($m in (Get-ModelAdvice | Where-Object { -not $_.installed })) {
    if (-not (Confirm-Step "Download $($m.name) ($($m.gb) GB, licence $($m.licence), for: $($m.why))?" -Optional:(-not $m.needed))) { continue }
    ollama pull $m.name
    if ($LASTEXITCODE -ne 0) { throw "$($m.name) could not be downloaded. Start this again to go on." }
}
Write-Host '  more of them, and models for pictures and videos, are in V.O.I.D. under Settings, AI models'

Write-Step 'Speech and voice (about 2.5 GB the first time)'
& $script:Python "$PSScriptRoot\setup_voice.py"
if ($LASTEXITCODE -ne 0) { Write-Warn2 'the voice files are not complete; V.O.I.D. works without them, and running this again adds them' }

Write-Step 'Desktop icon'
& "$PSScriptRoot\make-shortcut.ps1"
& "$PSScriptRoot\doctor.ps1"
Write-Host "`nReady. Start V.O.I.D. with the icon on the desktop." -ForegroundColor Green
