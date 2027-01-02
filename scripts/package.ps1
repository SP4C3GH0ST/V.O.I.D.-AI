<#
.SYNOPSIS
  Makes the Windows setup program of V.O.I.D. from the last commit: dist\VOID-Setup-<version>.exe and its SHA-256.
.DESCRIPTION
  Only what is committed goes in, without the tests, the spikes, the film and the notes of the builders. Needs Inno Setup
  (winget install JRSoftware.InnoSetup) and the Python environment of setup.ps1. The file is not signed: a certificate
  costs money every year, so Windows says "unknown publisher" when it is started.
.PARAMETER Iscc
  Where ISCC.exe of Inno Setup is, when it is not where its own installer puts it.
.PARAMETER OutDir
  Where the finished file goes.
.PARAMETER Ref
  Which commit. The newest one when it is left out.
.PARAMETER PretendedVersion
  For tests: the same files under another version number, as something to update to.
.PARAMETER PretendedPc
  For tests: " -Card 8 -Memory 16" makes a setup program that takes every PC for such a one.
#>
[CmdletBinding()]
param([string]$Iscc = '', [string]$OutDir = '', [string]$Ref = 'HEAD', [string]$PretendedVersion = '', [string]$PretendedPc = '')
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root
if (-not $OutDir) { $OutDir = Join-Path $script:Root 'dist' }
$places = @($Iscc, (Get-Command ISCC -ErrorAction SilentlyContinue).Source)
foreach ($programs in $env:ProgramFiles, ${env:ProgramFiles(x86)}, "$env:LOCALAPPDATA\Programs") {
    $places += "$programs\Inno Setup 7\ISCC.exe"
}
$Iscc = $places | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if (-not $Iscc) { throw 'Inno Setup was not found. Install it with: winget install JRSoftware.InnoSetup' }

$version = [regex]::Match((Get-Content 'pyproject.toml' -Raw), '(?m)^version = "([\d.]+)"').Groups[1].Value
$work = Join-Path ([IO.Path]::GetTempPath()) "void-package-$PID"
New-Item -ItemType Directory -Force $work, $OutDir | Out-Null
try {
    Write-Step "V.O.I.D. $version, as committed ($(git rev-parse --short $Ref))"
    if (git status --porcelain) { Write-Warn2 'there are changes that are not committed; they are not in the package' }
    $left = '.github', 'tests', 'spikes', 'apps/desktop/e2e', 'docs/video', 'docs/acceptance', 'references'
    git archive --format=zip -o "$work\source.zip" $Ref -- . @($left | ForEach-Object { ":(exclude)$_" })
    if ($LASTEXITCODE -ne 0) { throw 'git archive failed' }
    Expand-Archive -LiteralPath "$work\source.zip" -DestinationPath "$work\source"

    if ($PretendedVersion) {
        foreach ($file in 'pyproject.toml', 'void\version.py') {
            $text = [IO.File]::ReadAllText("$work\source\$file")
            [IO.File]::WriteAllText("$work\source\$file", $text.Replace("`"$version`"", "`"$PretendedVersion`""))
        }
        $version = $PretendedVersion
        Write-Warn2 "called $version, only for a test"
    }

    Write-Step 'What suits which PC'
    & $script:Python -m void.models.table | Set-Content -LiteralPath "$work\models.tsv" -Encoding ASCII
    if ($LASTEXITCODE -ne 0) { throw 'the table of models could not be made' }

    Write-Step 'Setup program'
    & $Iscc /Qp "/DSource=$work\source" "/DTable=$work\models.tsv" "/DVersion=$version" "/DOutDir=$OutDir" "/DPretendedPc=$PretendedPc" 'installer\void.iss'
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed' }
    $made = Get-Item (Join-Path $OutDir "VOID-Setup-$version.exe")
    $hash = (Get-FileHash -LiteralPath $made -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText("$($made.FullName).sha256", "$hash  $($made.Name)`n")
    Write-Ok "$($made.FullName) ($([math]::Round($made.Length / 1MB)) MB)"
    Write-Ok "SHA-256 $hash"
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
