# Recovr for the Jumper T20 V2: crash-recovery QR code

A telemetry screen for EdgeTX radios with a 128x64 black-and-white screen. It shows a QR code of the drone's last GPS position. Scan it with your phone camera and Google Maps opens with a pin on the drone. Next to the QR it shows the raw coordinates, distance and direction from take-off, altitude relative to take-off, how old the fix is, and the satellite count.

The script is built for **ExpressLRS** telemetry from **Betaflight** or **INAV**. It shows what it receives while the link is up, and freezes the last packet when the link is lost. The last fix is also kept on the SD card, so it survives the radio being switched off (`SAVED`). As soon as any quad links, the screen shows only that quad (`LQ <n>` at the top left), even before it has a GPS fix, so an old position is never mistaken for the one in your hands.

![screens](previews/screens.png)

The QR sits on the right, so the `LQ` / `LOST` / `NO DATA` flag is at the same spot as on [preflt](../preflt/README.md) and [flight](../flight/README.md). Inverted text always means no telemetry is arriving.

## Install

1. Copy `SCRIPTS/TELEMETRY/recovr.lua` to the same folder on the radio's SD card.
2. In the model's **Telemetry** page, run **Discover new sensors** with the drone powered and GPS locked. You should see `GPS`, `GAlt`, `Sats` and `FM`.
3. In **Model setup → Display**, set a screen to **Script → recovr**.
4. Open it from the main screen with the telemetry key (**TELE**, or a long press of **PAGE** on some radios).

The script records in the background even while the screen is closed. You only need to open it after a crash.

## What the screen shows

| Field | Meaning |
|---|---|
| `LQ 100` (top left, plain) | A quad is linked; the number is its ExpressLRS link quality (`RQly`, %), as on preflt and flight. Everything on screen comes from it. With no GPS fix yet, the QR area says `NO FIX`, the fields show `--` and `SATS` counts up as satellites come in. |
| `LOST 2m05s` (inverted) | Link lost, last packet frozen. The age of the last fix is inside the flag. |
| `SAVED 14:32` (inverted) | Radio was switched off and on: the last fix read from the SD card, with the time it was saved instead of an age. Gone as soon as any quad links. |
| `NO DATA` (inverted) | No quad and nothing saved (`NO GPS` in the QR area) |
| `2m05s` | Time since the last GPS packet: `12s`, `2m05s`, `12m` past 10 min, `1h05m`, `12h` past 10 h (at most 5 characters, same as preflt). Inside the flag when `LOST`. Hidden while linked, where it would always read `0s`; it only appears there if the flight controller stops sending a valid position while the link is up. |
| `45.50731` `-73.55912` | Last position, 5 decimals (about 1 m) |
| `892m NE` | Distance and 8-point direction from the take-off point (`1.23km`, `12.3km`, `123km` further out). The direction is hidden under 10 m and past 1000 km (no room, and meaningless that far). |
| `ALT -24m` | Altitude relative to take-off (`+1.2k` past 999 m) |
| `SATS 12` | Satellites in the last packet (`--` when `SAVED`) |

### Radio kept on vs switched off between flights

| What happened | Screen |
|---|---|
| Crash or landing, battery out, radio still on | `LOST`: last position, distance and altitude from take-off, age counting up |
| Same, then radio switched off and on | `SAVED`: same position, distance and altitude, time of the save |
| Any quad linked after either (another quad, a fresh pack, the crashed one found) | `LQ` at once: old position, home and altitude wiped. `NO FIX` until its GPS has a position. Home is taken when it arms. |
| Link lost in the air (out of range), then back | `LQ` again; home and altitude kept, it is the same flight |
| Radio switched off and on with the quad in the air | `SAVED` until the link is back, then `LQ` with distance and altitude `--`: the script never saw it arm, so it doesn't know home. They come back at the next arm. |

When a crashed quad that still has power links again on your recovery hike, it is shown live (`LQ`) with its current position. Betaflight keeps the last coordinates if its GPS loses the fix (the CRSF GPS frame is sent either way), so it doesn't fall back to an empty screen. Only distance and altitude are lost if the radio was rebooted in between.

**The save file** (`/SCRIPTS/TELEMETRY/recovr.dat`, one line of text) holds position, home, altitude and the time. It is rewritten when the link is lost, at disarm, and every 5 s while live if the position changed. It is replaced only when a new quad sends a real fix, so plugging a quad whose GPS is still cold doesn't erase it. A broken or edited file is checked value by value and ignored if anything is out of range.

### Home and altitude logic

There is no "armed" flag in CRSF telemetry. The flight controller does send its flight mode as text (the `FM` sensor), and both firmwares make it show arming:

- **Betaflight** appends a character when disarmed: `*` (4.4: always; 4.5+: ready to arm), `!` (arming disabled) or `?` (GPS rescue not ready). `ACRO*` is disarmed, `ACRO` is armed.
- **INAV** sends `OK`, `WAIT` (waiting for GPS) or `!ERR` when disarmed, and the mode name (`ACRO`, `ANGL`, `HOLD`, `RTH`, ...) when armed.
- `!FS!` (failsafe) is sent armed or not by Betaflight 4.5+, so it leaves the arming state as it was.

From that:
- **Home** is set at arming, to the last disarmed position with at least 6 satellites.
- After a turtle-mode re-arm (same battery, link never dropped), home is kept. Betaflight re-zeroes its altitude at every arm, so the script re-bases the altitude to keep the reading continuous.
- Home and altitude are wiped when a quad links after the link was lost **while disarmed** (a battery swap, another quad) or after a radio reboot. A new home is taken at the next arm. A link lost while armed is the same flight: if it comes back, home is kept, even through a crash and a turtle re-arm.
- Home is only taken when the script sees the quad go from disarmed to armed. A quad already armed when the script first hears it (radio rebooted in flight) gets no home until it disarms and arms again.
- Exception: if the quad was lost in the air and you arm it again within 30 m of home (fresh pack back at the field), that is a new flight too, and home is re-taken (`REHOME_M`).
- **Altitude** is computed by the script as `altitude − altitude at home`, from `GAlt` (or `Alt` if there is no `GAlt`). This works whether the flight controller sends altitude relative to arming (Betaflight 4.4, INAV's estimate) or MSL (Betaflight 4.5+ GPS altitude). The value freezes at disarm.
- Without an `FM` sensor (other firmware, or the sensor not discovered), home is the first fix of the session with at least 6 satellites.

Known limitation: a quad lost in the air, recovered, then plugged in with a fresh pack *more than 30 m from home* without the radio being rebooted keeps the old home for that next flight, so DIST/ALT read relative to the old take-off point. Rebooting the radio clears it.

**The screen doesn't need to be open.** EdgeTX calls the script's `background()` all the time once it is assigned to a telemetry screen, and that is where all the tracking (home, arming, altitude, saving) happens. Fly from the main screen, open the page after a crash, and it is all there.

## Settings (top of the script)

| Setting | Default | |
|---|---|---|
| `OLED` | `true` | The T20 V2 has an OLED. Set to `false` on LCD radios so the QR polarity stays dark-on-light. |
| `SAVE_FILE` | `/SCRIPTS/TELEMETRY/recovr.dat` | Where the last fix is kept. `nil` turns saving off (and `SAVED` with it). |
| `SAVE_T` | `500` (5 s) | While live, the file is rewritten at most this often, and only if the position changed |
| `HOME_SATS` | `6` | Minimum satellites for a valid home |
| `REENC_M`, `REENC_T` | `3` m, `500` (5 s) | While live, the QR is rebuilt at most every 5 s, and only if the drone moved more than 3 m |
| `REHOME_M` | `30` m | Arming this close to home after a link loss starts a new flight |
| `SAMPLE_T` | `40` (0.4 s) | Telemetry sampling. Must stay under 1 s, because EdgeTX drops a sensor value 1 s after the last frame. |

## CPU: why it can't hurt the flight, and why it's near the floor

**Safety, from the EdgeTX source** (checked in v2.9.4, v2.10.6 and v2.11.0):
- Lua runs in the *menus* task. The mixer and RF output run in a separate, higher-priority task, so a slow script can lag the screen but cannot delay channel outputs.
- A debug hook checks the clock every 100 Lua instructions and makes the script yield once it has run for 50 ms. A runaway script is paused, not left spinning.
- A Lua error or out-of-memory disables the script ("Script error"), not the radio.

**Work done.** All counts are exact, from `tools/test_encoder.py` over 3,012 positions:

An encode is split over 5 `run()` calls, at most once per 5 s. A phase never shares its call with a redraw. When a redraw is due, it goes first and the phase waits one call. The exception is C2: the rectangle list is half rebuilt until C2 ends, so C2 runs and the redraw moves to the next call.

| Phase (one `run()` call each) | Main work | C calls |
|---|---|---|
| A + R1: codewords, first half of Reed-Solomon | 12 RS steps × 26 registers (the 19 URL codewords are precomputed) | ~658 |
| R2: second half of Reed-Solomon | 12 RS steps × 26 registers | ~636 |
| B: place the bits | 51 codewords, 1 table read each, 8 unrolled tests | 80 |
| C1 / C2: build rectangles | 15 / 14 rows each, `string.find` per dark run, vertical merging | ~137 each |
| Draw (≤ 2/s while live, 1/s when lost) | 1 background + 147–183 rectangles + 8–12 texts | ~180 |

**Estimates** (on the F407 at 168 MHz, about 0.3 µs per Lua VM instruction and 1–2 µs per C call):
- Each encode phase: about 1–2 ms.
- A draw: about 2 ms.
- Worst single `run()` call: about 2–3 ms, a redraw or an encode phase, never both. That is about 5 % of EdgeTX's 50 ms slice.
- Screen open while flying: about 0.5 % CPU.
- Screen closed: about 25 µs every 0.4 s (<0.01 %).
- Lua heap: measured at 45 KB under 64-bit desktop Lua, 27 KB without debug info. EdgeTX compiles the `.luac` without debug info, so 27 KB is the figure that applies. The radio's 32-bit pointers and numbers make it smaller still, roughly 15–20 KB. EdgeTX's statistics/debug screen shows the real figure. If memory ever ran out, EdgeTX reports "not enough memory" and stops this script only.
- Garbage: about 3 KB per encode and a few hundred bytes per draw.

The real script, run through 19 simulated scenarios in `tools/test_scenarios.py` (about 178,000 `run()` calls over both number models), confirms the per-call work:

| Call | Worst case, Lua operations | C calls |
|---|---|---|
| `run()`, no redraw (includes a sample and a save) | 247 | 24 |
| `run()` with a redraw | 2,743 | 216 |
| `run()` QR phase A+R1 / R2 / B | 1,391 / 1,167 / 2,808 | 665 / 644 / 97 |
| `run()` QR phase C1 / C2 | 3,240 / 2,956 | 146 / 125 |
| `run()` where a phase waited and only the redraw ran | 2,595 | 198 |
| `background()` (includes a sample and a save) | 188 | 23 |
| `init()` (reads the save file) | 77 | 11 |

Before the split, phase C and a redraw shared one call: 8,334 operations and 447 C calls. Phase A alone made 1,300 C calls. At an assumed 0.5 µs per Lua operation and 5 µs per C call on the 168 MHz STM32F407, the worst call is now about 2–3 ms.

**SD card.** The save is one file of about 50 bytes, opened, written and closed in a single call, at most once every 5 s. That takes a few ms (more on a slow card) in the same low-priority task as the screen, never the mixer. At the slowest it delays one screen refresh. At 12 writes a minute, a day of flying is a few thousand small writes, which SD cards spread over their flash.

**Measured under real Lua** (`tools/bench.lua`, official Lua 5.2.4, and Lua 5.3.6 built with `LUA_32BITS` like EdgeTX 2.11). Counts are real VM bytecode instructions, executed by the script itself:

| Call | Lua 5.2 | Lua 5.3, 32-bit |
|---|---|---|
| QR phase A+R1 / R2 / B / C (each half), instructions | 3,004 / 2,675 / 2,509 / 3,426 | same |
| Same phases, C calls | 658 / 636 / 80 / 137 | same |
| Worst `run()` over a whole flight | 3,347 instr., 204 C calls | 3,431 instr., 140 C calls |
| Worst `background()` | 270 instr., 18 C calls | 242 instr., 17 C calls |
| Worst garbage per call (`run()` / `background()` with a save) | 6.0 KB / 2.8 KB | 5.9 KB / 2.5 KB |

**Tiny labels on the radio** (Dec 15 2026): on the T20 the labels (LAT, LON, DIST, ALT, SATS) drew in the standard font, because EdgeTX exports `TINSIZE` to Lua on colour radios only. The script now uses `TINSIZE or 0x100` (the 128x64 value), resolved once at load: no cost per call. The mocks of every harness leave `TINSIZE` undefined as on the radio, and `lualint.py` flags a bare one.

**LQ flag** (Dec 2026): while linked, the flag shows `LQ <n>` instead of `LIVE`. The draw reads `RQly` once (1 C call) and formats a new string only when the value changes. Cost: +14 instructions and +1 C call on the worst `run()` (5.2), +2 on 5.3-32, +2 instructions on `background()` (one more sensor in the id check), garbage unchanged, +0.2 KB heap. The scenarios feed a wobbling LQ (100, 99, 87, 64, 31, 0) and check that each frame shows the value it read; a script that prints a fixed LQ fails them.

Before the split and the rounding change, the worst `run()` was 6,180 instructions / 244 C calls (5.2) and 6,281 / 249 (5.3). Phase A alone made 1,293 C calls.

One bytecode instruction does a bit less than one of the simulator's "operations" above, hence the higher counts; the C calls match the simulator's within 1 %. At 0.3–0.5 µs per instruction and 1–5 µs per C call, the worst call is 1–3 ms, about 5 % of EdgeTX's 50 ms slice. The µs per instruction is still an estimate: only the radio gives the true time.

**What was removed compared with the existing scripts:**
- The [alufers](https://github.com/alufers/edgetx-gps-qrcode) script builds all 8 mask variants and scores them on every refresh. It does bit-level work with strings of `0`/`1` and warns not to open it in flight.
- Here the mask is fixed offline (mask 2, lowest penalty over 600 random positions).
- Version, error-correction level, format bits, function patterns and the whole URL prefix are baked into a 232-byte template, with the mask XOR folded in.
- Bit placement is one pre-sorted table read per codeword. RS uses log/antilog strings and is unrolled.
- Nothing runs while the screen is closed except sampling.
- The QR is drawn as merged rectangles, not 841 pixels.

**What's left is fixed by the QR standard, the URL and the error-correction level.** The 34–39 byte Google Maps link needs version 3 (V2 holds 26 bytes at ECC M). V3-M then has these costs:
- Reed-Solomon over the 25 data codewords that change (24 steps × 26 table multiplies).
- 408 data and ECC bits to place.
- About 210 dark runs to turn into rectangles.

Each now costs one C call or a few VM instructions. ECC M costs about 1 ms more per encode than ECC L did (26 ECC codewords instead of 15). That buys much better resistance to OLED banding (next section), a good trade for a phase that runs once every 5 s. Every other cost would have to come from a shorter payload, such as `geo:` URIs, which iPhone cameras don't open in Google Maps.

## Scanning an OLED in sunlight

The T20's OLED lights one pixel row at a time, many times a second. A phone with a fast shutter, which is what it uses outdoors, catches only part of that scan, so the screen shows dark rolling bands. The script can't change the scan: EdgeTX gives Lua no access to the display controller. What helps:

- **Shade the screen and the phone** with your body or hand. A darker scene makes the camera use a longer shutter, and the bands shrink or disappear.
- **Hold still for a second or two.** The bands roll, and the phone tries every frame, so one clean enough frame is all it needs.
- If your radio's settings have a screen contrast or brightness option, lowering it can lengthen the shutter too.
- The raw coordinates are on screen if all else fails.

A horizontal band hurts QR codes more than it looks, because codewords are stacked in 2-module-wide columns. One dark module row crosses about 14 codewords, and ECC level L repairs only 7. `tools/banding.py` counts the damaged codewords for every band position:

| Dark band (pixel rows of 64) | 2 | 4 | 6 | 8 | 12 |
|---|---|---|---|---|---|
| Before: `https://maps.google.com/?q=…`, ECC L | 43 % | 25 % | 14 % | 5 % | 0 % |
| **Now:** `maps.google.com/?q=…`, ECC M | 86 % | 62 % | 47 % | 35 % | 19 % |

The script encodes `maps.google.com/?q=lat,lon` without `https://`. That makes the payload short enough for ECC level M, which repairs 13 codewords instead of 7, at the same QR size (29×29). The phone this was scanned with opened it in Google Maps, while a `google.com/maps?q=` variant did not. Other phones or camera apps may treat a link without a scheme differently, so scan the code once at home before relying on it in the field: `previews/scan_test.png` shows the old and the new code side by side.

## Testing

`tools/` holds the generator and the proofs:

- `qrv3.py`: reference QR V3-M encoder, checked against `segno` (data, Reed-Solomon, format) and OpenCV for all 8 masks.
- `mirror.py`: line-by-line Python port of the Lua runtime, the same algorithm and tables.
- `test_encoder.py`: checks the radio algorithm's QR against the reference for 3,012 positions (all hemispheres, ±90/±180, rounding carries): **3012/3012 identical**. Also renders 240 screens (live and lost) through the pixel-exact LCD emulator and decodes them with OpenCV. About 1 % of positions are not found by OpenCV on a perfectly sharp image, even though the same codes decode with a normal margin. The 64-pixel screen only leaves a 1.5-module margin around the code (the standard asks for 4), and OpenCV's finder is pickier about that than phone scanners. The test retries with a slight blur, as a real camera image would have, and expects at least 98 %.
- `lualint.py`: interpreter-free check of the generated Lua. Checks block and bracket balance, unknown globals, Lua 5.3-only operators (which would break EdgeTX 2.9/2.10) and string escapes.
- `bench.lua`: runs the **real** script under real Lua with EdgeTX mocks. It checks the encoder against `golden.txt` (312/312 identical under both versions) and counts the script's VM instructions and C calls for every call through a scripted flight (boot, no fix, home, flight, crash, link loss, new quad). A second argument `alloc` measures garbage instead (the counting hook allocates).

  ```
  lua5.2 bench.lua ../SCRIPTS/TELEMETRY/recovr.lua
  lua5.3 bench.lua ../SCRIPTS/TELEMETRY/recovr.lua alloc
  ```
- `fuzz.lua`: random telemetry (fixes, no fix, `0,0`, out-of-range and empty GPS tables, float sats, huge altitudes, every `FM` string), sensors appearing and vanishing, time jumps up to over an hour, key events, radio reboots and broken SD files, through the real script. Under Lua 5.3 the `lcd` mocks reject non-integral numbers as EdgeTX's do. 20 seeds × 20,000 steps: **0 errors under 5.2 and 5.3-32**. Checked by breaking the script on purpose: a `%d` given a float is caught under 5.3-32 only, a bad GPS guard under both.
- `crosscheck.py`: replays a `fuzz.lua` trace (its inputs and every `lcd`/`io` call real Lua made) through `luasim.py`. 160,000 steps per version: **0 differences**. So the scenario results below, run on `luasim`, hold for real Lua too.

  ```
  lua5.3 fuzz.lua ../SCRIPTS/TELEMETRY/recovr.lua 8 20000 trace.txt
  python crosscheck.py 5.3-32 trace.txt
  ```

  The Lua binaries were built from the official lua.org sources (checksums verified); for EdgeTX 2.11's number model, build 5.3 with `make macosx MYCFLAGS=-DLUA_32BITS`.
- `luasim.py`: a Lua interpreter written in Python, with the instrumented mocks the scenarios need (pixel-exact screen, telemetry timeout). It runs the **real generated script** and has two number modes:
  - `5.2`: doubles, as in EdgeTX 2.9/2.10.
  - `5.3-32`: 32-bit integers and floats, as in EdgeTX 2.11+. This includes float32 rounding of GPS coordinates, int32 wrap, the "number has no integer representation" errors of `%d`, `bit32` and the `lcd` functions, and real Lua error messages.
- `test_luasim.py`: 35 cases × 2 modes checking the interpreter against known Lua 5.2 / 5.3 behaviour.
- `test_scenarios.py`: the real script against a mocked EdgeTX. The mock covers sensors, the 1 s telemetry timeout, the GPS table, `FM` strings from Betaflight and INAV, and the pixel-exact LCD with integer-only arguments. It runs 19 scenarios, each in both number modes and both call patterns:
  - A full flight: bench, no fix, home, flight (one save per 5 s), crash, save at disarm, battery out, a new quad linked cold (wiped at once, file kept until its first fix).
  - Radio kept on between flights, and switched off between flights (`SAVED` across two reboots, then a cold quad).
  - Radio rebooted during the recovery hike, then the crashed quad links again.
  - Radio rebooted with the quad in the air: the file is at most 5 s old, and there is no home until the next arm.
  - Radio rebooted while the quad is lost: the file holds the very last packet.
  - 16 broken save files (empty, truncated, `nan`, `inf`, out of range, `0 0`, hex, 400 bytes long).
  - Betaflight 4.5+ (`!`, `?`, `*`, `!FS!`) and INAV (`WAIT`, `!ERR`, `OK`, `TURT`) flight-mode strings: home only at arm, failsafe keeps armed, altitude frozen while disarmed, turtle.
  - Turtle after a crash, and a link flap then crash and turtle.
  - Disarm during an outage, and lost in the air then a fresh pack at the field.
  - No `FM` sensor, baro-only altitude, and a GPS glitch to 0,0.
  - All hemispheres, the 0° and 180° meridians, and near the pole.
  - Multi-day ages.
  - A random fuzz.

  Every frame must keep all text on screen and clear of the QR and of other text. At check points:
  - each shown value must match the simulated truth;
  - the QR on the emulated screen is decoded and must match the shown position: exactly when LOST or SAVED, within the 3 m re-encode threshold while linked.
  - the save file must hold the expected position, home and altitude.

  Each rule was checked by breaking it on purpose (17 variants: no wipe on link up, home kept after a reboot or a disarmed loss, home guessed for a quad first seen armed, each of the three saves removed, saving every sample, no range check on the file, the old `*`-only arming rule, ...): at least one scenario fails each time.

  ```
  python test_scenarios.py
  ```
- `banding.py`: rolling-band damage, old vs current QR (table above), and `previews/scan_test.png`.
- `edgetx_lcd.py` + `previews.py`: pixel-exact 128x64 renderer using EdgeTX's own font bitmaps. It produced the PNGs in `previews/`.

Rebuild after editing the template or the layout (`LAYOUT` in `build.py`):

```
cd tools && python build.py
```

## Ideas worth adding

1. **Speed and heading at the moment of loss** (`GSpd`, `Hdg`). A fast drone keeps going after the last packet, so it tells you which side of the pin to search.
2. **Link quality and drone battery at loss** (`RQly`, `RxBt`). This tells a range failsafe apart from a crash, and whether the buzzer may still be beeping.
3. **A loss beep**: one `playTone` when the link drops while the drone was armed. It costs nothing until it fires.
4. **Max distance and max altitude** of the flight, for the end-of-flight glance.

Each is a few getValue calls at 0.4 s and one text line. 1, 2 and 3 fit on the screen.
