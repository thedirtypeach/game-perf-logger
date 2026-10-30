# Global hotkey (Page Up by default): each press writes a timestamp to markers.csv and beeps.
param([string]$Dir, [string]$StopFile, [int]$Key = 0x21)

Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class HotKey {
    [StructLayout(LayoutKind.Sequential)]
    public struct MSG { public IntPtr hwnd; public uint message; public IntPtr wParam; public IntPtr lParam; public uint time; public int x; public int y; }
    [DllImport("user32.dll")] public static extern bool RegisterHotKey(IntPtr hWnd, int id, uint mods, uint vk);
    [DllImport("user32.dll")] public static extern bool PeekMessage(out MSG msg, IntPtr hWnd, uint min, uint max, uint remove);
}
'@

$out = Join-Path $Dir 'markers.csv'
if (-not (Test-Path $out)) { 'time' | Set-Content $out }
$MOD_NOREPEAT = 0x4000; $WM_HOTKEY = 0x0312
if (-not [HotKey]::RegisterHotKey([IntPtr]::Zero, 1, $MOD_NOREPEAT, $Key)) { exit 1 }

$msg = New-Object HotKey+MSG
while (-not (Test-Path $StopFile)) {
    while ([HotKey]::PeekMessage([ref]$msg, [IntPtr]::Zero, $WM_HOTKEY, $WM_HOTKEY, 1)) {
        (Get-Date).ToString('yyyy-MM-dd HH:mm:ss.fff') | Add-Content $out
        [Console]::Beep(880, 120)
    }
    Start-Sleep -Milliseconds 50
}
