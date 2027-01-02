<#
.SYNOPSIS
  Says whether V.O.I.D. runs well on this PC, and what to expect. Changes nothing.
.DESCRIPTION
  Used by the setup program before it copies anything, and by install.ps1. Needs nothing but Windows itself.
  Exits 0 when the PC is strong enough, 1 when something is slower or smaller than it could be, 2 when something has to be
  put right first, such as too little room on the drive, and 3 when the PC is below the minimum.
.PARAMETER Folder
  Where V.O.I.D. is to live, to look for room on that drive. The setup program leaves it out: it asks for the folders
  later and then counts what each drive needs.
.PARAMETER Out
  Also write what is said into this file.
.PARAMETER Facts
  Also write what was measured into this file, for the setup program.
.PARAMETER Card
  Pretend the graphics card has this many GB, and with -Memory the PC this many. For tests.
#>
[CmdletBinding()]
param([string]$Folder = '', [string]$Out = '', [string]$Facts = '', [double]$Card = -1, [double]$Memory = -1)
$ErrorActionPreference = 'Stop'

# What the tests behind these numbers showed: docs\REQUIREMENTS.md.
$least = @{ Card = 8; Memory = 16 }
$good = @{ Card = 12; Memory = 32 }
$lines = New-Object Collections.Generic.List[string]
$script:level = 0
function Add-Line([int]$Level, [string]$Text) {
    $script:level = [math]::Max($script:level, $Level)
    $lines.Add(@('[ok]     ', '[limited]', '[to do]  ', '[too low]')[$Level] + ' ' + $Text)
}

# The largest graphics card and its memory. The usual Windows query stops counting at 4 GB, so this reads the driver's entry.
function Get-GraphicsCard {
    $root = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
    0..15 | ForEach-Object {
        $entry = Get-ItemProperty -LiteralPath (Join-Path $root ('{0:d4}' -f $_)) -ErrorAction SilentlyContinue
        $size = $entry.'HardwareInformation.qwMemorySize'
        if ($size -is [long] -or $size -is [int]) { [pscustomobject]@{ Name = "$($entry.DriverDesc)"; GB = $size / 1GB } }
    } | Sort-Object GB -Descending | Select-Object -First 1
}

$build = [Environment]::OSVersion.Version.Build
if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') {
    Add-Line 3 'Processor: V.O.I.D. needs a 64-bit processor by Intel or AMD.'
}
if ($build -lt 19045) { Add-Line 3 'Windows: too old. Windows 11 is what V.O.I.D. is made for.' }
elseif ($build -lt 22000) { Add-Line 1 'Windows 10: V.O.I.D. is made for Windows 11 and has not been tried on this one.' }
else { Add-Line 0 'Windows 11' }

$found = Get-GraphicsCard
if ($Card -ge 0) { $found = [pscustomobject]@{ Name = 'Pretended card'; GB = $Card } }
$gb = [math]::Round([double]$found.GB)
$name = "$($found.Name) with $gb GB"
if ($gb -lt 4) { Add-Line 3 "Graphics card: none with memory of its own. Answers would take minutes." }
elseif ($gb -lt $least.Card) { Add-Line 3 "Graphics card: $name. The minimum is $($least.Card) GB." }
else {
    if ($gb -lt $good.Card) { Add-Line 1 "Graphics card: $name. A smaller language model is used. $($good.Card) GB or more is better." }
    else { Add-Line 0 "Graphics card: $name" }
    if ($found.Name -notmatch 'NVIDIA|Pretended') { Add-Line 1 'V.O.I.D. was tried with cards by NVIDIA only. This one may work, or be slow.' }
}

$memoryGb = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
if ($Memory -ge 0) { $memoryGb = $Memory }
if ($memoryGb -lt $least.Memory - 1) { Add-Line 3 "Memory: $memoryGb GB. The minimum is $($least.Memory) GB." }
elseif ($memoryGb -lt $good.Memory - 1) { Add-Line 1 "Memory: $memoryGb GB. Close large programs while you use V.O.I.D.; $($good.Memory) GB is better." }
else { Add-Line 0 "Memory: $memoryGb GB" }

$programs = [ordered]@{ node = 'Node.js'; uv = 'uv'; docker = 'Docker Desktop'; ollama = 'Ollama' }
$missing = @($programs.Keys | Where-Object { -not (Get-Command $_ -ErrorAction SilentlyContinue) } | ForEach-Object { $programs[$_] })
if ($Folder) {
    # In GB: V.O.I.D. itself, what is missing of its programs, hearing and speaking, and the smallest model.
    $need = 3 + 2.5 + 5 + $(if ('Docker Desktop' -in $missing) { 8 } else { 0 }) + $(if ('Ollama' -in $missing) { 4 } else { 0 })
    try {
        $letter = [IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Folder)).TrimEnd('\', ':')
        $free = [math]::Floor((Get-PSDrive -Name $letter).Free / 1GB)
        if ($free -lt $need) { Add-Line 2 "Drive ${letter}: $free GB free, and about $need GB is needed. Make room, or take another drive." }
        else { Add-Line 0 "Drive ${letter}: $free GB free. About $need GB is needed, and more for larger models." }
    } catch { Add-Line 1 "The free room on the drive could not be read. About $need GB is needed." }
}

# Docker Desktop, which holds the database, needs this. It is switched on in the BIOS of the PC.
$virtual = (Get-CimInstance Win32_ComputerSystem).HypervisorPresent -or
    (Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled
if ($virtual) { Add-Line 0 'Virtualization is on' }
else { Add-Line 2 'Virtualization is switched off. Docker Desktop needs it: turn it on in the BIOS of the PC.' }

$verdict = @(
    'This PC is strong enough for everything.'
    'V.O.I.D. works on this PC, with the limits named below.'
    'This PC can run V.O.I.D. Something has to be put right first.'
    'This PC is below the minimum. V.O.I.D. would be slow here, or not start, and make more mistakes.'
)[$script:level]
$told = @($verdict, '') + $lines
if ($Facts) {
    $folders = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User'), [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'Machine'),
        (Join-Path $env:USERPROFILE '.ollama\models')
    $has = $folders | Where-Object { $_ -and (Get-ChildItem -LiteralPath (Join-Path $_ 'blobs') -ErrorAction SilentlyContinue | Select-Object -First 1) } |
        Select-Object -First 1
    # Windows reads such a file as UTF-16, whatever letters a folder has in its name.
    [IO.File]::WriteAllLines($Facts, [string[]]@('[pc]', "card=$($found.Name)", "card_gb=$gb", "memory_gb=$memoryGb", "missing=$($missing -join ', ')",
        "ollama=$has"), [Text.Encoding]::Unicode)
}
if ($Out) { [IO.File]::WriteAllLines($Out, [string[]]$told) }
$told | ForEach-Object { Write-Host "  $_" }
exit $script:level
