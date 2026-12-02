# Starts a performance logging session: frame timing, GPU, system counters, per-process load, stutter markers, HWiNFO.
# Run it, play, then quit the game and press Enter in this window (or create perf-logs\STOP).
# -Skip takes any of: presentmon, gpu, counters, processes, markers, hwinfo (to find a logger that causes stutter).
# -Games takes extra game exe names to capture frames from, on top of the defaults below.
param([string]$Root = (Split-Path $PSScriptRoot -Parent), [switch]$NoHwinfo, [string[]]$Skip = @(), [switch]$HighPriorityPresentMon, [string[]]$Games = @())
$Games = @('cs2.exe', 'Discovery.exe', 'Mordhau-Win64-Shipping.exe', 'Marvel-Win64-Shipping.exe', 'Wow.exe') +
         @($Games -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }) | Select-Object -Unique
$Skip = @($Skip -split ',' | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ })
if ($NoHwinfo) { $Skip += 'hwinfo' }

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    # PresentMon's ETW tracing and HWiNFO's sensor access both need admin.
    $argList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Root `"$Root`""
    if ($Skip) { $argList += " -Skip $($Skip -join ',')" }
    if ($HighPriorityPresentMon) { $argList += ' -HighPriorityPresentMon' }
    $argList += " -Games $($Games -join ',')"
    Start-Process powershell -Verb RunAs -ArgumentList $argList
    return
}

$host.UI.RawUI.WindowTitle = 'Perf logging session'

# A click in the window starts QuickEdit selection, which freezes this script at its next output
# and kept a session from stopping. Turn QuickEdit off for this console.
try {
    Add-Type -Name ConsoleMode -Namespace Win32 -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int h);
[DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out uint m);
[DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, uint m);
'@
    $stdin = [Win32.ConsoleMode]::GetStdHandle(-10); $mode = 0
    if ([Win32.ConsoleMode]::GetConsoleMode($stdin, [ref]$mode)) {
        $ENABLE_QUICK_EDIT_MODE = 0x40; $ENABLE_EXTENDED_FLAGS = 0x80
        [void][Win32.ConsoleMode]::SetConsoleMode($stdin, ($mode -band -bnot $ENABLE_QUICK_EDIT_MODE) -bor $ENABLE_EXTENDED_FLAGS)
    }
} catch {}
$stamp    = Get-Date -Format 'yyyyMMdd-HHmmss'
$dir      = Join-Path $Root "sessions\$stamp"
$tools    = Join-Path $Root 'tools'
$scripts  = Join-Path $Root 'scripts'
$stopFile = Join-Path $Root 'STOP'
New-Item -ItemType Directory -Force $dir | Out-Null
Remove-Item $stopFile -ErrorAction SilentlyContinue

$children = @()

# Frame timing (per frame, includes GPU busy time and display latency).
# Input tracking is off because PresentMon fell behind and dropped present events in the first
# session. High priority is opt-in: it was on when Mordhau stuttered. Its stderr is kept so
# lost-event warnings are visible.
$pm = Join-Path $tools 'presentmon\PresentMon.exe'
if ($Skip -notcontains 'presentmon') {
    $pmProc = Start-Process $pm -NoNewWindow -PassThru `
        -RedirectStandardOutput "$dir\presentmon-out.txt" -RedirectStandardError "$dir\presentmon-err.txt" -ArgumentList @(
        ($Games | ForEach-Object { '--process_name', $_ }) +
        '--output_file', "`"$dir\frames.csv`"", '--date_time', '--no_track_input',
        '--session_name', 'GamePerfLog', '--stop_existing_session', '--no_console_stats')
    if ($HighPriorityPresentMon) { Start-Sleep -Milliseconds 500; try { $pmProc.PriorityClass = 'High' } catch {} }
    $children += $pmProc
}

# GPU clocks, power, temperature and the driver's own slowdown reasons, once per second
$gpuQuery = 'timestamp,utilization.gpu,utilization.memory,clocks.gr,clocks.mem,power.draw,power.limit,temperature.gpu,fan.speed,memory.used,memory.total,pstate,' +
            'clocks_event_reasons.active,clocks_event_reasons.sw_power_cap,clocks_event_reasons.hw_slowdown,' +
            'clocks_event_reasons.hw_thermal_slowdown,clocks_event_reasons.sw_thermal_slowdown,pcie.link.gen.current,pcie.link.width.current'
if ($Skip -notcontains 'gpu') {
    $children += Start-Process nvidia-smi -WindowStyle Hidden -PassThru -ArgumentList "--query-gpu=$gpuQuery --format=csv -l 1 -f `"$dir\gpu.csv`""
}

# System counters: per-core load and effective clock, DPC/interrupt time, memory, disk, network
$counterFile = Join-Path $dir 'counters.txt'
@(
    '\Processor Information(*)\% Processor Utility'
    '\Processor Information(*)\% Processor Performance'
    '\Processor Information(*)\% DPC Time'
    '\Processor Information(*)\% Interrupt Time'
    '\System\Processor Queue Length'
    '\System\Context Switches/sec'
    '\Memory\Available MBytes'
    '\Memory\Committed Bytes'
    '\Memory\Pages Input/sec'
    '\PhysicalDisk(*)\Disk Read Bytes/sec'
    '\PhysicalDisk(*)\Disk Write Bytes/sec'
    '\PhysicalDisk(*)\Avg. Disk sec/Transfer'
    '\PhysicalDisk(*)\% Idle Time'
    '\Network Interface(*)\Bytes Total/sec'
) | Set-Content $counterFile -Encoding ascii
if ($Skip -notcontains 'counters') {
    $children += Start-Process typeperf -WindowStyle Hidden -PassThru -ArgumentList "-cf `"$counterFile`" -si 1 -f CSV -o `"$dir\system.csv`" -y"
}

# Per-process CPU and GPU usage, to catch background apps
if ($Skip -notcontains 'processes') {
    $children += Start-Process powershell -WindowStyle Hidden -PassThru -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$scripts\sample-processes.ps1`" -Dir `"$dir`" -StopFile `"$stopFile`""
}

# | = "a stutter just happened" marker
if ($Skip -notcontains 'markers') {
    $children += Start-Process powershell -WindowStyle Hidden -PassThru -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$scripts\marker-hotkey.ps1`" -Dir `"$dir`" -StopFile `"$stopFile`""
}

$hwinfo = $null
if ($Skip -notcontains 'hwinfo') {
    $hwinfo = Start-Process (Join-Path $tools 'hwinfo\HWiNFO64.exe') -PassThru
    Set-Clipboard "$dir\hwinfo.csv"
}

@{ start = (Get-Date -Format o); dir = $dir; pids = @($children.Id); skipped = @($Skip); highPriorityPresentMon = [bool]$HighPriorityPresentMon } | ConvertTo-Json | Set-Content "$dir\session.json"

Write-Host ''
Write-Host "  Logging to: $dir" -ForegroundColor Cyan
Write-Host ''
if ($hwinfo) {
    Write-Host '  HWiNFO: in the Sensors window, click the "Logging start" button (bottom bar, green +)' -ForegroundColor Yellow
    Write-Host "          and save as: $dir\hwinfo.csv   (already on your clipboard - just paste)" -ForegroundColor Yellow
    Write-Host '          (If the warning about the ASUS EC sensor appears, choose "Do not monitor this sensor".)' -ForegroundColor Yellow
    Write-Host ''
}
Write-Host '  Now play. Press | (Shift + \) whenever you feel a stutter or FPS drop (you will hear a beep).'
Write-Host '  When finished, quit the game and press ENTER here.' -ForegroundColor Green
Write-Host ''

while (-not (Test-Path $stopFile)) {
    if ([Console]::KeyAvailable -and [Console]::ReadKey($true).Key -eq 'Enter') { break }
    Start-Sleep -Milliseconds 500
}

Write-Host '  Stopping...'
New-Item -ItemType File -Force $stopFile | Out-Null
if ($Skip -notcontains 'presentmon') { & $pm --terminate_existing_session --session_name GamePerfLog | Out-Null }
Start-Sleep -Seconds 3
foreach ($c in $children) { if (-not $c.HasExited) { Stop-Process -Id $c.Id -Force -ErrorAction SilentlyContinue } }
if ($hwinfo -and -not $hwinfo.HasExited) {
    [void]$hwinfo.CloseMainWindow(); Start-Sleep -Seconds 2
    if (-not $hwinfo.HasExited) { Stop-Process -Id $hwinfo.Id -Force -ErrorAction SilentlyContinue }
}
Remove-Item $stopFile -ErrorAction SilentlyContinue
Set-Content "$dir\DONE" (Get-Date -Format o)
Write-Host "  Done. Logs saved in $dir" -ForegroundColor Green
Start-Sleep -Seconds 4
