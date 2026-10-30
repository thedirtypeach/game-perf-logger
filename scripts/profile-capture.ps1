# Arms a CPU profile capture: press Page Down in game to record N seconds (default 20) of CPU sampling and
# context switches with WPR. One beep = recording, two beeps = saved. Exits after one capture
# or after an hour without a key press.
param([string]$Root = (Split-Path $PSScriptRoot -Parent), [int]$Seconds = 20)

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Start-Process powershell -Verb RunAs -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Root `"$Root`" -Seconds $Seconds"
    return
}

$dir = Join-Path $Root ("profiles\" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Force $dir | Out-Null
$status = Join-Path $dir 'status.txt'
"armed $(Get-Date -Format o)" | Set-Content $status

Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class ProfileHotKey {
    [StructLayout(LayoutKind.Sequential)]
    public struct MSG { public IntPtr hwnd; public uint message; public IntPtr wParam; public IntPtr lParam; public uint time; public int x; public int y; }
    [DllImport("user32.dll")] public static extern bool RegisterHotKey(IntPtr hWnd, int id, uint mods, uint vk);
    [DllImport("user32.dll")] public static extern bool PeekMessage(out MSG msg, IntPtr hWnd, uint min, uint max, uint remove);
}
'@
$MOD_NOREPEAT = 0x4000; $VK_NEXT = 0x22; $WM_HOTKEY = 0x0312
if (-not [ProfileHotKey]::RegisterHotKey([IntPtr]::Zero, 1, $MOD_NOREPEAT, $VK_NEXT)) { "hotkey failed" | Add-Content $status; exit 1 }

$deadline = (Get-Date).AddHours(1)
$msg = New-Object ProfileHotKey+MSG
$pressed = $false
while (-not $pressed -and (Get-Date) -lt $deadline) {
    if ([ProfileHotKey]::PeekMessage([ref]$msg, [IntPtr]::Zero, $WM_HOTKEY, $WM_HOTKEY, 1)) { $pressed = $true; break }
    Start-Sleep -Milliseconds 50
}
if (-not $pressed) { "timed out" | Add-Content $status; exit 0 }

wpr -cancel 2>$null | Out-Null
# Light profile without call stacks (built-in CPU profile is 1.5-3 GB per capture); fall back if it is rejected
wpr -start "$PSScriptRoot\light-cpu.wprp!LightCPU" -filemode *>> (Join-Path $dir 'wpr.txt')
if ($LASTEXITCODE -ne 0) { wpr -start CPU -filemode | Out-Null; $used = 'CPU (fallback)' } else { $used = 'LightCPU' }
"recording $(Get-Date -Format o) profile=$used" | Add-Content $status
[Console]::Beep(880, 150)
Start-Sleep -Seconds $Seconds
"stopping $(Get-Date -Format o)" | Add-Content $status
wpr -stop (Join-Path $dir 'cpu.etl') -skipPdbGen *>> (Join-Path $dir 'wpr.txt')
"saved $(Get-Date -Format o)" | Add-Content $status
[Console]::Beep(880, 120); Start-Sleep -Milliseconds 120; [Console]::Beep(880, 120)
