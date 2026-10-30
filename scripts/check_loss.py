# Per-minute check of frame logging health: compares logged FPS with GPU load and counts
# frame gaps where the GPU was "busy" for the whole gap, which means PresentMon missed presents
# rather than the game actually hitching.
# Usage: python -I check_loss.py <session dir>
import csv, json, os, sys
from collections import defaultdict, Counter
from datetime import datetime, timedelta

def parse_pm_time(s):
    # PresentMon writes up to 9 fractional digits and may omit the hour's leading zero
    d, _, frac = s.partition(".")
    return datetime.strptime(f"{d}.{(frac + '000000')[:6]}", "%Y-%m-%d %H:%M:%S.%f")

D = sys.argv[1]
sess_start = datetime.fromisoformat(json.load(open(f"{D}/session.json", encoding="utf-8-sig"))["start"][:26])

mins = defaultdict(lambda: {"n": 0, "sum": 0.0, "gaps": 0, "gap_ms": 0.0, "modes": Counter(), "gpu_eq": 0})
off = None
with open(f"{D}/frames.csv", newline="", encoding="utf-8-sig") as fh:
    for row in csv.DictReader(fh):
        try:
            t = parse_pm_time(row["CPUStartDateTime"])
            ft = float(row["MsBetweenPresents"]); gb = float(row["MsGPUBusy"])
        except: continue
        if off is None:
            # PresentMon's --date_time can be off by whole hours; align to the session start
            off = timedelta(hours=round((sess_start - t).total_seconds() / 3600))
        t += off
        m = mins[(row["Application"], t.strftime("%H:%M"))]
        m["n"] += 1; m["sum"] += ft
        m["modes"][row["PresentMode"].split(":")[0]] += 1
        if ft > 50:
            m["gaps"] += 1; m["gap_ms"] += ft
            if gb > 0.8 * ft: m["gpu_eq"] += 1

gpu = defaultdict(list)
if os.path.exists(f"{D}/gpu.csv"):  # absent when the session ran with -Skip gpu
    with open(f"{D}/gpu.csv", newline="") as fh:
        r = csv.reader(fh, skipinitialspace=True); next(r)
        for row in r:
            try:
                t = datetime.strptime(row[0], "%Y/%m/%d %H:%M:%S.%f")
                gpu[t.strftime("%H:%M")].append((float(row[1].split()[0]), float(row[5].split()[0])))
            except: pass

print(f"time offset applied: {off}")
print("app | min | frames | logged fps | gaps>50ms | gap secs | gaps w/ GPU busy whole gap (lost events) | GPU util | GPU W | present mode")
for (app, k) in sorted(mins, key=lambda x: (x[1], x[0])):
    m = mins[(app, k)]; g = gpu.get(k, [])
    gu = sum(x[0] for x in g) / len(g) if g else 0; gw = sum(x[1] for x in g) / len(g) if g else 0
    print(f"{app} | {k} | {m['n']:6d} | {1000*m['n']/max(m['sum'],1):10.0f} | {m['gaps']:9d} | {m['gap_ms']/1000:8.1f} | {m['gpu_eq']:5d} | {gu:8.0f} | {gw:5.0f} | {dict(m['modes'])}")
