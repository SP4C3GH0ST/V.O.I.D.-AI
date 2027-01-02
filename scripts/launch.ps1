<#
.SYNOPSIS
  What the desktop icon runs: starts V.O.I.D. without a console, with the turning brain on the screen until the window opens.
.DESCRIPTION
  If V.O.I.D. is already running, its window is brought forward. Problems are shown in a message box.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\lib.ps1"
Add-Type -AssemblyName System.Windows.Forms
$app = Join-Path $script:Root 'apps\desktop'
$voidExe = Get-VoidDesktopExe
$pidFile = Join-Path $script:RunDir 'dev.json'
$log = Join-Path $script:LogDir 'launch.log'

function Show-Problem([string]$Text) {
    [Windows.Forms.MessageBox]::Show($Text, 'V.O.I.D.', 'OK', 'Error') | Out-Null
}

if (Test-PortListening 8765) {
    # The single-instance lock hands over to the open window, then this second process exits.
    Start-Process -FilePath $voidExe -ArgumentList "`"$app`""
    exit 0
}
New-Item -ItemType Directory -Force $script:RunDir, $script:LogDir | Out-Null

# The start screen has a thread of its own, so the brain keeps turning while this one waits for Docker or Ollama. Nothing
# depends on it: without it V.O.I.D. starts just the same.
$start = [hashtable]::Synchronized(@{ Text = 'Starting V.O.I.D.'; Done = $false; Picture = Join-Path $app 'assets\splash.jpg' })
$screen = {
    param($Start)
    try {
        Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
        # The same numbers as in make_brain_icon.py: so many pictures for one turn, side by side.
        $steps = 120; $across = 12; $cell = 384; $turnSeconds = 6.0
        $sheet = New-Object Windows.Media.Imaging.BitmapImage
        $sheet.BeginInit(); $sheet.CacheOption = 'OnLoad'; $sheet.UriSource = [Uri]$Start.Picture; $sheet.EndInit(); $sheet.Freeze()
        $views = foreach ($n in 0..($steps - 1)) {
            $place = New-Object Windows.Int32Rect(($n % $across * $cell), ([Math]::Floor($n / $across) * $cell), $cell, $cell)
            $view = New-Object Windows.Media.Imaging.CroppedBitmap($sheet, $place); $view.Freeze(); $view
        }
        $window = [Windows.Markup.XamlReader]::Parse(@'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="V.O.I.D." Width="320" Height="340" WindowStyle="None" ResizeMode="NoResize" AllowsTransparency="True" Background="Transparent"
        ShowInTaskbar="False" ShowActivated="False" Topmost="True" WindowStartupLocation="CenterScreen">
  <Border CornerRadius="10" Background="#05070A" BorderBrush="#33FFE200" BorderThickness="1" SnapsToDevicePixels="True">
    <StackPanel>
      <Image x:Name="Brain" Width="256" Height="256" Margin="0,14,0,0" RenderOptions.BitmapScalingMode="HighQuality"/>
      <TextBlock x:Name="Words" HorizontalAlignment="Center" Margin="0,16,0,0" Foreground="#FFE200" FontFamily="Segoe UI" FontSize="15"/>
    </StackPanel>
  </Border>
</Window>
'@)
        $brain = $window.FindName('Brain'); $words = $window.FindName('Words')
        $brain.Source = $views[0]; $words.Text = $Start.Text
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $timer = New-Object Windows.Threading.DispatcherTimer([Windows.Threading.DispatcherPriority]::Render)
        $timer.Interval = [TimeSpan]::FromMilliseconds(16)
        $timer.Add_Tick({
            if ($Start.Done) { $timer.Stop(); $window.Close(); return }
            $brain.Source = $views[[int][Math]::Floor($clock.Elapsed.TotalSeconds / $turnSeconds * $steps) % $steps]
            if ($words.Text -ne $Start.Text) { $words.Text = $Start.Text }
        })
        $timer.Start()
        $window.ShowDialog() | Out-Null
    } catch {
        $Start.Problem = "$_"
    }
}
$stage = [runspacefactory]::CreateRunspace(); $stage.ApartmentState = 'STA'; $stage.ThreadOptions = 'ReuseThread'; $stage.Open()
$player = [powershell]::Create(); $player.Runspace = $stage
$null = $player.AddScript($screen).AddArgument($start)
$playing = $player.BeginInvoke()

function Close-StartScreen {
    $start.Done = $true
    $null = $playing.AsyncWaitHandle.WaitOne(2000)
}

function Wait-Until([scriptblock]$Done, [int]$TimeoutSec) {
    $end = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $end) {
        if (& $Done) { return $true }
        Start-Sleep -Milliseconds 300
    }
    return $false
}

function Test-DockerPipe { [IO.Directory]::GetFiles('\\.\pipe\') -contains '\\.\pipe\docker_engine' }

try {
    if (-not (Test-DockerPipe)) {
        $docker = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (-not (Test-Path $docker)) { throw 'Docker Desktop is not installed; V.O.I.D. keeps its database there.' }
        $start.Text = 'Starting the database...'
        Start-Process -FilePath $docker -WindowStyle Minimized
        if (-not (Wait-Until { Test-DockerPipe } 180)) { throw 'Docker Desktop did not start within three minutes.' }
        $start.Text = 'Starting V.O.I.D.'
    }

    if (-not (Test-Ollama)) {
        $start.Text = 'Starting Ollama...'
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
        $start.Text = 'Loading the model...'
        Start-ModelWarmup
        $start.Text = 'Starting V.O.I.D.'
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
    # The start screen stays until the window has had time to draw.
    Start-Sleep -Seconds 2
} catch {
    Close-StartScreen
    Show-Problem $_.Exception.Message
    exit 1
} finally {
    Close-StartScreen
}
