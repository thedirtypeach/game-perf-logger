# Global hotkey (| by default, i.e. Shift + VK_OEM_5, the US-layout backslash key): each press writes a
# timestamp to markers.csv and beeps. While registered, the key combo is swallowed system-wide.
param([string]$Dir, [string]$StopFile, [int]$Key = 0xDC, [int]$Mods = 0x0004)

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
if (-not [HotKey]::RegisterHotKey([IntPtr]::Zero, 1, $MOD_NOREPEAT -bor $Mods, $Key)) { exit 1 }

$msg = New-Object HotKey+MSG
while (-not (Test-Path $StopFile)) {
    while ([HotKey]::PeekMessage([ref]$msg, [IntPtr]::Zero, $WM_HOTKEY, $WM_HOTKEY, 1)) {
        (Get-Date).ToString('yyyy-MM-dd HH:mm:ss.fff') | Add-Content $out
        [Console]::Beep(880, 120)
    }
    Start-Sleep -Milliseconds 50
}
