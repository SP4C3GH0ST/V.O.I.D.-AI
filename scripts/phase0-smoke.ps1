<#
.SYNOPSIS
  V.O.I.D. Phase 0 smoke demonstration: local model + OpenClaw gateway, synthetic data only.
.DESCRIPTION
  Checks prerequisites, runs the Ollama spike, starts the pinned OpenClaw gateway with an isolated
  state directory and a fresh random token, runs the HTTP spike, then stops the gateway.
  Fails visibly on any missing dependency. Does not change system settings.
#>
[CmdletBinding()]
param(
    [string]$Model = 'qwen3:8b'
)
$ErrorActionPreference = 'Stop'
# Native tools (uv, npm) write progress to stderr; that must not abort the script.
$PSNativeCommandUseErrorActionPreference = $false
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Require([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) { throw "Missing prerequisite: $Name" }
}
foreach ($cmd in 'node', 'uv', 'ollama', 'nvidia-smi') { Require $cmd }

$nodeVersion = [version]((node --version).TrimStart('v'))
if (-not (($nodeVersion.Major -eq 24 -and $nodeVersion -ge [version]'24.16.0') -or ($nodeVersion -ge [version]'26.1.0'))) {
    throw "OpenClaw 2026.12.17 needs Node >=24.16.0 <25 or >=26.1.0; found $nodeVersion"
}

$openclaw = Join-Path $root 'spikes\openclaw-runtime\node_modules\.bin\openclaw.cmd'
if (-not (Test-Path $openclaw)) {
    Write-Host 'Installing pinned OpenClaw into spikes\openclaw-runtime ...'
    npm install --prefix (Join-Path $root 'spikes\openclaw-runtime') --no-fund --no-audit | Out-Null
}

try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 5 | Out-Null }
catch { throw 'Ollama is not running on 127.0.0.1:11434. Start the Ollama app and retry.' }
if (-not ((ollama list) -match [regex]::Escape($Model))) { throw "Model $Model is not pulled. Run: ollama pull $Model" }

Write-Host "`n== Ollama spike ($Model) ==" -ForegroundColor Cyan
uv run --python 3.12 --no-project spikes/ollama_spike.py $Model
if ($LASTEXITCODE -ne 0) { throw 'Ollama spike failed' }

Write-Host "`n== OpenClaw gateway ==" -ForegroundColor Cyan
if (Get-NetTCPConnection -LocalPort 18789 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 18789 is already in use; stop the other gateway first.'
}
$state = Join-Path $root 'spikes\.openclaw-state'
New-Item -ItemType Directory -Force $state | Out-Null
$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$token = -join ($bytes | ForEach-Object { $_.ToString('x2') })
Set-Content -NoNewline -Path (Join-Path $state 'spike-token.txt') -Value $token

$psi = New-Object Diagnostics.ProcessStartInfo
$psi.FileName = $openclaw
$psi.Arguments = 'gateway run'
$psi.UseShellExecute = $false
$psi.CreateNoWindow = $true
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$psi.EnvironmentVariables['OPENCLAW_GATEWAY_TOKEN'] = $token
$psi.EnvironmentVariables['OPENCLAW_STATE_DIR'] = $state
$psi.EnvironmentVariables['OPENCLAW_CONFIG_PATH'] = Join-Path $root 'spikes\openclaw-profile\openclaw.json5'
$psi.EnvironmentVariables['OPENCLAW_DISABLE_BONJOUR'] = '1'
$psi.EnvironmentVariables['OPENCLAW_SKIP_CHANNELS'] = '1'
$psi.EnvironmentVariables['OPENCLAW_NO_RESPAWN'] = '1'
$psi.EnvironmentVariables['OPENCLAW_EXEC_SHELL_SNAPSHOT'] = '0'
$gateway = [Diagnostics.Process]::Start($psi)
$logPath = Join-Path $state 'gateway-smoke.log'
$stdoutTask = $gateway.StandardOutput.ReadToEndAsync()
$stderrTask = $gateway.StandardError.ReadToEndAsync()

try {
    # The HTTP listener opens before the model-runtime sidecars, and early requests get 503 or 400.
    # The read-only session_status tool only answers 200 once the agent runtime is serving.
    $ready = $false
    for ($i = 0; $i -lt 60 -and -not $gateway.HasExited; $i++) {
        try {
            Invoke-WebRequest -UseBasicParsing -Method Post http://127.0.0.1:18789/tools/invoke -Headers @{ Authorization = "Bearer $token" } -ContentType 'application/json' -Body '{"tool":"session_status","args":{}}' -TimeoutSec 5 | Out-Null
            $ready = $true; break
        } catch { Start-Sleep 2 }
    }
    if (-not $ready) { throw "Gateway did not become ready (exited: $($gateway.HasExited), code: $(if ($gateway.HasExited) { $gateway.ExitCode }))" }
    $listeners = Get-NetTCPConnection -LocalPort 18789 -State Listen | Select-Object -ExpandProperty LocalAddress -Unique
    if ($listeners | Where-Object { $_ -ne '127.0.0.1' }) { throw "Gateway is listening beyond loopback: $listeners" }
    Write-Host "Gateway ready on 127.0.0.1:18789"

    Write-Host "`n== OpenClaw HTTP spike ==" -ForegroundColor Cyan
    uv run --python 3.12 --no-project spikes/openclaw_http_spike.py
    if ($LASTEXITCODE -ne 0) { throw 'OpenClaw HTTP spike failed' }
}
finally {
    if (-not $gateway.HasExited) {
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($gateway.Id)" | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Stop-Process -Id $gateway.Id -Force -ErrorAction SilentlyContinue
    }
    $gateway.WaitForExit(10000) | Out-Null
    Set-Content -Path $logPath -Value ($stdoutTask.Result + $stderrTask.Result)
    Remove-Item (Join-Path $state 'spike-token.txt') -ErrorAction SilentlyContinue
    Write-Host "Gateway stopped. Log: $logPath"
}

$abort = Select-String -Path $logPath -Pattern 'caller_signal_aborted|ClientDisconnectError' -Quiet
Write-Host ("Disconnect cancellation observed in gateway log: " + $(if ($abort) { 'yes' } else { 'NO' }))
Write-Host "`nPhase 0 smoke demonstration complete. Results: spikes\results\" -ForegroundColor Green
