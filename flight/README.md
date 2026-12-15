# Flight for the Jumper T20 V2: in-flight screen

A telemetry screen for EdgeTX radios with a 128x64 black-and-white screen, for the flight itself: attitude, speed, altitude, vertical speed, pack voltage, current and capacity used, the flight mode and the way home, on one screen. The third of the three screens with [preflt](../preflt/README.md) (before take-off) and [recovr](../recovr/README.md) (after a crash). The three are made to run together.

Built for **ExpressLRS** telemetry from **Betaflight** or **INAV**. Every value is the last packet received, shown raw: no averaging, no judgement.

![screens](previews/screens.png)

## Install

1. Copy `SCRIPTS/TELEMETRY/flight.lua` to the same folder on the radio's SD card.
2. In the model's **Telemetry** page, run **Discover new sensors** with the quad powered. The script reads `RQly`, `Ptch`, `Roll`, `GSpd`, `Alt` (or `GAlt`), `VSpd`, `Hdg` (or `Yaw`), `GPS`, `Sats`, `FM`, `Curr`, `RxBt` and `Capa`. Sensors discovered later are picked up within 2 s, no restart needed. A missing sensor leaves its part of the screen empty or `--`.
3. In **Model setup → Display**, set a screen to **Script → flight**.
4. On the bench, tilt the quad nose down and roll it right: the ground must rise and tilt the same way as seen from the cockpit. If not, set `PITCH_DIR` or `ROLL_DIR` to `-1` (see Settings).

## What the screen shows

**Top line**: the link flag on the left, the time (24 h) in the middle, the flight mode on the right exactly as the flight controller sends it (`AIR`; `AIR*` disarmed on Betaflight; `ANGL` on INAV; at most 9 characters; `--` if none). Same flag as preflt and recovr:

| Flag | Meaning |
|---|---|
| `LQ 96` | Telemetry is arriving, with the ELRS link quality (`RQly`, %). |
| `LOST 2m05s` (inverted) | Link lost. Everything is frozen at the last packet; the age counts up. |
| `NO DATA` (inverted) | No telemetry since the radio started. |

Inverted text always means *no telemetry is arriving*.

**Attitude** (the big window). The aircraft symbol stays in the middle. The black ground's edge is the **-30° cruise line**: flying level at a 30° nose-down cruise attitude puts the edge on the wings. The dotted line is the true horizon (0°). Ladder lines every 15°, labelled every 30°, half a pixel per degree. The window rolls with `Roll`.

**Left**: pack voltage (`V`, raw from `RxBt`) above, ground speed in km/h on a pointer at wing height, then current (`A`) and capacity used (`1.24 AH`, from `Capa` in mAh, two decimals) under it. A quad that doesn't send `Capa` shows `0.00 AH`: EdgeTX reads a discovered sensor that isn't sent as 0. Voltage, current and capacity are small: the number in the small font, the unit in the tiny font one pixel lower so their bottoms line up, a space between them, each on its own black patch (Dec 2026). The tiny font has no lowercase, hence `AH`.

**Right**: altitude (above the take-off point, `M`, then `KM` past 999 m) on a pointer. At the right edge, the **vertical speed**: chevrons from the wing line, up and solid when climbing, down and hollow when sinking. The length grows with the square root of the speed: 4 px from 0.1 m/s, 20 px at 10 m/s and above. Nothing is drawn if the quad doesn't send `VSpd`.

**Above the tape**: the way home. An arrow (16 directions) points to home relative to the nose, followed by the distance (`850 M`, `1.25 KM`, `12.6 KM`). Under 10 m there is no arrow: the direction is GPS noise there.

**Bottom**: the heading tape. Ticks every 10°, `N 3 6 E 12 …` every 30°, a lubber mark in the middle, and a house where home is. When home is off the tape, the house sits at the edge with a `<` or `>`.

**Home** is the last fix with 6+ satellites before arming (from `FM`). Without `FM`, the first 6+ satellite fix. Re-arming within 30 m of home (after a turtle, say) keeps the home. Re-arming farther away sets a new one.

When a quad links, everything from the previous link is wiped first, so another quad's values are never shown as current. A link lost while disarmed (new pack, another quad) also forgets the home. A link lost while armed keeps it: same flight.

## Settings (top of the script)

| Setting | Default | What it does |
|---|---|---|
| `SAMPLE_T` | `20` (0.2 s) | Screen shown: how often telemetry is read, in 10 ms ticks. ELRS sends a few packets per second. |
| `BG_T` | `50` (0.5 s) | Screen hidden: how often the link, GPS fix and arming are read (for home). Nothing else runs. |
| `HOME_SATS` | `6` | Satellites needed before a fix may become home. |
| `REHOME_M` | `30` | Arming within this many metres of home keeps the home; farther sets a new one. |
| `PITCH_DIR` | `1` | Right for Betaflight and INAV, which both send `Ptch` positive nose down. `-1` flips it. |
| `ROLL_DIR` | `1` | `-1` if the screen rolls the wrong way. |

## CPU and memory, with all three screens loaded

EdgeTX loads every telemetry screen's script at once. It calls `background()` on all three all the time and `run()` only on the screen shown. So the cost that matters is one `run()` plus three `background()` calls, and the heap of all three.

Lua runs in EdgeTX's low-priority menus task, apart from the mixer and RF output. The task is paused after 50 ms, and a script error disables only that script.

**flight alone** (`tools/test.lua`, real Lua 5.2.4 and Lua 5.3.6 with `LUA_32BITS` as in EdgeTX 2.11, through boot, the four design states, link loss, another quad, missing sensors, plus every pitch × roll in 5° steps with home all around):

| | Lua 5.2 | Lua 5.3, 32-bit |
|---|---|---|
| Worst `run()` (full redraw) | 3,331 instructions, 179 C calls | same |
| Mean `run()` | 562 instructions | same |
| Worst `background()` | 52 instructions, 2 C calls | same |
| Garbage, mean per call | 2 B | 2 B |
| Script heap after load (with debug info) | 41.5 KB | 40.8 KB |

**All three together** (`tools/all3.lua`): preflt, recovr and flight in one Lua state, as on the radio, through a whole session. The session runs boot, bench, arming, 10 min out to 12 km and back while switching screens, 30 s of flicking between them every 1.5 s, link loss and the full attitude sweep. EdgeTX 2.10 (`radio/src/lua/interface.cpp`) calls `background()` of every telemetry script each 50 ms cycle, the shown one included, and `run()` of the shown one. A first pass leaves out the shown screen's `background()`; the second pass, which is what the radio does, adds it for 7 more instructions and 1 more C call in the worst cycle (3,656 against 3,649 today). Same counts under Lua 5.2 and 5.3-32:

| Lua 5.2, scripts from `.lua` | Before the CPU round | After the CPU round | Now (LQ, flight mode, capacity) |
|---|---|---|---|
| Worst 50 ms cycle | 6,268 instructions, 1,311 C calls | 3,600 instructions, 676 C calls | **3,669 instructions, 676 C calls** |
| Mean cycle | 612 instructions | 616 instructions | 623 instructions |
| Worst `run()`: preflt / recovr / flight | 528/67 · 6,247/1,299 · 3,172/260 | 534/52 · 3,465/664 · 3,307/179 | 541/53 · 3,465/664 · 3,383/185 |
| Worst `background()`: preflt / recovr / flight | 130/10 · 272/28 · 196/16 | 130/10 · 268/20 · 196/16 | 154/12 · 268/20 · 208/17 |
| Garbage, mean per cycle | 23.6 B | 24.1 B | 24.8 B |
| Heap of the three, after load → after the session | 92.1 → 104.1 KB | 93.9 → 102.7 KB | 96.3 → 105.1 KB |

Lua 5.3-32 gives the same instruction and C-call counts. Stripped bytecode, which is what the radio runs, now takes 62.3 → 71.1 KB (5.2) and 60.0 → 72.3 KB (5.3-32) on the 64-bit Mac (60.8 → 69.6 and 58.5 → 70.7 before LQ, flight mode and capacity). The new values cost +69 instructions in the worst cycle and 1.5 KB of heap. Strings are made only when a value changes. The mean garbage of the stripped 5.2 run swings between about 550 and 1,550 B/s from one run to the next, before and after alike: it is Lua 5.2's string table growing and shrinking by 4 KB, and how often depends on the address-seeded string hash. Under 5.3-32 it is steady, 114 → 126 B/s. The worst cycle moved from recovr encoding a QR to flight redrawing. flight's worst `run()` rose by 135 instructions because the ground fill now does a little VM work to save 81 C calls.

**preflt's TX bar** (Dec 2026; `all3.lua` now mocks `getGeneralSettings()`): preflt's worst `run()` goes from 541 instructions and 53 C calls to 604 and 57. The worst cycle doesn't change, the mean cycle rises by 1 instruction, and the stripped heap after load rises by 1.5 KB (62.3 → 63.8 KB on 5.2, 59.9 → 61.5 KB on 5.3-32, both measured now with the harness as it is).

**First radio test** (Dec 15 2026): two fixes, no change in cost (same worst counts, same heap).
- *Pitch was inverted.* Betaflight and INAV both send `attitude.values.pitch` as `Ptch`, and their angle mode makes it positive nose down (stick forward = +). The script now negates it, so `PITCH_DIR = 1` is right for both. `test.lua` feeds the FC's sign and checks that a 20° nose-down value moves the dotted pitch lines up by more than 10 px; the old sign fails it (y 41 against 21).
- *The small units drew in the standard font.* EdgeTX exports `TINSIZE` to Lua on colour radios only (`api_general.cpp`, `#if defined(COLORLCD)`), so on the T20 it was nil and the units fell back to the 5x7 font. The scripts now use `TINSIZE or 0x100`, the 128x64 value since 2.9, which `lcd.drawText` passes straight to the firmware's 3x5 font. The mocks no longer define `TINSIZE`; the old scripts now fail every harness (`lcd argument 3 not an integer: nil`) and `lualint.py`.

**Second radio test** (Dec 15 2026):
- *1 px gap between V and the speed.* The pack voltage's patch ended at y 24 and the speed pointer starts at y 26; the V row moved down 1 px, so the V, speed, A and AH patches all touch. No change in cost.
- *The ladder stays as it is.* Below the nose, lines show down to y 38 (14°, clear of the home box), so -90 appears beside the wing from about -76°. The label of the line exactly at the nose sits partly under the right wing. A version that moved it past the wing tip and drew lines down to y 40 was tried and dropped: the radio already shows -90, and the gain was only at exact ±60/±90. `previews/ladder_before_after.gif` compares the two from 0 to -90°.
- On the radio (Debug page, all three loaded, no GPS fix yet): 49,820 bytes free, Lua [D] 10 ms, mixer 0.20 ms.

**Small units and recovr's LQ flag** (Dec 2026): the worst cycle and the counts per call don't change beyond recovr's few instructions (see its README). Stripped heap after load: 64.2 KB (5.2) and 61.7 KB (5.3-32), +0.4 and +0.2 KB. The 5.3-32 heap *after the session* depends on the folder the harness runs from: the same scripts give 73.7 KB from a scratch copy and 81.8 KB from this one, today's changes adding 0.2–0.3 KB in both. That 8 KB step is a harness artefact, not the scripts; its exact cause is not pinned down.

On the radio, with 32-bit pointers and the stripped `.luac` that EdgeTX writes after the first load, the three should take roughly 35–45 KB. That is an estimate: pointers and 5.3-32 values are half the size of the Mac's. The radio's statistics/debug screen shows the real figure. EdgeTX strips debug info when it compiles unless the load mode has `d`, so stripped is what runs. The main chunk of each script is freed after load; only its functions and tables stay.

Assuming about 0.3–0.5 µs per VM instruction and 1–2 µs per C call on the 168 MHz STM32F407 (an estimate, not measured on the radio), the worst cycle is about 2–3 ms, about 5 % of the 50 ms slice. A mean cycle is about 0.3 ms. With all screens closed, the three `background()` calls together are under 0.1 ms per cycle.

**What changed this round:**
- **No `math.floor` or `math.ceil` in any of the three.** `x - x % 1` rounds down and `x + (-x) % 1` rounds up, exactly for every float on both number models. That was checked over 28 million values, near-integers included, and every frame drawn is byte for byte the same. It costs two VM instructions instead of a C call: 15 fewer C calls per preflt redraw, about a dozen per recovr redraw, and several per flight redraw and sample. `save()` keeps one `floor`: it concatenates the value into the file, and a float would print as `12.0` on 5.3.
- **flight's ground fill** takes one rectangle per step of the edge instead of one per row. With the rounding change, flight's worst `run()` went from 260 C calls to 179.
- **recovr's QR work** is spread over 5 calls instead of 3. Reed–Solomon runs in two halves, and the rectangle building in two halves by rows. A QR phase never shares a call with a redraw: a due redraw goes first and the phase waits a call. The exception is the second rectangle half, which must finish (the rectangle list is half rebuilt until then) and moves the redraw to the next call. The QR appears one or two calls later than before, a few tens of ms.

**Why it can't go much further:**
- **The worst cycle is now a redraw, not the encoder.** recovr's heaviest QR call (3,240 simulator ops) is about the same as a plain recovr redraw (2,734), and flight's worst redraw is 3,307 instructions. A frame has to be drawn in one call: EdgeTX shows the screen buffer after each `run()`.
- **Redraw C calls are the shapes on screen.** flight's ground is one rectangle per edge step, the fewest axis-aligned rectangles that cover a staircase. The rest is one call per line, text or patch. Pixel-exact output rules out drawing the ground with fewer lines.
- **Reed–Solomon needs `bit32.bxor`**: 622 C calls per QR. Lua 5.2 has no XOR operator. A table-based XOR (split into nibbles, look up, recombine) takes more VM instructions than the C call costs. The two halves already share these calls out, 658 and 636.
- **Splitting more only moves work around.** Total work per QR stays the same; it would only lower the peak further toward the redraw cost, which is already the floor.
- **Heap** is mostly the code itself, its bytecode and constants. No script keeps buffers it doesn't need: recovr drops its QR work table as soon as the rectangles are built. Over the whole session the three grow by 8.8 KB (5.2) and 12.3 KB (5.3-32), stripped. That growth is interned strings, sensor tables and recovr's QR rectangles. It stops once those reach their size: sessions 2 to 4 in the same Lua state add 0.1 KB in all.
- **Sampling** is already slow. flight reads telemetry every 0.2 s while shown (the attitude has to look live) and every 0.5 s while hidden, with only link, GPS and arming. preflt and recovr read every 0.4 s. Redraws happen only on a change, a key, a reopen, or once a second.

## Testing

From `tools/` (Lua binaries built from lua.org sources, see the top-level notes):

```
lua5.2    test.lua ../SCRIPTS/TELEMETRY/flight.lua f52.txt
lua5.3-32 test.lua ../SCRIPTS/TELEMETRY/flight.lua f53.txt
python check.py f52.txt f53.txt
lua5.2    all3.lua strip luac5.2
lua5.3-32 all3.lua strip luac5.3-32
```

- `test.lua` runs the **real** script under real Lua with EdgeTX mocks.
  - The `lcd` mocks reject any non-integer or out-of-range argument (as EdgeTX 2.11 does) and any non-printable text.
  - It runs the scenario, the full pitch × roll sweep and a fuzz of random values, missing sensors and time jumps: 40,000 calls per seed, **0 errors**.
  - It counts VM instructions, C calls and garbage per call.
- `check.py` replays every frame through the pixel-exact EdgeTX screen emulator (`recovr/tools/edgetx_lcd.py`). It checks the design states against the approved mockup (`tools/mockups_r11.py`). Hover matches pixel for pixel. The other states differ only by the dots of the clipped dotted horizon: 11 to 33 px. It also checks that Lua 5.3-32 draws the same frames as Lua 5.2. There is one known exception. At a roll of exactly 180°, two pitch-ladder ends land 1 px apart, because float32 rounds sin/cos to the other side of a half pixel. It writes `previews/screens.png`.
- `all3.lua` loads preflt, recovr and flight together, flies them through a whole session and shows each screen in turn. It measures every call and the heap of the three, as source or as stripped bytecode (what the radio compiles).
- `lualint.py` (from `recovr/tools`): no 5.3-only syntax, no unknown globals.

`previews/screens.png` is drawn from the real script's frames. `previews/layouts*.png`, `pitch_*`, `vsi_*` and `arrows_*` are the design rounds.
