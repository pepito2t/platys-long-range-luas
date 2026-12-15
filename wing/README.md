# Wing for the Jumper T20 V2: in-flight screen for fixed wings

[flight](../flight/README.md) for planes and flying wings. A quad cruises about 30° nose down, so flight puts the ground's edge on a −30° cruise line and draws the true horizon dotted above it. A wing cruises level, so here **the ground's edge is the true horizon (0°)**. That is the only difference. The status line, speed, altitude, vertical speed, pack, home arrow and distance, heading tape, home logic, settings and scheduler are flight's code, unchanged.

Built for **ExpressLRS** telemetry from **INAV** (or Betaflight). Every value is the last packet received, shown raw.

![screens](previews/screens.png)

## Install

1. Copy `SCRIPTS/TELEMETRY/wing.lua` to the same folder on the radio's SD card. The name stays within the 6 characters a B&W radio stores for a telemetry script.
2. In the model's **Telemetry** page, run **Discover new sensors** with the plane powered. It reads the same sensors as flight: `RQly`, `Ptch`, `Roll`, `GSpd`, `Alt` (or `GAlt`), `VSpd`, `Hdg` (or `Yaw`), `GPS`, `Sats`, `FM`, `Curr`, `RxBt`, `Capa`.
3. In **Model setup → Display**, set a screen to **Script → wing**.
4. On the bench, tilt the plane nose down and roll it right: the ground must rise and tilt the same way as seen from the cockpit. If not, set `PITCH_DIR` or `ROLL_DIR` to `-1`.

wing and flight can sit side by side on the SD card. Each model picks its own.

## The attitude window

- The black ground's edge is the **true horizon**. In level flight it passes through the aircraft symbol's wings.
- There is no dotted line: the horizon *is* the edge.
- Ladder lines every 15°, labelled every 30° (`30`, `60`, `90` above the horizon, `-30`, `-60`, `-90` below). Half a pixel per degree, as in flight, so the window shows about ±44° of pitch.
- Ladder lines below the horizon are drawn black on the ground.
- The window rolls with `Roll`.

Everything else on the screen is described in [flight's README](../flight/README.md#what-the-screen-shows).

## CPU and memory

`tools/test.lua` runs on real Lua 5.2.4 and 5.3.6 with `LUA_32BITS`. It covers boot, bench, launch, cruise, RTH, link loss, another aircraft, missing sensors, and every pitch × roll in 5° steps with home all around.

| | wing | flight |
|---|---|---|
| Worst `run()` (full redraw) | 3,305 instructions, 185 C calls | 3,331 instructions, 179 C calls |
| Mean `run()` | 549 instructions | 561 instructions |
| Worst `background()` | 52 instructions, 2 C calls | same |
| Garbage, mean per call | 2 B | 2 B |
| Script heap after load (with debug info), 5.2 / 5.3-32 | 40.0 / 39.3 KB | 41.5 / 40.8 KB |

Dropping the dotted horizon saves its clipping maths. The −30° rung, now a normal labelled rung, adds a few C calls when it is in view.

Loaded with preflt and recovr in flight's place (`WING=1 lua5.2 ../../flight/tools/all3.lua`), the counts follow EdgeTX 2.10, which calls every script's `background()` and the shown one's `run()`. The worst 50 ms cycle is **3,649 instructions** (3,656 with flight). The stripped heap of all three after load is **63.5 KB** on 5.2 (64.2 KB with flight) and 61.0 KB on 5.3-32. Lua 5.2 and 5.3-32 give the same counts.

## Testing

From `tools/`:

```
lua5.2    test.lua ../SCRIPTS/TELEMETRY/wing.lua f52.txt
lua5.3-32 test.lua ../SCRIPTS/TELEMETRY/wing.lua f53.txt
python check.py f52.txt f53.txt
WING=1 lua5.2 ../../flight/tools/all3.lua src
```

- `test.lua` is flight's harness with wing attitudes (launch +12°, cruise +3°, RTH −2° banked −22°, a −25° spiral when lost) and INAV modes (`OK`, `ANGL`, `CRS`, `RTH`).
  - The `lcd` mocks reject any non-integer or off-screen argument, as EdgeTX 2.11 does.
  - **The ground is checked pixel by pixel** over the whole sweep: 2,701 attitudes. A pixel of the window is ground exactly when its centre lies below the true horizon. 0 wrong. The same check run on flight.lua fails 2,571 of them, so it does catch a horizon in the wrong place.
  - The pitch sign is checked too. Level puts the ground in the lower half. Ptch 20° nose down (positive, as Betaflight and INAV send it) gives more ground; nose up gives less.
  - The fuzz throws random values, missing sensors and time jumps at the script: 4 seeds × 40,000 calls on each Lua, **0 errors**.
- `check.py` replays every frame through the pixel-exact EdgeTX screen emulator.
  - Every text must stay legible.
  - Lua 5.3-32 must draw the same frames as Lua 5.2. There is one known exception: at a roll of exactly 180°, float32 rounds sin/cos to the other side of a half pixel, so a ladder rung and its label move 1 px.
  - It writes `previews/screens.png` and `previews/raw_128x64.png`.
- `lualint.py` (from `recovr/tools`) finds no 5.3-only syntax and no unknown globals.
