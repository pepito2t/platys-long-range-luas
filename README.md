# Platy's Long Range LUAs

Three telemetry screens for long-range FPV on EdgeTX radios with a 128x64 black-and-white screen, built on a Jumper T20 V2. One for each moment of a flight: before take-off, in the air, and after things went wrong. A fourth, `wing`, is the in-flight screen for fixed wings.

Built for **ExpressLRS** (CRSF telemetry) with **Betaflight** or **INAV**, on EdgeTX 2.9 / 2.10 (Lua 5.2) and 2.11+ (Lua 5.3, 32-bit).

## The idea

- **Only what matters.** Each screen shows only what you need at that moment of the flight. No menus, no pages, no bloat.
- **Raw values, no verdicts.** Voltages, RSSI, LQ and satellites are shown as the flight controller sends them. The scripts never guess a cell count or say "ready". You decide.
- **Status is never ambiguous.** Every screen has the same flag in the top left corner. `LQ 96` in plain text means telemetry is arriving. `LOST 2m05s`, `NO DATA` or `SAVED 14:32` in inverted text means it isn't, and everything on screen is the last packet. Inverted text means no telemetry, nothing else.
- **Readable at a glance.** Text sits on horizontal lines, there is always a space between a number and its unit, and fonts are sized to be read on a bright day.
- **Light enough to forget.** The scripts are measured, not guessed: VM instructions, C calls, garbage and heap, under real Lua 5.2 and 5.3. They do a fraction of the work of the scripts they grew from (see [the numbers](#how-light)), and they can't delay your sticks, because EdgeTX runs Lua in a lower-priority task than the mixer.

## preflt: before take-off

Before any long-range flight, check your link, batteries and GPS on one screen:
- **LINK**: ELRS TX power and the RSSI of both receiver antennas, with bars.
- **BAT**: the quad's pack voltage and the radio's own battery. The bar uses the range set in Radio Setup and is split at its warning level.
- **GPS**: satellites and position.

The top line shows LQ, the clock and the flight mode.

![preflt](img/preflt.png)

[preflt/README.md](preflt/README.md): install, every field, settings, CPU, tests.

## flight: in the air

Mostly a rescue screen. If you lose video, you can still watch how RTH is doing, or fly the quad home IFR from it:
- the attitude (horizon, pitch ladder, roll);
- pack voltage, speed, current and mAh used;
- altitude with a vertical speed bar;
- distance and an arrow to home;
- a heading tape.

The horizon is offset by −30° to match a quad's forward-pitch cruise.

![flight](img/flight.png)

[flight/README.md](flight/README.md)

## wing: in the air, fixed wing

The same screen as flight, with the ground edge on the true horizon (0°) instead of the −30° quad cruise line, and no dotted horizon. It is a separate script so each one stays as light as possible. Both read the same sensors, so put flight on your quads and wing on your planes.

![wing](img/wing.png)

[wing/README.md](wing/README.md)

## recovr: when there's no hope left

Use it to get ready for the hike. It shows the horizontal distance and direction from take-off, the altitude relative to take-off (D+), and a QR code of the last GPS fix. Scan the QR with your phone camera and Google Maps opens with a pin on the quad.

![recovr](img/recovr.png)

It is built to still work when everything else has failed:
- **Records while hidden.** The tracking runs in `background()`, so you can fly from the main screen and open recovr only after the crash.
- **Survives a reboot.** The last fix is saved to the SD card. After the radio is switched off and on, it shows `SAVED` with the time of the save.
- **Never shows a stale position as current.** The moment any quad links, the old fix is wiped and the screen follows that quad. An old position can't be mistaken for the one in your hands.
- **Scans off an OLED in sunlight.** The phone's fast shutter catches the OLED's rolling scan as dark bands. The QR encodes `maps.google.com/?q=lat,lon` without `https://`, which makes the payload short enough for error-correction level M at the same 29×29 size. ECC M repairs 13 codewords instead of 7. Under a 4-row dark band, the code still decodes at 62 % of band positions, up from 25 % (`recovr/tools/banding.py`).
- **Never stalls the radio.** The QR encode is split into five steps, each in a different cycle, and runs at most once every 5 s. The QR is drawn as 150–180 merged rectangles instead of 841 pixels. The raw coordinates stay on screen if the QR won't scan.

[recovr/README.md](recovr/README.md)

## How light

These scripts grew out of two open-source projects:
- [INAV LuaTelemetry](https://github.com/iNavFlight/LuaTelemetry) for flight;
- [alufers' EdgeTX GPS QR code](https://github.com/alufers/edgetx-gps-qrcode) for recovr.

Both inspired the idea and the code, and credit goes to their authors.

Each pair was run through the same 15-minute flight session under real Lua 5.2 (EdgeTX 2.9 / 2.10), with stripped bytecode. CPU is the mean number of Lua VM instructions per 50 ms cycle, with the script's screen shown and hidden. Memory is the peak Lua heap over the session. Bars are to scale.

### flight vs INAV LuaTelemetry 1.7.5, Pilot (glass cockpit) view

![flight vs INAV Pilot](compare/img/flight_vs_inav.png)

This is not a fair fight. The glass cockpit is a small part of what INAV LuaTelemetry does: it has several views, a menu, settings, alerts, voice callouts and support for many radios. The comparison is still useful, because it shows how much lighter the bare minimum I actually use in the air can be.

### recovr vs GPS QR 1.0.0

![recovr vs GPS QR](compare/img/recovr_vs_gpsqr.png)

GPS QR builds its QR in a single call of about 826,000 instructions, roughly 250–400 ms on the radio, and drops close to 1 MB of garbage. It warns not to open it in flight. recovr's worst cycle is about 3,500 instructions.

The full method, worst cycles, garbage, Lua 5.3 results and how to reproduce them are in [compare/README.md](compare/README.md). Neither original script is copied into this repo: the harness loads them from your own clones.

## Install

From each folder, copy `SCRIPTS/TELEMETRY/<name>.lua` to the same path on the radio's SD card. Then set a model's display screen to **Script → `<name>`**. Each script's README lists the sensors to discover and the settings at the top of the script.

| Script | Copy |
|---|---|
| preflt | `preflt/SCRIPTS/TELEMETRY/preflt.lua` |
| flight | `flight/SCRIPTS/TELEMETRY/flight.lua` |
| wing | `wing/SCRIPTS/TELEMETRY/wing.lua` |
| recovr | `recovr/SCRIPTS/TELEMETRY/recovr.lua` |

The names are 6 characters or fewer because B&W radios store a telemetry script's name in 6 characters.

## Tested on a Mac, not on the field

Each folder has a `tools/` directory with:
- a mocked EdgeTX API run under real Lua 5.2.4 and 5.3.6 (`LUA_32BITS`);
- fuzzing of every sensor;
- a pixel-exact renderer of the 128x64 screen that uses EdgeTX's own fonts (it made every screenshot here);
- a linter for 5.3-only syntax and unknown globals.

The font sheets in `recovr/tools/fonts` come from [EdgeTX](https://github.com/EdgeTX/edgetx) (GPLv2).
