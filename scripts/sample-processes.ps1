# Every few seconds, records each process using >= 1% of a core or >= 1% of the GPU's 3D engine.
param([string]$Dir, [string]$StopFile, [int]$Interval = 2)

$out = Join-Path $Dir 'processes.csv'
'time,process,pid,cpu_pct_one_core,working_set_mb,gpu_3d_pct' | Set-Content $out

$prev = @{}
$tPrev = Get-Date
while (-not (Test-Path $StopFile)) {
    Start-Sleep -Seconds $Interval
    $now = Get-Date
    $dt = ($now - $tPrev).TotalSeconds
    $tPrev = $now
    $stamp = $now.ToString('yyyy-MM-dd HH:mm:ss.fff')

    $gpu = @{}
    try {
        (Get-Counter '\GPU Engine(*engtype_3D)\Utilization Percentage' -ErrorAction Stop).CounterSamples | ForEach-Object {
            if ($_.InstanceName -match 'pid_(\d+)_') { $gpu[[int]$matches[1]] += $_.CookedValue }
        }
    } catch {}

    $cur = @{}
    $rows = New-Object System.Collections.Generic.List[string]
    foreach ($p in Get-Process) {
        try { $cpu = $p.TotalProcessorTime.TotalSeconds } catch { continue }
        if ($null -eq $cpu) { continue }
        $cur[$p.Id] = $cpu
        if (-not $prev.ContainsKey($p.Id)) { continue }
        $pct = ($cpu - $prev[$p.Id]) / $dt * 100
        $g = [double]$gpu[$p.Id]
        if ($pct -ge 1 -or $g -ge 1) {
            $rows.Add(('{0},{1},{2},{3:N1},{4},{5:N1}' -f $stamp, $p.Name, $p.Id, $pct, [int]($p.WorkingSet64 / 1MB), $g))
        }
    }
    $prev = $cur
    if ($rows.Count) { Add-Content $out $rows }
}
