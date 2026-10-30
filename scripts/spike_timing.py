# Lists frame-time spikes and the intervals between them, to spot stutters that repeat on a
# logger's polling period (1 s nvidia-smi/typeperf, 2 s process sampler, HWiNFO polling).
# Usage: python -I spike_timing.py <session dir> [app exe]
import csv, json, sys, statistics as st
from collections import Counter
from datetime import datetime, timedelta

def parse_pm_time(s):
    # PresentMon writes up to 9 fractional digits and may omit the hour's leading zero
    d, _, frac = s.partition(".")
    return datetime.strptime(f"{d}.{(frac + '000000')[:6]}", "%Y-%m-%d %H:%M:%S.%f")

D = sys.argv[1]
APP = sys.argv[2] if len(sys.argv) > 2 else None
sess_start = datetime.fromisoformat(json.load(open(f"{D}/session.json", encoding="utf-8-sig"))["start"][:26])

frames = []
with open(f"{D}/frames.csv", newline="", encoding="utf-8-sig") as fh:
    for row in csv.DictReader(fh):
        if APP and row["Application"] != APP: continue
        try:
            t = parse_pm_time(row["CPUStartDateTime"])
            frames.append((t, float(row["MsBetweenPresents"]), float(row["MsCPUBusy"]), float(row["MsGPUBusy"]), row["Application"]))
        except: pass
if not frames: sys.exit("no frames")
off = timedelta(hours=round((sess_start - frames[0][0]).total_seconds() / 3600))
ft = [f[1] for f in frames]
med = st.median(ft)
print(f"apps: {Counter(f[4] for f in frames)}  frames: {len(frames)}  span: {(frames[-1][0]-frames[0][0]).total_seconds():.0f}s")
print(f"median frame time {med:.2f} ms ({1000/med:.0f} fps)  p99 {sorted(ft)[int(.99*len(ft))]:.1f} ms  max {max(ft):.1f} ms")

spikes = [f for f in frames if f[1] > max(2.5 * med, 8)]
print(f"spikes (> {max(2.5*med, 8):.1f} ms): {len(spikes)}")
for s in spikes[:60]:
    print(f"  {(s[0]+off):%H:%M:%S.%f}"[:-3] + f"  {s[1]:7.1f} ms  cpuBusy {s[2]:7.1f}  gpuBusy {s[3]:7.1f}")
gaps = [(b[0] - a[0]).total_seconds() for a, b in zip(spikes, spikes[1:])]
if gaps:
    print("intervals between spikes (rounded to 0.1 s), most common:")
    print("  ", Counter(round(g, 1) for g in gaps).most_common(12))
    print("fractional second of each spike (clustered = tied to a 1 s poll):")
    print("  ", Counter(round(((s[0]+off).microsecond / 1e6), 1) for s in spikes).most_common(10))
