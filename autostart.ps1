# Starts MetaTrader 5 (if needed), then the dashboard, and restarts the dashboard if it ever stops.
# The dashboard itself restarts the bots listed in keep_running.json and keeps the phone panel in sync.
# Run by the Windows logon task "Tradebot autostart" (see README).
$ErrorActionPreference = "Continue"
$here = $PSScriptRoot
$mt5 = "C:\Program Files\MetaTrader 5\terminal64.exe"
$pythonw = Join-Path (Split-Path (Get-Command python).Source) "pythonw.exe"
$log = Join-Path $here "autostart.log"

function Write-Line($m) { Add-Content $log ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $m) }

Write-Line "autostart: begin"
if (-not (Get-Process terminal64 -ErrorAction SilentlyContinue)) {
    Write-Line "starting MetaTrader 5"
    Start-Process $mt5
    Start-Sleep 45                        # give MT5 time to log in and load symbols
}

while ($true) {
    if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {
        Start-Sleep 30; continue          # a dashboard is already running (e.g. started by hand)
    }
    Write-Line "starting dashboard"
    $p = Start-Process $pythonw -ArgumentList "dashboard.py" -WorkingDirectory $here -PassThru `
        -RedirectStandardError (Join-Path $here "dashboard_crash.log")
    $p.WaitForExit()
    Write-Line "dashboard stopped (exit $($p.ExitCode)) - restarting in 20 s"
    Start-Sleep 20
}
