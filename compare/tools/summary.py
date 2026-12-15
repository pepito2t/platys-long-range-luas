"""summary.py <results dir>: Markdown tables from run_all.sh's output files."""
import glob
import os
import sys

D = sys.argv[1]
R = {}
for p in glob.glob(os.path.join(D, "*.txt")):
    name, ver, mode = os.path.basename(p)[:-4].rsplit("-", 2)
    kv = {}
    for ln in open(p):
        k, _, v = ln.strip().partition(" ")
        kv[k] = v
    R[(name, ver, mode)] = kv

LABEL = {"flight": "flight (this repo)", "inav_pilot": "INAV LuaTelemetry 1.7.5, Pilot view",
         "inav_default": "INAV LuaTelemetry 1.7.5, default view",
         "recovr": "recovr (this repo)", "gpsqr": "alufers GPS QR 1.0.0 (GPSqrI.lua)",
         "gpsqr_master": "alufers GPS QR, latest source"}
PAIRS = [("In flight", ["flight", "inav_pilot", "inav_default"]),
         ("QR / recovery", ["recovr", "gpsqr", "gpsqr_master"])]


def n(v):
    f = float(v)
    return f"{f:,.0f}" if abs(f) >= 100 or f == int(f) else f"{f:,.1f}"


for ver in ("5.2", "5.3"):
    for title, names in PAIRS:
        print(f"\n### {title}: Lua {ver}{' (32-bit, EdgeTX 2.11+)' if ver == '5.3' else ' (EdgeTX 2.9/2.10)'}, stripped bytecode\n")
        print("| | " + " | ".join(LABEL[x] for x in names) + " |")
        print("|---|" + "---|" * len(names))
        rows = [
            ("Screen open: worst 50 ms cycle, VM instructions", "open_worst_instr"),
            ("Screen open: mean cycle, VM instructions", "open_mean_instr"),
            ("Screen open: worst cycle, C calls", "open_worst_ccalls"),
            ("Screen open: mean cycle, C calls", "open_mean_ccalls"),
            ("Screen open: full GCs the script asks for, per cycle", "open_fullgc_per_call"),
            ("Screen closed: worst cycle, VM instructions", "closed_worst_instr"),
            ("Screen closed: mean cycle, VM instructions", "closed_mean_instr"),
            ("Screen open: garbage, mean per cycle (B)", "open_mean_alloc_b"),
            ("Screen open: garbage, worst cycle (B)", "open_worst_alloc_b"),
            ("Screen closed: garbage, mean per cycle (B)", "closed_mean_alloc_b"),
            ("Mac CPU, screen open: mean µs per cycle", "open_mean_us"),
            ("Mac CPU, screen open: worst µs per cycle", "open_worst_us"),
            ("Mac CPU, screen closed: mean µs per cycle", "closed_mean_us"),
            ("Heap after load (KB)", "heap_load_kb"),
            ("Largest live heap during the session (KB)", "heap_live_max_kb"),
            ("Peak heap incl. one cycle's garbage (KB)", "heap_peak_kb"),
        ]
        for lab, k in rows:
            cells = []
            for x in names:
                kv = R.get((x, ver, "strip"), {})
                cells.append(n(kv[k]) if k in kv else "?")
            print(f"| {lab} | " + " | ".join(cells) + " |")
        errs = [(x, R.get((x, ver, "strip"), {}).get("error", "?")) for x in names]
        for x, e in errs:
            if e != "none":
                print(f"\n**{LABEL[x]}, Lua {ver}: script error:** {e}")
