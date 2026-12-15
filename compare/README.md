# CPU and memory compared with the scripts these grew out of

Two pairs, measured the same way under real Lua:

| This repo | Compared with | Source |
|---|---|---|
| `flight.lua` | INAV LuaTelemetry 1.7.5 in **Pilot** (glass cockpit) view, plus its default view for reference | [iNavFlight/LuaTelemetry](https://github.com/iNavFlight/LuaTelemetry) v1.7.5, commit `8d06842` (2021-02-28), GPLv3 |
| `recovr.lua` | GPS QR code, release 1.0.0 `GPSqrI.lua` (OLED build), plus the latest source | [alufers/edgetx-gps-qrcode](https://github.com/alufers/edgetx-gps-qrcode) 1.0.0 (2024-05-28) and master `85260f9` (2024-06-03) |

Neither original is copied here. The harness loads them from a clone you make yourself (see *Reproduce*).

![flight vs INAV LuaTelemetry, in the T20's pixel style](img/flight_vs_inav.png)

![recovr vs GPS QR, in the T20's pixel style](img/recovr_vs_gpsqr.png)

The charts are drawn in the T20's pixel look, with EdgeTX's own fonts, by `tools/graphics.py` (any Python with Pillow). They show the means and peak heap; the worst cycles, C calls and garbage are in the tables below.

## Headline (Lua 5.2 = EdgeTX 2.9/2.10, stripped bytecode)

| | flight | INAV Pilot | | recovr | GPS QR 1.0.0 |
|---|---:|---:|---|---:|---:|
| Screen open, worst cycle (VM instructions) | **3,434** | 5,979 | | **3,572** | 826,553 |
| Screen open, mean cycle (VM instructions) | **592** | 3,818 | | **371** | 8,763 |
| Screen closed, mean cycle (VM instructions) | **18.6** | 594 | | **20.7** | 26 |
| Full GCs the script forces, per open cycle | **0** | 1 | | **0** | 0 |
| Garbage, worst open cycle | **4.1 KB** | 22.4 KB | | **4.4 KB** | 967 KB |
| Heap after load | **28.6 KB** | 51.1 KB | | **31.9 KB** | 40.8 KB |
| Peak heap over a session | **30.7 KB** | 73.5 KB | | **41.3 KB** | 447 KB |

- **flight vs INAV Pilot:** flight does a sixth of the work per cycle while its screen is shown, and a thirtieth while it is hidden. It uses less than half the memory and never forces a full garbage collection. INAV calls `collectgarbage()` on every `run()`.
- **recovr vs GPS QR:** GPS QR builds its QR code in one call of about 826,000 instructions, 230× recovr's worst cycle, and drops close to 1 MB of garbage doing it. At the 0.3–0.5 µs per instruction estimated in `recovr/README.md`, that one call takes about 250–400 ms on the radio, 5–8 of EdgeTX's 50 ms slices. GPS QR then redraws the code as some 420 rectangles in every cycle. recovr splits its encode into phases that each fit in one cycle, so its mean cycle is 24× lighter.
- **Lua 5.3 (EdgeTX 2.11+):** INAV LuaTelemetry 1.7.5 stops with an error at the first telemetry packet. `bit32.band(data.mode * 0.1 % 10, …)` in `iNav.lua:212` gets a non-integer and raises "number has no integer representation", so EdgeTX disables the script. flight, recovr and both GPS QR versions run cleanly on 5.2 and 5.3.

## How it is measured

`tools/compare.lua` runs each script inside real Lua 5.2.4 and Lua 5.3.6 (built with `LUA_32BITS`, like EdgeTX 2.11). The EdgeTX API is mocked (`getValue`, `lcd.*`, `model.*`, `loadScript`, `io`, …), and ELRS/CRSF sensors are fed through a scripted session:

1. 5 s with the radio on and no quad.
2. 20 s linked with no GPS fix, then 30 s with a fix on the bench.
3. Armed: 10 min out to 12 km and back. The screen is open on the way out and closed on the way back.
4. 10 s disarmed after the crash, then 120 s with the link lost.
5. An attitude sweep (pitch −90…90°, roll −180…180°) with the screen open.

One cycle is what EdgeTX 2.10 does every 50 ms (`radio/src/lua/interface.cpp`). `background()` runs for every telemetry script. The script whose screen is shown also gets `run()` in the same cycle, so **screen open = background() + run()** and **screen closed = background()**.

- **VM instructions:** a Lua count hook counts the script's own instructions; the harness's are excluded. EdgeTX's own hook counts the same thing, which makes this the number that carries over to the radio.
- **C calls:** calls into the Lua library and the EdgeTX API (`lcd.*`, `getValue`, …).
- **Garbage:** `collectgarbage("count")` before and after each cycle, with the GC stopped. A full GC the script forces is added back.
- **Heap:** after load, measured as the live heap after a full collect. The peak is the largest live heap plus that cycle's garbage.
- **Mac µs:** shown in the full tables, relative only. The radio is a 168 MHz Cortex-M4, so read instruction counts there.

## Full tables

### In flight: Lua 5.2 (EdgeTX 2.9/2.10), stripped bytecode

| | flight (this repo) | INAV 1.7.5, Pilot view | INAV 1.7.5, default view |
|---|---|---|---|
| Screen open: worst cycle, VM instructions | 3,434 | 5,979 | 1,873 |
| Screen open: mean cycle, VM instructions | 592 | 3,818 | 1,645 |
| Screen open: worst cycle, C calls | 186 | 581 | 163 |
| Screen open: mean cycle, C calls | 30.4 | 338 | 140 |
| Screen open: full GCs forced, per cycle | 0 | 1 | 1 |
| Screen closed: worst cycle, VM instructions | 145 | 623 | 623 |
| Screen closed: mean cycle, VM instructions | 18.6 | 594 | 594 |
| Screen open: garbage, mean per cycle (B) | 89.6 | 3,565 | 3,848 |
| Screen open: garbage, worst cycle (B) | 4,077 | 22,385 | 18,034 |
| Screen closed: garbage, mean per cycle (B) | 14 | 9.4 | 9.6 |
| Mac CPU, screen open: mean µs per cycle | 2.5 | 28.6 | 22.9 |
| Mac CPU, screen open: worst µs per cycle | 36 | 159 | 167 |
| Mac CPU, screen closed: mean µs per cycle | 0.4 | 4.4 | 4.5 |
| Heap after load (KB) | 28.6 | 51.1 | 55.1 |
| Largest live heap during the session (KB) | 25.1 | 69.5 | 65.1 |
| Peak heap incl. one cycle's garbage (KB) | 30.7 | 73.5 | 69.2 |

### QR / recovery: Lua 5.2 (EdgeTX 2.9/2.10), stripped bytecode

| | recovr (this repo) | GPS QR 1.0.0 (GPSqrI.lua) | GPS QR, master 85260f9 |
|---|---|---|---|
| Screen open: worst cycle, VM instructions | 3,572 | 826,553 | 829,391 |
| Screen open: mean cycle, VM instructions | 371 | 8,763 | 8,763 |
| Screen open: worst cycle, C calls | 658 | 23,155 | 16,270 |
| Screen open: mean cycle, C calls | 26.9 | 495 | 477 |
| Screen open: full GCs forced, per cycle | 0 | 0 | 0.0 |
| Screen closed: worst cycle, VM instructions | 242 | 26 | 26 |
| Screen closed: mean cycle, VM instructions | 20.7 | 26 | 26 |
| Screen open: garbage, mean per cycle (B) | 59.1 | 2,585 | 2,448 |
| Screen open: garbage, worst cycle (B) | 4,392 | 967,498 | 916,617 |
| Screen closed: garbage, mean per cycle (B) | 18.7 | 74.3 | 75.1 |
| Mac CPU, screen open: mean µs per cycle | 2.1 | 43.0 | 41.0 |
| Mac CPU, screen open: worst µs per cycle | 96 | 4,567 | 4,325 |
| Mac CPU, screen closed: mean µs per cycle | 0.5 | 0.9 | 0.8 |
| Heap after load (KB) | 31.9 | 40.8 | 35.6 |
| Largest live heap during the session (KB) | 37.3 | 53.9 | 48.7 |
| Peak heap incl. one cycle's garbage (KB) | 41.3 | 447 | 375 |

### Lua 5.3 (32-bit, EdgeTX 2.11+), stripped bytecode

INAV 1.7.5 stops at the first telemetry packet (see above), so it has no 5.3 column.

| | flight | recovr | GPS QR 1.0.0 | GPS QR, master |
|---|---|---|---|---|
| Screen open: worst cycle, VM instructions | 3,434 | 3,572 | 826,572 | 826,563 |
| Screen open: mean cycle, VM instructions | 592 | 371 | 8,768 | 8,768 |
| Screen open: worst cycle, C calls | 186 | 658 | 23,155 | 16,257 |
| Screen closed: mean cycle, VM instructions | 18.6 | 20.7 | 26 | 26 |
| Screen open: garbage, worst cycle (B) | 3,493 | 4,296 | 964,853 | 913,347 |
| Heap after load (KB) | 23.4 | 26.8 | 36 | 31 |
| Largest live heap during the session (KB) | 24.3 | 36.5 | 53.4 | 48.3 |
| Peak heap incl. one cycle's garbage (KB) | 29 | 40.1 | 453 | 366 |

## Reproduce

Build Lua 5.2.4 (`make macosx`) and Lua 5.3.6 (`make macosx MYCFLAGS=-DLUA_32BITS`) from lua.org. Then clone the originals into one folder:

```bash
git clone https://github.com/iNavFlight/LuaTelemetry ext/LuaTelemetry && git -C ext/LuaTelemetry checkout v1.7.5
```

```bash
git clone https://github.com/alufers/edgetx-gps-qrcode ext/edgetx-gps-qrcode
```

Put the 1.0.0 release files in `ext/gpsqr-1.0.0/`, then run:

```bash
compare/tools/run_all.sh <lua dir> <ext dir> <out dir> && python3 compare/tools/summary.py <out dir>
```
