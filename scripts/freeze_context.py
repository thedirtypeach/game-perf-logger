# For each big frame freeze, prints the system counters and busy processes around that second.
# Usage: python -I freeze_context.py <session dir> [min freeze ms, default 300]
import csv, json, sys
from datetime import datetime, timedelta

D = sys.argv[1]
MIN_MS = float(sys.argv[2]) if len(sys.argv) > 2 else 300

def parse_pm_time(s):
    d, _, frac = s.partition(".")
    return datetime.strptime(f"{d}.{(frac + '000000')[:6]}", "%Y-%m-%d %H:%M:%S.%f")

sess_start = datetime.fromisoformat(json.load(open(f"{D}/session.json", encoding="utf-8-sig"))["start"][:26])
freezes, off, games = [], None, set()
with open(f"{D}/frames.csv", newline="", encoding="utf-8-sig") as fh:
    for row in csv.DictReader(fh):
        try: t = parse_pm_time(row["CPUStartDateTime"]); ft = float(row["MsBetweenPresents"])
        except: continue
        games.add(row["Application"].lower().removesuffix(".exe"))  # processes.csv names have no .exe
        if off is None: off = timedelta(hours=round((sess_start - t).total_seconds() / 3600))
        if ft >= MIN_MS: freezes.append((t + off, ft, row["MsCPUBusy"], row["MsGPUBusy"]))

with open(f"{D}/system.csv", newline="") as fh:
    r = csv.reader(fh); hdr = next(r)
    sysrows = []
    for row in r:
        try: sysrows.append((datetime.strptime(row[0], "%m/%d/%Y %H:%M:%S.%f"), row))
        except: pass
def idx(pat): return [i for i, h in enumerate(hdr) if pat in h]
want = {
    "PagesIn/s": idx("Pages Input/sec"), "AvailMB": idx("Available MBytes"),
    "DPC%tot": [i for i in idx("% DPC Time") if "(_Total)" in hdr[i]],
    "DPC%cpu0": [i for i in idx("% DPC Time") if "(0,0)" in hdr[i]],
    "ProcQ": idx("Processor Queue Length"),
}
disk_read = [i for i in idx("Disk Read Bytes/sec") if "_Total" not in hdr[i]]

procs = []
with open(f"{D}/processes.csv", newline="") as fh:
    for row in csv.DictReader(fh):
        try: procs.append((datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S.%f"), row))
        except: pass

def fmt(v):
    try: x = float(v)
    except: return v
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:.1f}"

for t, ft, cb, gb in freezes:
    print(f"\n### {t:%H:%M:%S.%f}"[:-3] + f"  freeze {ft:.0f} ms  (cpuBusy {float(cb):.0f}, gpuBusy {float(gb):.0f})")
    for st, row in sysrows:
        if abs((st - t).total_seconds()) <= 2:
            vals = "  ".join(f"{k}={fmt(row[v[0]])}" for k, v in want.items() if v)
            reads = ", ".join(f"{hdr[i].split('(')[1].split(')')[0].strip()}={float(row[i])/1e6:.1f}MB/s" for i in disk_read if row[i].strip() and float(row[i]) > 1e6)
            print(f"   {st:%H:%M:%S}  {vals}  disk reads: {reads or '-'}")
    near = [r for pt, r in procs if abs((pt - t).total_seconds()) <= 2.5 and r["process"].lower() not in games]
    near.sort(key=lambda r: -float(r["cpu_pct_one_core"]))
    print("   busiest other processes: " + ", ".join(f"{r['process']} {float(r['cpu_pct_one_core']):.0f}%" for r in near[:6]))

# Baseline for comparison
pin = [float(r[want["PagesIn/s"][0]]) for _, r in sysrows if r[want["PagesIn/s"][0]].strip()]
print(f"\nPages Input/sec over whole session: min {min(pin):,.0f}  median {sorted(pin)[len(pin)//2]:,.0f}  max {max(pin):,.0f}")
tot = [sum(float(r[i]) for i in disk_read if r[i].strip()) for _, r in sysrows]
print(f"total disk reads over whole session: median {sorted(tot)[len(tot)//2]/1e6:.2f} MB/s  max {max(tot)/1e6:.1f} MB/s")
