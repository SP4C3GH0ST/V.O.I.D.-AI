<#
.SYNOPSIS
  What the desktop icon runs: starts V.O.I.D. without a console, showing the animated brain until the window opens.
.DESCRIPTION
  If V.O.I.D. is already running, its window is brought forward. Problems are shown in a message box.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\lib.ps1"
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$app = Join-Path $script:Root 'apps\desktop'
$electron = Join-Path $script:Root 'node_modules\electron\dist\electron.exe'
$pidFile = Join-Path $script:RunDir 'dev.json'
$log = Join-Path $script:LogDir 'launch.log'

function Show-Problem([string]$Text) {
    [Windows.Forms.MessageBox]::Show($Text, 'V.O.I.D.', 'OK', 'Error') | Out-Null
}

if (Test-PortListening 8765) {
    # The single-instance lock hands over to the open window, then this second process exits.
    Start-Process -FilePath $electron -ArgumentList "`"$app`""
    exit 0
}
New-Item -ItemType Directory -Force $script:RunDir, $script:LogDir | Out-Null

$form = New-Object Windows.Forms.Form -Property @{
    FormBorderStyle = 'None'; StartPosition = 'CenterScreen'; ShowInTaskbar = $false; TopMost = $true
    ClientSize = New-Object Drawing.Size(280, 280); BackColor = [Drawing.Color]::FromArgb(5, 7, 10)
}
$picture = New-Object Windows.Forms.PictureBox -Property @{
    Image = [Drawing.Image]::FromFile((Join-Path $app 'assets\splash.gif')); SizeMode = 'CenterImage'
    Bounds = New-Object Drawing.Rectangle(0, 10, 280, 210)
}
$label = New-Object Windows.Forms.Label -Property @{
    Text = 'Starting V.O.I.D.'; TextAlign = 'MiddleCenter'; ForeColor = [Drawing.Color]::FromArgb(190, 225, 240)
    Font = New-Object Drawing.Font('Segoe UI', 11); Bounds = New-Object Drawing.Rectangle(0, 225, 280, 30)
}
$form.Controls.AddRange(@($picture, $label))
$form.Show()

function Wait-Until([scriptblock]$Done, [int]$TimeoutSec) {
    $end = (Get-Date).AddSeconds($TimeoutSec)
    $next = Get-Date
    while ((Get-Date) -lt $end) {
        [Windows.Forms.Application]::DoEvents()
        if ((Get-Date) -ge $next) {
            if (& $Done) { return $true }
            $next = (Get-Date).AddMilliseconds(500)
        }
        Start-Sleep -Milliseconds 30
    }
    return $false
}

function Test-DockerPipe { [IO.Directory]::GetFiles('\\.\pipe\') -contains '\\.\pipe\docker_engine' }

try {
    if (-not (Test-DockerPipe)) {
        $docker = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (-not (Test-Path $docker)) { throw 'Docker Desktop is not installed; V.O.I.D. keeps its database there.' }
        $label.Text = 'Starting the database...'
        Start-Process -FilePath $docker -WindowStyle Minimized
        if (-not (Wait-Until { Test-DockerPipe } 180)) { throw 'Docker Desktop did not start within three minutes.' }
        $label.Text = 'Starting V.O.I.D.'
    }

    if (-not (Test-Ollama)) {
        $label.Text = 'Starting Ollama...'
        $ollamaApp = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe'
        if (Test-Path $ollamaApp) {
            Start-Process -FilePath $ollamaApp -WindowStyle Minimized
        } elseif (Test-Command 'ollama') {
            Start-Process -FilePath 'ollama' -ArgumentList 'serve' -WindowStyle Hidden
        } else {
            throw 'Ollama is not installed; V.O.I.D. needs it for local models.'
        }
        if (-not (Wait-Until { Test-Ollama } 60)) { throw 'Ollama did not start within one minute.' }
    }
    if (Test-Ollama) {
        $label.Text = 'Loading the model...'
        Start-ModelWarmup 'gemma4:12b'
        $label.Text = 'Starting V.O.I.D.'
    }

    # Rebuild only when the source is newer than the last build.
    $built = Get-Item (Join-Path $app 'dist\index.html'), (Join-Path $app 'dist-electron\main.js') -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime | Select-Object -First 1
    $newest = Get-ChildItem (Join-Path $app 'src'), (Join-Path $app 'electron'), (Join-Path $script:Root 'packages\contracts\src') -Recurse -File |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $arguments = @('-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', "`"$PSScriptRoot\dev.ps1`"")
    if ($built -and $built.LastWriteTime -ge $newest.LastWriteTime) { $arguments += '-NoBuild' }

    $began = Get-Date
    $child = Start-Process -PassThru -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList $arguments `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err"
    $null = $child.Handle
    $opened = Wait-Until {
        $child.HasExited -or ((Test-Path $pidFile) -and (Get-Item $pidFile).LastWriteTime -ge $began)
    } 180
    if ($child.HasExited -or -not $opened) {
        $detail = (Get-Content "$log.err" -ErrorAction SilentlyContinue | Select-Object -First 4) -join "`n"
        throw "V.O.I.D. did not start.`n`n$detail`n`nLog: $log"
    }
    # The splash stays until the window has had time to draw.
    $null = Wait-Until { $false } 2
} catch {
    $form.Hide()
    Show-Problem $_.Exception.Message
    exit 1
} finally {
    $form.Dispose()
}
