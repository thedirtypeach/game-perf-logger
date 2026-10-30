import csv, json, os, sys, statistics as st
from collections import defaultdict, Counter
from datetime import datetime, timedelta

def parse_pm_time(s):
    # PresentMon writes up to 9 fractional digits and may omit the hour's leading zero
    d, _, frac = s.partition(".")
    return datetime.strptime(f"{d}.{(frac + '000000')[:6]}", "%Y-%m-%d %H:%M:%S.%f")

D = sys.argv[1]
HW = sys.argv[2] if len(sys.argv) > 2 else None  # HWiNFO CSV; omit for sessions run with -Skip hwinfo
csv.field_size_limit(10**8)

def f(x):
    try: return float(x)
    except: return None

def pct(v, p):
    if not v: return None
    s = sorted(v); k = (len(s) - 1) * p / 100
    lo = int(k); hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)

session = json.load(open(f"{D}/session.json", encoding="utf-8-sig"))
sess_start = datetime.fromisoformat(session["start"][:26])
sess_start = sess_start.replace(tzinfo=None)

# ---------- frames ----------
print("=" * 70); print("FRAMES"); print("=" * 70)
apps = defaultdict(lambda: defaultdict(list))
first_t = None
with open(f"{D}/frames.csv", newline="", encoding="utf-8-sig") as fh:
    r = csv.DictReader(fh)
    for row in r:
        try: t = parse_pm_time(row["CPUStartDateTime"])
        except: continue
        if first_t is None: first_t = t
        a = apps[(row["Application"], row["SwapChainAddress"])]
        a["t"].append(t)
        for k in ("MsBetweenPresents", "MsBetweenDisplayChange", "MsCPUBusy", "MsCPUWait", "MsGPUBusy", "MsGPUWait", "MsGPUTime", "MsAllInputToPhotonLatency", "MsUntilDisplayed"):
            a[k].append(f(row.get(k)))  # input-latency columns are absent with --no_track_input
        a["mode"].append(row["PresentMode"])
        a["sync"].append(row["SyncInterval"])
        a["tear"].append(row["AllowsTearing"])

# PresentMon wrote times with a whole-hour offset; align to wall clock using session start
offset = timedelta(hours=round((sess_start - first_t).total_seconds() / 3600))
print(f"time offset applied to frame timestamps: {offset}")

game_windows = {}
for (app, sc), a in sorted(apps.items(), key=lambda kv: -len(kv[1]["t"])):
    n = len(a["t"])
    if n < 1000: continue
    t0, t1 = a["t"][0] + offset, a["t"][-1] + offset
    dur = (t1 - t0).total_seconds()
    game_windows.setdefault(app, []).append((t0, t1))
    ft = [x for x in a["MsBetweenPresents"] if x and x > 0]
    fps = [1000 / x for x in ft]
    print(f"\n--- {app}  swapchain {sc}  frames={n}  {t0:%H:%M:%S} -> {t1:%H:%M:%S} ({dur/60:.1f} min)")
    print(f"present modes: {Counter(a['mode']).most_common(4)}")
    print(f"sync interval: {Counter(a['sync']).most_common(3)}   allows tearing: {Counter(a['tear']).most_common(2)}")
    print(f"avg FPS {n/dur:.1f} | median frametime {pct(ft,50):.2f} ms ({1000/pct(ft,50):.0f} fps)")
    print(f"1% low {1000/pct(ft,99):.0f} fps ({pct(ft,99):.2f} ms) | 0.1% low {1000/pct(ft,99.9):.0f} fps ({pct(ft,99.9):.2f} ms) | max {max(ft):.1f} ms")
    cb = [x for x in a["MsCPUBusy"] if x is not None]; gb = [x for x in a["MsGPUBusy"] if x is not None]
    print(f"median CPU busy {pct(cb,50):.2f} ms | median GPU busy {pct(gb,50):.2f} ms | p99 CPU busy {pct(cb,99):.2f} | p99 GPU busy {pct(gb,99):.2f}")
    # which side limits each frame
    gpu_lim = cpu_lim = 0
    for fr, c, g in zip(a["MsBetweenPresents"], a["MsCPUBusy"], a["MsGPUBusy"]):
        if not fr or c is None or g is None: continue
        if g >= 0.9 * fr: gpu_lim += 1
        else: cpu_lim += 1
    tot = gpu_lim + cpu_lim
    print(f"frames where GPU busy >= 90% of frame time (GPU-bound): {100*gpu_lim/tot:.1f}%  else CPU/other-bound: {100*cpu_lim/tot:.1f}%")
    lat = [x for x in a["MsAllInputToPhotonLatency"] if x]
    if lat: print(f"input-to-photon latency median {pct(lat,50):.1f} ms, p95 {pct(lat,95):.1f} ms")
    # spikes: frame > 2.5x median of previous 120 frames and > 8 ms
    spikes = []
    win = []
    for i, x in enumerate(a["MsBetweenPresents"]):
        if not x: continue
        if len(win) >= 60:
            m = st.median(win)
            if x > 2.5 * m and x > 8:
                spikes.append((a["t"][i] + offset, x, m, a["MsCPUBusy"][i], a["MsGPUBusy"][i]))
        win.append(x)
        if len(win) > 120: win.pop(0)
    print(f"spikes (>2.5x local median and >8 ms): {len(spikes)}  ({len(spikes)/(dur/60):.2f}/min)")
    for s in sorted(spikes, key=lambda s: -s[1])[:12]:
        print(f"   {s[0]:%H:%M:%S.%f}"[:-3] + f"  {s[1]:.1f} ms (local median {s[2]:.1f})  cpuBusy {s[3]}  gpuBusy {s[4]}")
    # per-minute
    print("per-minute: time | avg fps | 1% low | med CPU busy | med GPU busy")
    buckets = defaultdict(lambda: ([], [], []))
    for t, x, c, g in zip(a["t"], a["MsBetweenPresents"], a["MsCPUBusy"], a["MsGPUBusy"]):
        if not x: continue
        b = buckets[(t + offset).strftime("%H:%M")]
        b[0].append(x); b[1].append(c or 0); b[2].append(g or 0)
    for k in sorted(buckets):
        x, c, g = buckets[k]
        if len(x) < 100: continue
        print(f"   {k} | {1000*len(x)/sum(x):6.0f} | {1000/pct(x,99):5.0f} | {pct(c,50):5.2f} | {pct(g,50):5.2f}")
    a["spikes"] = spikes

def in_game(t):
    for ws in game_windows.values():
        for t0, t1 in ws:
            if t0 <= t <= t1: return True
    return False

# ---------- GPU ----------
if not os.path.exists(f"{D}/gpu.csv"):  # absent when that logger was skipped
    print("\n(gpu.csv not logged; section skipped)")
else:
    print("\n" + "=" * 70); print("GPU (nvidia-smi)"); print("=" * 70)
    rows = []
    with open(f"{D}/gpu.csv", newline="") as fh:
        r = csv.reader(fh, skipinitialspace=True)
        hdr = next(r)
        for row in r:
            if len(row) != len(hdr): continue
            d = dict(zip(hdr, row))
            try: t = datetime.strptime(d["timestamp"], "%Y/%m/%d %H:%M:%S.%f")
            except: continue
            if in_game(t): rows.append(d)
    def num(s): return f(s.split()[0]) if s and s.split() else None
    for col in ("utilization.gpu [%]", "clocks.current.graphics [MHz]", "power.draw [W]", "temperature.gpu", "fan.speed [%]", "memory.used [MiB]"):
        v = [num(d[col]) for d in rows if num(d[col]) is not None]
        print(f"{col:32s} median {pct(v,50):8.1f}  p5 {pct(v,5):8.1f}  p95 {pct(v,95):8.1f}  max {max(v):8.1f}")
    for col in hdr:
        if col.startswith("clocks_event_reasons.") and col != "clocks_event_reasons.active":
            c = Counter(d[col] for d in rows)
            print(f"{col:45s} {dict(c)}")
    print("active reasons bitmask:", Counter(d["clocks_event_reasons.active"] for d in rows).most_common(6))
    print("pstate:", Counter(d["pstate"] for d in rows).most_common(3), " pcie:", Counter((d["pcie.link.gen.current"], d["pcie.link.width.current"]) for d in rows).most_common(2))

# ---------- system counters ----------
if not os.path.exists(f"{D}/system.csv"):  # absent when that logger was skipped
    print("\n(system.csv not logged; section skipped)")
else:
    print("\n" + "=" * 70); print("SYSTEM COUNTERS (in-game samples)"); print("=" * 70)
    with open(f"{D}/system.csv", newline="") as fh:
        r = csv.reader(fh)
        hdr = next(r)
        data = []
        for row in r:
            try: t = datetime.strptime(row[0], "%m/%d/%Y %H:%M:%S.%f")
            except: continue
            if in_game(t): data.append(row)
    print(f"in-game samples: {len(data)}")
    def cols(pat, excl=None):
        return [i for i, h in enumerate(hdr) if pat in h and (excl is None or excl not in h)]
    def series(i): return [f(row[i]) for row in data if i < len(row) and f(row[i]) is not None]
    util_cols = [i for i in cols("% Processor Utility") if "_Total" not in hdr[i]]
    core_max = []
    for row in data:
        vals = [f(row[i]) for i in util_cols if f(row[i]) is not None]
        if vals: core_max.append(max(vals))
    print(f"busiest logical CPU each second: median {pct(core_max,50):.0f}%  p95 {pct(core_max,95):.0f}%")
    core_avg = []
    for i in util_cols:
        s = series(i)
        if s: core_avg.append((st.mean(s), hdr[i].split("(")[1].split(")")[0]))
    core_avg.sort(reverse=True)
    print("top logical CPUs by avg utility:", ", ".join(f"{n}={v:.0f}%" for v, n in core_avg[:8]))
    print("lowest:", ", ".join(f"{n}={v:.0f}%" for v, n in core_avg[-4:]))
    for i in cols("(_Total)\\% Processor Utility") + cols("(_Total)\\% Processor Performance") + cols("(_Total)\\% DPC Time") + cols("(_Total)\\% Interrupt Time"):
        s = series(i); print(f"{hdr[i].split('\\\\')[-2] + '\\\\' + hdr[i].split('\\\\')[-1]:55s} median {pct(s,50):7.2f}  p99 {pct(s,99):7.2f}  max {max(s):7.2f}")
    dpc_cols = [i for i in cols("% DPC Time") if "_Total" not in hdr[i]]
    worst = max(((max(series(i) or [0]), hdr[i]) for i in dpc_cols))
    print(f"worst single-core DPC time: {worst[0]:.1f}% on {worst[1].split('(')[1].split(')')[0]}")
    for name in ("Available MBytes", "Committed Bytes", "Pages Input/sec", "Processor Queue Length", "Context Switches/sec"):
        for i in cols(name):
            s = series(i); print(f"{name:28s} median {pct(s,50):14.1f}  p99 {pct(s,99):14.1f}  max {max(s):14.1f}")
    for i in cols("Avg. Disk sec/Transfer", "_Total"):
        s = series(i)
        if s: print(f"disk latency {hdr[i].split('(')[1].split(')')[0]:12s} p99 {1000*pct(s,99):6.1f} ms  max {1000*max(s):7.1f} ms")
    for i in cols("Bytes Total/sec"):
        s = series(i)
        if s and max(s) > 0: print(f"net {hdr[i].split('(')[1].split(')')[0][:40]:40s} median {pct(s,50)/1e3:8.1f} KB/s  max {max(s)/1e6:6.2f} MB/s")

# ---------- processes ----------
if not os.path.exists(f"{D}/processes.csv"):  # absent when that logger was skipped
    print("\n(processes.csv not logged; section skipped)")
else:
    print("\n" + "=" * 70); print("PROCESSES (in-game, avg over all in-game samples)"); print("=" * 70)
    agg = defaultdict(lambda: [0.0, 0.0]); ticks = set()
    with open(f"{D}/processes.csv", newline="") as fh:
        for row in csv.DictReader(fh):
            try: t = datetime.strptime(row["time"], "%Y-%m-%d %H:%M:%S.%f")
            except: continue
            if not in_game(t): continue
            ticks.add(t)
            agg[row["process"]][0] += f(row["cpu_pct_one_core"]) or 0
            agg[row["process"]][1] += f(row["gpu_3d_pct"]) or 0
    n = len(ticks)
    print(f"samples: {n}")
    print(f"{'process':28s} {'avg % of 1 core':>16s} {'avg GPU 3D %':>13s}")
    for p, (c, g) in sorted(agg.items(), key=lambda kv: -kv[1][0])[:22]:
        print(f"{p:28s} {c/n:16.1f} {g/n:13.1f}")

# ---------- HWiNFO ----------
if not HW: sys.exit()
print("\n" + "=" * 70); print("HWiNFO"); print("=" * 70)
with open(HW, newline="", encoding="latin-1") as fh:
    r = csv.reader(fh)
    hdr = next(r)
    hw = []
    for row in r:
        if len(row) < 3: continue
        try: t = datetime.strptime(row[0] + " " + row[1], "%d.%m.%Y %H:%M:%S.%f")
        except: continue
        if in_game(t): hw.append(row)
print(f"in-game samples: {len(hw)}")
yes = []
for i, h in enumerate(hdr):
    if "[Yes/No]" in h:
        c = sum(1 for row in hw if i < len(row) and row[i].strip().lower() == "yes")
        if c: yes.append((c, h))
print("Yes/No flags that were ever 'Yes' in game:")
for c, h in sorted(yes, reverse=True)[:40]:
    print(f"   {h:60s} {c:6d} samples ({100*c/len(hw):.1f}%)")
if not yes: print("   none")
want = ["CPU Package [", "Core Max [", "CPU Package Power", "IA Cores Power", "Core Effective Clocks (avg)", "Average Effective Clock", "P-core 0 Clock", "Ring/LLC Clock",
        "Vcore", "VR VCC", "GPU Temperature", "GPU Hot Spot", "GPU Memory Junction", "GPU Power [W]", "Total Errors", "Frame Rate", "PL1 Power Limit", "PL2 Power Limit", "Physical Memory Load", "Memory Clock"]
for w in want:
    for i, h in enumerate(hdr):
        if h.startswith(w) or (w in h and w.startswith("GPU")):
            s = [f(row[i]) for row in hw if i < len(row) and f(row[i]) is not None]
            if s: print(f"   {h[:60]:60s} median {pct(s,50):9.1f}  p99 {pct(s,99):9.1f}  max {max(s):9.1f}")
            break
