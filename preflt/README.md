# Preflt for the Jumper T20 V2: pre-flight check screen

A telemetry screen for EdgeTX radios with a 128x64 black-and-white screen, for the minute before take-off. Three columns, LINK / BAT / GPS, show everything to check before a long-range flight: the ELRS TX power and the RSSI of both receiver antennas, the quad's pack voltage and the radio's battery (with a bar on the range set in the radio), satellites and position. The top line gives the link quality and the flight mode.

Built for **ExpressLRS** telemetry from **Betaflight** or **INAV**. It shows raw values and doesn't judge them: no cell count guessing, no "ready" verdict. The pilot decides.

![screens](previews/screens.png)

## Install

1. Copy `SCRIPTS/TELEMETRY/preflt.lua` to the same folder on the radio's SD card.
2. In the model's **Telemetry** page, run **Discover new sensors** with the quad powered. You should see `RQly`, `FM`, `Sats`, `GPS`, `RxBt`, `TPWR`, `1RSS` and `2RSS`. Sensors discovered later are picked up within 2 s, no restart needed.
3. In **Model setup → Display**, set a screen to **Script → preflt**.

## What the screen shows

**Top line**: the link flag on the left (right above LINK), the time (24 h) in the middle, the flight mode on the right exactly as the flight controller sends it (`AIR*`: Betaflight, airmode, disarmed; `ANGL` on INAV; at most 9 characters; `--` if the quad sends none). It holds the last packet when the link is lost.

| Flag | Meaning |
|---|---|
| `LQ 96` | Telemetry is arriving, with the ELRS link quality (`RQly`, %). Every value on screen comes from the quad linked now. |
| `LOST 2m05s` (inverted) | Link lost. Every value is frozen at the last packet. The age counts up: `12s`, `2m05s`, `12m` past 10 min, `1h05m`, `12h` past 10 h. |
| `NO DATA` (inverted) | No telemetry since the radio started. |

Inverted text always means *no telemetry is arriving*. The `LINK` `BAT` `GPS` title bars are the only other inverted elements and never change. The flag sits at the same spot as on [recovr](../recovr/README.md).

| Column | Values |
|---|---|
| LINK | ELRS TX power in mW (big), then RSSI of antenna 1 and 2 in dBm, each with a bar (empty at -110 dBm, full at -30 dBm). `--` for an antenna the receiver doesn't report (no diversity). |
| BAT | Pack voltage from `RxBt` (big, raw full-pack voltage). At the bottom, the radio battery (`TX 7.9 V`, always live, read from the radio itself) with a bar under it, drawn like the RSSI bars and on the same rows as the second one. |
| GPS | Satellite count (big), latitude and longitude (5 decimals, about 1 m). `--` until the quad sends a valid fix. |

**The TX bar** uses the battery range you set in the radio, **Radio Setup → Battery range** (min and max) and **Battery warning**, read with `getGeneralSettings()`. It is empty at the min and full at the max, and split into two boxes, 1 px apart, at the warning voltage, so you can see on which side of the warning you are, wherever the level is. With a warning outside the range there is one box. Without a usable range (an EdgeTX without `getGeneralSettings()`, max not above min) only the text shows. The settings are read each time the screen opens, so a change in Radio Setup shows the next time you open it.

When a quad links, everything from the previous link is wiped first, so the values of another quad (or of an earlier pack) are never shown as current. A quad without GPS shows `--` in the GPS column, not the last quad's position.

## Settings (top of the script)

| Setting | Default | What it does |
|---|---|---|
| `SAMPLE_T` | `40` (0.4 s) | How often telemetry is read, in 10 ms ticks. Keep it under 100. |

## CPU and memory

Same design rules as recovr: nothing heavy, nothing that can disturb the flight. Lua runs in EdgeTX's low-priority menus task, separate from the mixer and RF output, is paused after 50 ms, and a script error disables only this script.

- `background()` samples telemetry every 0.4 s, screen open or not. Nothing else runs while the screen is closed.
- `run()` redraws only when something changed (at most 2/s), when the screen is reopened, after a key press, and once a second for the clock and the age.

**Measured under real Lua** (`tools/test.lua`, official Lua 5.2.4, and Lua 5.3.6 built with `LUA_32BITS` like EdgeTX 2.11), through boot, live, link loss, a 3 h wait, another quad and sensors appearing late:

| | Lua 5.2 | Lua 5.3, 32-bit |
|---|---|---|
| Worst `run()` (full redraw) | 648 instructions, 62 C calls | same |
| Worst `background()` | 123 instructions, 11 C calls | same |
| Garbage, mean per `run()` / `background()` | 6 B / 0 B (~115 B/s with the screen open) | 7 B / 0 B |
| Garbage, worst single call | 3.6 KB (first call after load), 0.5 KB after (opening the screen: the settings table) | 8.1 KB (Lua's string table doubling once, mid-scenario; the script before the TX bar hits it too) |
| Script heap after load | 22.8 KB | 22.6 KB |

**What the TX bar costs**, against the script before it, under the same harness (before: worst `run()` 566 instructions and 58 C calls, 5 B mean garbage, 20.4 KB heap):

| | Before | With the TX bar |
|---|---|---|
| A redraw, every value present | 412 instructions, 43 C calls | 475 instructions, 47 C calls |
| Opening the screen (reads Radio Setup, a sample in the same call) | 523 instructions, 53 C calls | 648 instructions, 62 C calls |
| Garbage, opening the screen | | +0.6–0.7 KB (the table `getGeneralSettings()` builds, 15 fields as on EdgeTX 2.10) |
| Garbage, redraws | | no change |
| Heap | | +2.6 KB with debug info, +1.6 KB stripped as the radio runs it |

The heap difference was measured with Lua's string table grown beforehand, so a resize doesn't land in the figure. `background()` doesn't change. With flight and recovr loaded too, the worst 50 ms cycle doesn't change (it is still flight's redraw) and the mean cycle rises by 1 instruction.

Rounding down uses `x - x % 1` instead of `math.floor`. That is exact for every float on both number models (checked over 28 million values, near-integers included) and costs two VM instructions instead of a C call, which saves 15 C calls per redraw. The frames drawn are byte for byte the same as with `math.floor`.

With flight and recovr loaded too, see [the combined numbers](../flight/README.md#cpu-and-memory-with-all-three-screens-loaded).

At 0.3–0.5 µs per instruction and 1–5 µs per C call on the 168 MHz STM32F407, the worst redraw is about 0.6 ms, about 1 % of the 50 ms slice. `background()` with the screen closed is under 0.1 ms every 0.4 s.

**Tiny font on the radio** (Dec 15 2026): EdgeTX exports `TINSIZE` to Lua on colour radios only, so on B&W radios the coordinates drew in the standard font. The script now uses `TINSIZE or 0x100` (the 128x64 value), resolved once at load: no cost per call. `tools/test.lua` leaves `TINSIZE` undefined as on the radio.

## Testing

From `tools/`:

```
lua5.2 test.lua ../SCRIPTS/TELEMETRY/preflt.lua frames52.txt 1 20000
lua5.3 test.lua ../SCRIPTS/TELEMETRY/preflt.lua frames53.txt 1 20000
python check.py frames52.txt frames53.txt
```

- `test.lua` runs the **real** script under real Lua with EdgeTX mocks. The `lcd` mocks reject any non-integer or out-of-range argument (as EdgeTX 2.11 does) and any non-printable text. Scenarios: no data at boot, live, bench oddities (5 sats, 10 mW, low pack), lost 12 s and 2 min, live without a fix, a 3-minute flight with the screen closed, 3 h lost with the screen off, another quad without GPS and with one antenna (fails if any old value shows), and `RQly` discovered after the link came up. The TX bar is checked call by call: 26 of 36 px at 7.9 V on 6.6–8.4 V with the split at x 54, the settings kept while the screen is shown and re-read when it opens, a warning outside the range, a missing warning, max below min, missing fields, NaN, and no `getGeneralSettings()` at all (text only). The fuzz also varies the settings (odd ranges, NaN, inf, strings) and the radio voltage (NaN, ±inf, negative). It counts VM instructions, C calls and garbage per call, then fuzzes random values and time jumps (20,000 calls per seed, 6 seeds per version: **0 errors**).
- `check.py` replays every frame through the pixel-exact EdgeTX screen emulator (`recovr/tools/edgetx_lcd.py`) and checks:
  - every text is on screen and no text touches another text, a bar, a line or a fill;
  - the flag keeps 2 px clear of the clock for every possible age (0 s to 9999 h);
  - the 5 design states match the approved mockup (`tools/mockups_r3.py`) **pixel for pixel**, with the TX bar drawn into the mockup pixel by pixel from its description, not with the script's arithmetic;
  - Lua 5.3-32 draws exactly the same frames as Lua 5.2.

  Checked by breaking it on purpose: moving the clock and one RSSI line makes it report the collisions; moving the split or the fill by 1 px makes it report 6 and 1 pixels differing.
- `lualint.py` (from `recovr/tools`): no 5.3-only syntax, no unknown globals.

`previews/screens.png` is drawn from the real script's frames. `previews/layouts*.png` are the design rounds, `previews/txbar_options.png` the last round for the TX bar (the bottom layout was picked).
