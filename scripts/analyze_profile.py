# Breaks down a WPR CPU capture for one game: which modules its busiest threads run in, the
# hottest code addresses in the game exe (as offsets, so two captures of the same build can be
# compared), and what those threads wait on when they are not running.
# Input is the text dump from:  xperf -i cpu.etl -o dump.csv -a dumper
# Usage: python -I analyze_profile.py <dump.csv> <process exe name, e.g. DungeonCrawler.exe>
import sys
from collections import Counter, defaultdict

DUMP, EXE = sys.argv[1], sys.argv[2].lower()

target_pids = set()
exe_base = {}                       # pid -> image base of the exe, to turn addresses into offsets
samples = defaultdict(Counter)      # tid -> Counter(module)
hot = defaultdict(Counter)          # tid -> Counter(exe offset bucket)
thread_start = {}
thread_total = Counter()
waits = defaultdict(Counter)        # tid -> Counter(state/wait reason) when switched out
wait_ms = Counter()                 # tid -> total ms spent waiting before being switched back in
switch_in = Counter()
all_proc_samples = Counter()
cpu_samples = Counter()
total_samples = 0
first_ts = last_ts = None

def proc_name(field):
    # "DungeonCrawler.exe (1234)" -> ("dungeoncrawler.exe", 1234)
    field = field.strip()
    name, _, pid = field.rpartition("(")
    try: return name.strip().lower(), int(pid.strip()[:-1])
    except ValueError: return field.lower(), None

with open(DUMP, encoding="utf-8", errors="replace") as fh:
    for line in fh:
        ev = line[:24].strip().rstrip(",")
        if ev not in ("SampledProfile", "CSwitch", "I-DCStart", "I-Start", "P-DCStart", "P-Start"): continue
        row = [c.strip() for c in line.split(",")]
        if not row[1][:1].isdigit(): continue          # the header line describing this event's columns
        try:
            if ev == "SampledProfile":
                # SampledProfile, TimeStamp, Process Name ( PID), ThreadID, PrgrmCtr, CPU, ThreadStartImage!Function, Image!Function, ...
                name, pid = proc_name(row[2])
                ts = int(row[1]); first_ts = first_ts or ts; last_ts = ts
                total_samples += 1
                all_proc_samples[name] += 1
                if pid in target_pids:
                    tid = int(row[3]); thread_total[tid] += 1; cpu_samples[int(row[5])] += 1
                    thread_start.setdefault(tid, row[6].split("!")[-1] if "!" in row[6] else row[6])
                    module = row[7].split("!")[0].lower() or "unknown"
                    samples[tid][module] += 1
                    if module == EXE and pid in exe_base:
                        hot[tid][(int(row[4], 16) - exe_base[pid]) & ~0xFF] += 1
            elif ev == "CSwitch":
                # CSwitch, TimeStamp, New Process Name ( PID), New TID, NPri, NQnt, TmSinceLast, WaitTime,
                #          Old Process Name ( PID), Old TID, OPri, OQnt, OldState, Wait Reason, ...
                _, npid = proc_name(row[2])
                _, opid = proc_name(row[8])
                if npid in target_pids:
                    tid = int(row[3]); switch_in[tid] += 1; wait_ms[tid] += int(row[7]) / 1000
                if opid in target_pids:
                    waits[int(row[9])][f"{row[12]}/{row[13]}"] += 1
            else:
                # P-/I- events: Process Name ( PID) in column 2; images have BaseAddr, EndAddr, ..., FileName in column 8
                name, pid = proc_name(row[2])
                if ev.startswith("P-") and name == EXE: target_pids.add(pid)
                if ev.startswith("I-") and row[8].strip('"').split("\\")[-1].lower() == EXE:
                    target_pids.add(pid); exe_base[pid] = int(row[3], 16)
        except (ValueError, IndexError):
            continue

if not target_pids:
    sys.exit(f"{EXE} not found in the capture. Processes seen: {', '.join(n for n, _ in all_proc_samples.most_common(10))}")

secs = (last_ts - first_ts) / 1e6 if first_ts else 0
print(f"capture length ~{secs:.0f} s, total CPU samples: {total_samples:,}  (1 sample = ~1 ms of one core)")
print("busiest processes:", ", ".join(f"{n} {c:,}" for n, c in all_proc_samples.most_common(10)))
game_total = sum(thread_total.values())
print(f"\n{EXE}: {game_total:,} samples = {game_total/secs/1000 if secs else 0:.2f} cores on average, {len(thread_total)} threads")
agg = Counter()
for c in samples.values(): agg.update(c)
print("whole game, by module:")
for m, c in agg.most_common(12): print(f"   {m:40s} {c:8,}  {100*c/game_total:5.1f}%")
for tid, n in thread_total.most_common(5):
    busy = 100 * n / (secs * 1000) if secs else 0
    print(f"\n--- thread {tid} (starts in {thread_start.get(tid)}): {n:,} samples = {busy:.0f}% of one core")
    for m, c in samples[tid].most_common(8): print(f"   {m:40s} {c:8,}  {100*c/n:5.1f}%")
    if hot[tid]:
        print("   hottest exe offsets: " + ", ".join(f"+0x{o:x} {100*c/n:.1f}%" for o, c in hot[tid].most_common(8)))
    w = waits.get(tid)
    if w:
        tot = sum(w.values())
        print(f"   switched out {tot:,} times, waited {wait_ms[tid]:,.0f} ms total; state/wait reason: " +
              ", ".join(f"{k} {v}" for k, v in w.most_common(5)))
