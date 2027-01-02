<#
.SYNOPSIS
  Tries a finished setup program without a window: installs it into a scratch folder, looks whether everything is there,
  and uninstalls it again. Leaves nothing behind.
.DESCRIPTION
  The folders have a space and a letter outside English in their names, because user names can have both. The answers the
  setup program writes down go into the scratch folder too, so those of a real installation stay as they are.
  Programs, models, the database and the settings of V.O.I.D. are not touched.
.PARAMETER Setup
  The setup program to try.
.PARAMETER Ref
  The commit it was made from, to compare the files with.
.PARAMETER Base
  Where the scratch folder goes. About 3 GB with -Prepare.
.PARAMETER Prepare
  Also fetch the packages and build the window in the installed copy, as setup.ps1 does. Needs uv and Node.js.
.PARAMETER Newer
  Another setup program, made with -PretendedVersion. After -Prepare the installed copy is updated to it as V.O.I.D. does
  it, once with a fault in the middle, after which the old version has to be back, and once without.
.PARAMETER Throwaway
  Also put every kind of model and the finished files into folders of their own, and look whether V.O.I.D. uses them. This
  changes the settings of the user, so it is only for a PC that is thrown away afterwards, such as the ones of GitHub.
#>
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Setup, [string]$Ref = 'HEAD', [string]$Base = [IO.Path]::GetTempPath(), [switch]$Prepare,
    [string]$Newer = '', [switch]$Throwaway)
. "$PSScriptRoot\lib.ps1"
Set-Location $script:Root
if ($Throwaway -and -not $env:GITHUB_ACTIONS) { throw '-Throwaway would change the settings of this user. It is only for the PCs of GitHub.' }
$entry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{7C0B6E1F-3E0D-4B3A-9C57-0D1F5A7E2B64}_is1'
$icon = Join-Path ([Environment]::GetFolderPath('Programs')) 'V.O.I.D. setup and repair.lnk'
if (Test-Path -LiteralPath $entry) { throw 'V.O.I.D. was installed on this PC with its setup program. This test would disturb it.' }
if (Test-PortListening 8765) { throw 'V.O.I.D. is open. Close its window first.' }

$work = Join-Path $Base "void tr$([char]0xFC)al $PID"
$app, $answers = (Join-Path $work 'V.O.I.D'), (Join-Path $work 'answers')
New-Item -ItemType Directory -Force $work | Out-Null
function Assert-That([bool]$Is, [string]$What) { if ($Is) { Write-Ok $What } else { throw "Not so: $What" } }
# The name Git gives to a file with this content.
function Get-BlobId([byte[]]$Content) {
    $sha = [Security.Cryptography.SHA1]::Create()
    try {
        $head = [Text.Encoding]::ASCII.GetBytes("blob $($Content.Length)`0")
        $null = $sha.TransformBlock($head, 0, $head.Length, $head, 0)
        $null = $sha.TransformFinalBlock($Content, 0, $Content.Length)
        return ([BitConverter]::ToString($sha.Hash) -replace '-').ToLowerInvariant()
    } finally { $sha.Dispose() }
}
function Invoke-Quietly([string]$Program, [string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    & $Program @Arguments *> (Join-Path $work 'last.log')
    if ($LASTEXITCODE -ne 0) { Get-Content (Join-Path $work 'last.log') -Tail 30; throw "$Program $($Arguments -join ' ') failed" }
}

try {
    Write-Step 'Install'
    $ran = Start-Process -FilePath $Setup -Wait -PassThru -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=`"$app`"",
        "/ChoicesDir=`"$answers`"", "/LOG=`"$work\setup.log`"")
    if ($ran.ExitCode -ne 0) { Get-Content "$work\setup.log" -Tail 30 }
    Assert-That ($ran.ExitCode -eq 0) 'it ends without a fault'
    Assert-That (Test-Path -LiteralPath $entry) 'Windows lists it under the installed apps'
    Assert-That (Test-Path -LiteralPath $icon) 'setup and repair is in the Start menu'

    Write-Step 'Files'
    $left = '^(\.github|tests|spikes|apps/desktop/e2e|docs/video|docs/acceptance|references)(/|$)'
    $should = @{}
    git -c core.quotepath=off ls-tree -r $Ref | ForEach-Object {
        $about, $path = $_ -split "`t", 2
        if ($path -notmatch $left) { $should[$path] = ($about -split ' ')[2] }
    }
    $wrong = @(foreach ($path in $should.Keys) { if (-not (Test-Path -LiteralPath (Join-Path $app $path))) { $path } })
    Assert-That (-not $wrong) "all $($should.Count) files are there $($wrong | Select-Object -First 5)"
    $more = @(Get-ChildItem -LiteralPath $app -Recurse -File -Force | ForEach-Object { $_.FullName.Substring($app.Length + 1).Replace('\', '/') } |
        Where-Object { -not $should.ContainsKey($_) -and $_ -notmatch '^unins000\.' })
    Assert-That (-not $more) "and no others $($more | Select-Object -First 5)"
    $changed = @(foreach ($path in $should.Keys) {
            $held = [IO.File]::ReadAllBytes((Join-Path $app $path))
            if ((Get-BlobId $held) -eq $should[$path]) { continue }
            # Git can hand text out with the line ends of Windows.
            $text = [Text.Encoding]::GetEncoding(28591).GetString($held).Replace("`r`n", "`n")
            if ((Get-BlobId ([Text.Encoding]::GetEncoding(28591).GetBytes($text))) -ne $should[$path]) { $path }
        })
    Assert-That (-not $changed) "each of them as committed $($changed | Select-Object -First 5)"

    Write-Step 'Answers'
    $told = Get-Content -LiteralPath (Join-Path $answers 'setup.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $folders = @($told.language, $told.pictures, $told.voice, $told.files)
    Assert-That (-not ($folders | Where-Object { -not [IO.Path]::IsPathRooted("$_") })) "a folder for each kind: $($folders -join ', ')"
    Assert-That ([bool](@($told.fetch) -match '^language:')) "a model to talk with: $($told.fetch -join ', ')"

    Write-Step 'The installed copy looks at this PC'
    Invoke-Quietly 'powershell' @('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "$app\scripts\install.ps1", '-Check')
    Assert-That ((Get-Content "$work\last.log" -Raw) -match 'Nothing was changed') 'and changes nothing'

    if ($Prepare) {
        Write-Step 'Packages and window'
        Push-Location $app
        try {
            Invoke-Quietly 'powershell' @('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "$app\scripts\setup.ps1", '-FilesOnly')
            Invoke-Quietly "$app\.venv\Scripts\python.exe" @('-m', 'void.models')
        } finally { Pop-Location }
        $window = "$app\node_modules\electron\dist\electron.exe", "$app\apps\desktop\dist\index.html"
        Assert-That (-not ($window | Where-Object { -not (Test-Path -LiteralPath $_) })) 'the window is built'
        $size = (Get-ChildItem -LiteralPath $app -Recurse -File -Force | Measure-Object Length -Sum).Sum / 1GB
        Write-Ok ('it takes {0:N1} GB' -f $size)
    }

    if ($Newer) {
        $to = [regex]::Match((Split-Path $Newer -Leaf), '^VOID-Setup-([\d.]+)\.exe$').Groups[1].Value
        $plans = Join-Path $work 'update'
        function Get-Version { [regex]::Match((Get-Content -LiteralPath "$app\void\version.py" -Raw), 'VERSION = "([\d.]+)"').Groups[1].Value }
        # Each file of the program with what is in it, without what is made on this PC.
        function Get-State {
            (Get-ChildItem -LiteralPath $app -Recurse -File -Force |
                Where-Object { $_.FullName -notmatch '\\(node_modules|\.venv|dist|dist-electron|__pycache__)\\|\\unins000\.' } | Sort-Object FullName |
                ForEach-Object { $_.FullName.Substring($app.Length) + ' ' + (Get-FileHash -LiteralPath $_.FullName).Hash }) -join "`n"
        }
        function Invoke-Update([string]$Sha) {
            New-Item -ItemType Directory -Force $plans | Out-Null
            Copy-Item -LiteralPath $Newer -Destination $plans
            [IO.File]::WriteAllText("$plans\plan.json", (@{ version = $to; git = $false; sha256 = $Sha; reopen = $false } | ConvertTo-Json))
            $clock = [Diagnostics.Stopwatch]::StartNew()
            Invoke-Quietly 'powershell' @('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "$app\scripts\update.ps1", '-Folder', $plans, '-FilesOnly')
            $told = Get-Content -LiteralPath "$plans\result.json" -Raw -Encoding UTF8 | ConvertFrom-Json
            Write-Host ('        {0:N0} seconds. {1}' -f $clock.Elapsed.TotalSeconds, $told.message)
            return $told
        }
        $old, $was, $sha = (Get-Version), (Get-State), (Get-FileHash -LiteralPath $Newer -Algorithm SHA256).Hash

        Write-Step "Update from $old to $to"
        $told = Invoke-Update ('0' * 64)
        Assert-That (-not $told.ok -and (Get-State) -eq $was) 'a setup program that was changed on the way is refused'

        $path = $env:Path
        # Without Node.js the new version cannot be prepared.
        $env:Path = ($path -split ';' | Where-Object { $_ -and -not (Test-Path -LiteralPath (Join-Path $_ 'node.exe')) }) -join ';'
        try { $told = Invoke-Update $sha } finally { $env:Path = $path }
        if ($told.ok) { Get-Content "$plans\update.log" -Tail 30 }
        Assert-That (-not $told.ok) 'a fault in the middle is told'
        Assert-That ((Get-Version) -eq $old -and (Get-State) -eq $was) 'and the old version is back, file by file'
        Assert-That (-not ($window | Where-Object { -not (Test-Path -LiteralPath $_) })) 'with its window'
        Push-Location $app
        try { Invoke-Quietly "$app\.venv\Scripts\python.exe" @('-c', 'import services.api.app') } finally { Pop-Location }
        Assert-That (-not (Test-Path -LiteralPath "$app\.before-update")) 'and nothing of the update is left'

        $told = Invoke-Update $sha
        if (-not $told.ok) { Get-Content "$plans\update.log" -Tail 40 }
        Assert-That ($told.ok -and (Get-Version) -eq $to) "then it works: version $to"
        Assert-That (-not ($window | Where-Object { -not (Test-Path -LiteralPath $_) })) 'with its window'
        Push-Location $app
        try { Invoke-Quietly "$app\.venv\Scripts\python.exe" @('-c', "from void.version import VERSION; import services.api.app; assert VERSION == '$to'") } finally { Pop-Location }
        Assert-That (-not (Test-Path -LiteralPath "$app\.before-update") -and -not (Test-Path "$plans\*.exe")) 'and the old one is gone'
        Assert-That ((Get-ItemProperty -LiteralPath $entry).DisplayVersion -eq $to) 'Windows lists the new version'
    }

    if ($Throwaway) {
        Write-Step 'Every kind in a folder of its own'
        $at = @{ language = "$work\1 language"; pictures = "$work\2 pictures"; voice = "$work\3 voice"; files = "$work\4 files" }
        $file = Join-Path $answers 'own.json'
        [IO.File]::WriteAllText($file, ($at + @{ programs = $true; fetch = @() } | ConvertTo-Json))
        Invoke-Quietly 'powershell' @('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "$app\scripts\install.ps1", '-Yes', '-OnlyFolders', '-Choices', $file)
        Assert-That ([Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User') -eq $at.language) "Ollama keeps its models in $($at.language)"
        # As JSON, with every letter outside English written as a number, so that no code page can spoil it.
        $ask = 'import json; from void.settings import Settings; from void.personal.models import load_models; ' +
            'print(json.dumps(dict(load_models(), files=str(Settings().workspace_dir))))'
        Push-Location $app
        try { $uses = & "$app\.venv\Scripts\python.exe" -c $ask | ConvertFrom-Json } finally { Pop-Location }
        foreach ($kind in 'whisper', 'kokoro', 'speaker') { Assert-That ($uses.$kind -eq (Join-Path $at.voice $kind)) "$kind is in $($uses.$kind)" }
        foreach ($kind in 'image', 'video') { Assert-That ($uses.$kind -eq (Join-Path $at.pictures $kind)) "$kind is in $($uses.$kind)" }
        Assert-That ($uses.files -eq $at.files) "finished files go to $($uses.files)"
    }

    Write-Step 'Uninstall'
    $ran = Start-Process -FilePath "$app\unins000.exe" -Wait -PassThru -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
    Assert-That ($ran.ExitCode -eq 0) 'it ends without a fault'
    Assert-That (-not (Test-Path -LiteralPath $entry) -and -not (Test-Path -LiteralPath $icon)) 'Windows does not list it any more'
    $rest = @(Get-ChildItem -LiteralPath $app -Recurse -Force -ErrorAction SilentlyContinue | Select-Object -First 5 -ExpandProperty FullName)
    Assert-That (-not (Test-Path -LiteralPath $app)) "its folder is gone $rest"
    Write-Host "`nThe setup program works." -ForegroundColor Green
} finally {
    # After a fault in the middle: take it back as well, so that the next try starts clean.
    if ((Test-Path -LiteralPath $entry) -and (Test-Path -LiteralPath "$app\unins000.exe")) {
        Start-Process -FilePath "$app\unins000.exe" -Wait -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'
    }
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
