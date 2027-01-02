# What is on the screen while V.O.I.D. starts or is updated: the turning brain and one line of text. Dot-source it, call
# Open-StartScreen, and change $start.Text as the work goes on.
#
# It has a thread of its own, so the brain keeps turning while the script waits for Docker or Ollama. Nothing depends on
# it: without it the work is done just the same.

function Open-StartScreen([string]$Text) {
    $script:start = [hashtable]::Synchronized(@{ Text = $Text; Done = $false; Picture = Join-Path $script:Root 'apps\desktop\assets\splash.jpg' })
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
    $script:player = [powershell]::Create(); $script:player.Runspace = $stage
    $null = $script:player.AddScript($screen).AddArgument($script:start)
    $script:playing = $script:player.BeginInvoke()
}

function Close-StartScreen {
    $script:start.Done = $true
    $null = $script:playing.AsyncWaitHandle.WaitOne(2000)
}
