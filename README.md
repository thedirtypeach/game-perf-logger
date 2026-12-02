# game-perf-logger

Find out what limits your FPS and what causes stutter in PC games on Windows.

One launcher records, side by side and on one clock:

- every frame (PresentMon): frame time, CPU busy, GPU busy, present mode
- the GPU once a second (nvidia-smi): load, clocks, power, temperature, and the driver's own throttle reasons
- the system once a second (typeperf): per-core load, DPC/interrupt time, memory paging, disk latency, network
- every busy process every 2 s: who else is eating CPU or GPU while you play
- your own "that was a stutter" key presses
- optionally, every HWiNFO sensor

Python scripts then line it all up and answer: GPU-bound or CPU-bound, how often it hitches, and what else was happening when it did.

## Requirements

| Need | For |
|---|---|
| Windows 10/11, English display language | Logging. Admin rights (the script asks via UAC). typeperf counter names are English. |
| [PresentMon](https://github.com/GameTechDev/PresentMon/releases) 2.x console app | Frame timing. Tested with 2.6.0. |
| NVIDIA GPU + driver (`nvidia-smi` ships with it) | GPU log. On other GPUs run with `-Skip gpu`. |
| [HWiNFO](https://www.hwinfo.com/download/) portable, optional | Full sensor log. Tested with 8.34. |
| Python 3.12+ (standard library only) | Analysis. |
| Windows Performance Toolkit, optional (part of the [Windows ADK](https://learn.microsoft.com/windows-hardware/get-started/adk-install); select only "Windows Performance Toolkit") | CPU profiling of a game's threads. |

## Setup

```powershell
git clone https://github.com/thedirtypeach/game-perf-logger.git
```

Put the third-party tools where the scripts look for them (they are not included in this repo):

```
game-perf-logger\
  tools\presentmon\PresentMon.exe    <- rename the downloaded PresentMon-2.x.x-x64.exe
  tools\hwinfo\HWiNFO64.exe          <- unzip HWiNFO portable here (optional)
```

Tell it which games to capture. Edit the default list at the top of `scripts\start-session.ps1`, or pass `-Games` each time. Names are the game's exe as shown in Task Manager > Details.

```powershell
$Games = @('cs2.exe', 'Discovery.exe', 'Mordhau-Win64-Shipping.exe', 'Marvel-Win64-Shipping.exe', 'Wow.exe')
```

## Record a session

1. Double-click `Start Logging.cmd` and accept the UAC prompt.
2. If HWiNFO opens: in the Sensors window click "Logging start" and save to the path the console shows (it is already on your clipboard).
3. Play. Press **|** (Shift + `\`) whenever you feel a stutter or FPS drop; it beeps and records the time.
4. Quit the game, then press **Enter** in the console. (Or create an empty file named `STOP` in the repo folder.)

Options (from PowerShell):

```powershell
.\scripts\start-session.ps1 -Games DungeonCrawler.exe          # add games to the default list
.\scripts\start-session.ps1 -NoHwinfo                          # skip HWiNFO
.\scripts\start-session.ps1 -Skip gpu,processes                # skip any of: presentmon, gpu, counters, processes, markers, hwinfo
.\scripts\start-session.ps1 -HighPriorityPresentMon            # run PresentMon at High priority
```

`-Skip` exists to rule out the loggers themselves: if a game stutters only while logging, drop loggers one at a time.

Each session lands in `sessions\<yyyyMMdd-HHmmss>\`:

| File | Contents |
|---|---|
| `frames.csv` | One row per frame (PresentMon) |
| `gpu.csv` | nvidia-smi, 1 s |
| `system.csv` | typeperf counters, 1 s (counter list in `counters.txt`) |
| `processes.csv` | Processes using >= 1% of a core or of the GPU 3D engine, 2 s |
| `markers.csv` | Your `\|` presses |
| `hwinfo.csv` | HWiNFO log, if you started it |
| `presentmon-err.txt` | PresentMon warnings, incl. lost events |
| `session.json` | Start time, logger PIDs, options |
| `DONE` | Written when the session stopped cleanly |

## Analyze a session

Run from the repo folder. `-I` keeps Python from importing anything from the session folder.

```powershell
python -I scripts\check_loss.py sessions\20261025-004335                # 1. trust check, run first
python -I scripts\analyze.py sessions\20261025-004335 [hwinfo.csv]      # 2. the full report
python -I scripts\spike_timing.py sessions\20261025-004335 [game.exe]   # spikes on a fixed rhythm?
python -I scripts\freeze_context.py sessions\20261025-004335 [300]      # what else happened at each freeze >= N ms
```

| Script | Answers |
|---|---|
| `check_loss.py` | Per minute: logged FPS vs GPU load, and gaps where the GPU was busy the whole time. Those gaps are PresentMon missing frames, not real hitches; distrust frame data for those minutes. |
| `analyze.py` | Per game: average FPS, 1% / 0.1% lows, CPU vs GPU busy, % of frames GPU-bound, spikes and their times, a per-minute table. Then GPU throttle reasons, busiest cores, DPC time, paging, disk latency, top background processes, and any HWiNFO limit flags that fired. |
| `spike_timing.py` | Intervals between spikes. Clusters at 1.0 s or 2.0 s point at something polling (including these loggers). |
| `freeze_context.py` | For each long freeze: paging, memory, DPC, disk reads, and the busiest other processes within 2 s. |

Reading the result:

- **GPU busy ~= frame time** -> GPU-bound. Lower GPU settings or resolution; a faster CPU will not help.
- **CPU busy ~= frame time, GPU busy well below** -> CPU/engine-bound (often one game thread at 100% of a core). GPU settings will not help.
- **Spikes line up with your `|` marks** -> those are the stutters you feel; look at that second in `freeze_context.py`.

## Profile the game's CPU (optional)

When a game is CPU-bound and you want to know where, record a short WPR trace:

```powershell
.\scripts\profile-capture.ps1               # arms a hotkey; 20 s capture by default (-Seconds N)
```

In game, press **Page Down**: one beep = recording, two beeps = saved to `profiles\<stamp>\cpu.etl`. Then, **after you stop playing** (conversion uses a full core and many GB of disk):

```powershell
.\scripts\process-profile.ps1 profiles\<stamp> DungeonCrawler.exe
```

It writes `report.txt`: the game's busiest threads, which modules they run in, the hottest addresses in the game exe (as offsets, comparable between captures of the same build), and why threads wait. The intermediate `dump.csv` (~15 GB per 45 s) is deleted; `cpu.etl` is kept and opens in Windows Performance Analyzer.

## Known limitations

- PresentMon's `--date_time` can be off by whole hours; the scripts correct it from the session start time.
- PresentMon can lose events on long sessions. `check_loss.py` shows which minutes to trust.
- HWiNFO logs are parsed with its default date format (`dd.mm.yyyy`). Set HWiNFO's polling interval in HWiNFO itself.
- HWiNFO itself uses roughly one core; use `-NoHwinfo` when chasing small stutters.
- If a session will not stop (e.g. after a click froze the console), run elevated: `tools\presentmon\PresentMon.exe --terminate_existing_session --session_name GamePerfLog`, then end the leftover `typeperf`, `nvidia-smi`, and `powershell` processes.

## Privacy

Logs contain your computer name, every running process name, and hardware details. `sessions/`, `profiles/`, and `tools/` are gitignored; review anything before sharing it.

## License

MIT. PresentMon, HWiNFO, and the Windows Performance Toolkit are separate products under their own licenses.
