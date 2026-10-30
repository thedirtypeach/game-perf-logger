# Turns a profile capture into report.txt, then deletes the huge text dump (15+ GB for 45 s).
# The cpu.etl is kept so the profile can be re-analyzed or opened in WPA.
# Usage: process-profile.ps1 <profile folder> <game exe, e.g. DungeonCrawler.exe>
param([Parameter(Mandatory)][string]$Dir, [Parameter(Mandatory)][string]$Exe)

$xperf = 'C:\Program Files (x86)\Windows Kits\10\Windows Performance Toolkit\xperf.exe'
$dump = Join-Path $Dir 'dump.csv'
if (-not (Test-Path $dump)) { & $xperf -i (Join-Path $Dir 'cpu.etl') -o $dump -a dumper *> (Join-Path $Dir 'xperf.txt') }
python -I (Join-Path $PSScriptRoot 'analyze_profile.py') $dump $Exe *> (Join-Path $Dir 'report.txt')
if ($LASTEXITCODE -eq 0) { Remove-Item -LiteralPath $dump } else { "analysis failed; kept $dump" }
Get-Content (Join-Path $Dir 'report.txt')
