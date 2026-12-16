# Platy's Long Range LUAs

Telemetry screens for long-range FPV on EdgeTX radios with a 128x64 black-and-white screen, built on a Jumper T20 V2. One for each moment of a flight: before take-off, in the air, and after things went wrong.

| Script | When | What |
|---|---|---|
| **preflt** | Before take-off | Link, batteries and GPS on one screen |
| **QFlght** | In the air, quadcopters | Attitude, pack, speed, altitude, home |
| **WFlght** | In the air, wings | The same screen with the horizon set for a wing |
| **recovr** | After a crash | Distance, direction and a QR of the last GPS fix |

Built for **ExpressLRS** (CRSF telemetry) with **Betaflight** or **INAV**, on EdgeTX 2.9 / 2.10 (Lua 5.2) and 2.11+ (Lua 5.3, 32-bit).

**Use one, or all three.** Each script works on its own, so pick what you need. They are also built to run together: preflt, QFlght (or WFlght) and recovr loaded at once fit well within the radio's Lua memory (see [all three at once](#all-three-at-once)).

## The idea

- **Only what matters.** Each screen shows only what you need at that moment of the flight. No menus, no pages, no bloat.
- **Raw values, no verdicts.** Voltages, RSSI, LQ and satellites are shown as the flight controller sends them. The scripts never guess a cell count or say "ready". You decide.
- **Status is never ambiguous.** Every screen has the same flag in the top left corner. `LQ 96` in plain text means telemetry is arriving. `LOST 2m05s`, `NO DATA` or `SAVED 14:32` in inverted text means it isn't, and everything on screen is the last packet. Inverted text means no telemetry, nothing else.
- **Readable at a glance.** Text sits on horizontal lines, there is always a space between a number and its unit, and fonts are sized to be read on a bright day.
- **Light enough to forget.** The scripts are measured, not guessed: VM instructions, C calls, garbage and heap, under real Lua 5.2 and 5.3. They do a fraction of the work of the scripts they grew from (see [how light](#how-light)), and they can't delay your sticks, because EdgeTX runs Lua in a lower-priority task than the mixer.

## preflt: before take-off

Before any long-range flight, check your link, batteries and GPS on one screen.

![preflt](img/annot_preflt.png)

The TX bar uses the battery range set in **Radio Setup → Battery range** and is split at the **Battery warning** level, so you see which side of the warning you are on.

![preflt: no data, GPS locking, lost](img/preflt.gif)

## QFlght and WFlght: in the air

Mostly a rescue screen. If you lose video, you can still watch how RTH is doing, or fly home IFR from it.

![QFlght](img/annot_flight.png)

![QFlght: no data, turning home, lost](img/flight.gif)

### Quad or wing

The two scripts differ only in where they put the ground. A quad cruises about 30° nose down, so **QFlght** puts the ground edge on the −30° line: cruising reads level, and a dotted line marks the true horizon. A wing cruises level, so **WFlght** puts the ground edge on the true horizon. They are two scripts, not a setting, so each stays as light as possible.

![QFlght vs WFlght](img/horizon.png)

## recovr: when there's no hope left

Use it to get ready for the hike. It shows the horizontal distance and direction from take-off, the altitude relative to take-off, and a QR code of the last GPS fix. Scan the QR with your phone camera and Google Maps opens with a pin on the aircraft.

![recovr](img/annot_recovr.png)

![recovr: no data, flying out, saved after a reboot](img/recovr.gif)

It is built to still work when everything else has failed:
- **Records while hidden.** The tracking runs in `background()`, so you can fly from another screen and open recovr only after the crash.
- **Survives a reboot.** The last fix is saved to the SD card. After the radio is switched off and on, it shows `SAVED` with the time of the save.
- **Never shows a stale position as current.** The moment any aircraft links, the old fix is wiped and the screen follows that one. An old position can't be mistaken for the one in your hands.
- **Scans off an OLED in sunlight.** The phone's fast shutter catches the OLED's rolling scan as dark bands. The QR encodes `maps.google.com/?q=lat,lon` without `https://`, which makes the payload short enough for error-correction level M at the same 29×29 size. Under a 4-row dark band, the code still decodes at 62 % of band positions, up from 25 % with level L.
- **Never stalls the radio.** The QR encode is split into five steps, each in a different cycle, and runs at most once every 5 s. The QR is drawn as 150–180 merged rectangles instead of 841 pixels. The raw coordinates stay on screen if the QR won't scan.

## Install

1. Copy the scripts you want to `/SCRIPTS/TELEMETRY/` on the radio's SD card:

   | Script | Copy |
   |---|---|
   | preflt | `preflt/preflt.lua` |
   | QFlght | `flight/QFlght.lua` (quadcopters) |
   | WFlght | `flight/WFlght.lua` (wings) |
   | recovr | `recovr/recovr.lua` |

2. In the model's **Telemetry** page, run **Discover new sensors** with the aircraft powered and the GPS locked. Sensors discovered later are picked up within 2 s, no restart needed.
3. In the model's **Display** page, set a screen to **Script** and pick the script.

The names are 6 characters or fewer because B&W radios store a telemetry script's name in 6 characters.

Works with any ExpressLRS (CRSF) telemetry. A missing sensor leaves its field blank; the rest of the screen keeps working.

**Settings** are at the top of each script. The defaults suit Betaflight and INAV. Ones you may want to change:

| Script | Setting | Default | What it does |
|---|---|---|---|
| recovr | `OLED` | `true` | `false` on radios with a classic LCD, so the QR's dark modules draw dark |
| recovr | `SAVE_FILE` | `/SCRIPTS/TELEMETRY/recovr.dat` | Where the last fix is saved. `nil` turns saving off |
| QFlght / WFlght | `PITCH_DIR`, `ROLL_DIR` | `1` | `-1` if the screen pitches or rolls the wrong way |
| QFlght / WFlght, recovr | `HOME_SATS` | `5` | Satellites needed before a position may become home (the lowest Betaflight allows; home is taken at arming anyway) |

## All three at once

EdgeTX loads every telemetry screen's script together. It calls `background()` on all of them every cycle and `run()` only on the screen shown. So the cost that matters is the heap of all three and one `run()` plus three `background()` calls. This was measured with preflt, QFlght and recovr in one Lua state, through a whole simulated session: boot, bench, arming, 10 minutes out to 12 km and back while switching screens, link loss and a full attitude sweep.

| All three loaded | Lua 5.2 | Lua 5.3, 32-bit |
|---|---|---|
| Worst 50 ms cycle | about 3,700 VM instructions | same |
| Heap after load (stripped bytecode) | 64 KB | 62 KB |
| Heap after the session | about 72 KB | about 72 KB |

The heap figures are from a 64-bit Mac, where pointers are twice the radio's size, so the radio needs less. On the T20 V2 itself, with all three loaded, the Debug page shows **49,820 bytes free**, Lua at **10 ms** and the mixer at **0.20 ms**.

## Compatibility

The scripts draw on the 128x64 screen layout, so every EdgeTX radio built with it should show them pixel for pixel, OLED or LCD (set `OLED = false` in recovr on an LCD).

**Tested:** Jumper T20 V2.

**Should work, same fast chip as the T20 V2, current EdgeTX:**

| Brand | Radios |
|---|---|
| Jumper | T20, T20 V2, T-Pro V2, T-Pro S, T14, T12 MAX, Bumblebee |
| RadioMaster | Boxer, Zorro, Pocket, TX12 MKII, GX12, MT12 |
| FrSky | QX7 Access (X7 Access) |
| iFlight | Commando 8 |
| HelloRadioSky | V14, V14 LCD |
| BETAFPV | NexRadio 14 (EdgeTX 3.0, untested) |

**Should work, older and slower chip with less memory, last supported by EdgeTX 2.11:**

| Brand | Radios |
|---|---|
| FrSky | QX7, X9 Lite, X9 Lite S, X-Lite, X-Lite S |
| Jumper | T12, T-Lite, T-Pro (first version) |
| RadioMaster | TX12 (first version), T8 |
| BETAFPV | LiteRadio 3 Pro |

Each script alone peaks at about 31 to 41 KB of heap, about half of what INAV LuaTelemetry needs, and that lists the QX7 as supported. Running all three at once on these radios is the case most worth reporting back.

**Not supported:** TBS Tango 2 and Mambo (no EdgeTX build), FrSky X9D, X9D Plus and X9E (212x64 screen).

**EdgeTX versions:** tested on 2.9 to 2.11. 2.12 should behave like 2.11. The 3.0 release candidate is untested.

## How light

These scripts grew out of two open-source projects:
- [INAV LuaTelemetry](https://github.com/iNavFlight/LuaTelemetry) for QFlght;
- [alufers' EdgeTX GPS QR code](https://github.com/alufers/edgetx-gps-qrcode) for recovr.

Both inspired the idea and the code, and credit goes to their authors.

Each pair was run through the same 15-minute flight session under real Lua 5.2 (EdgeTX 2.9 / 2.10), with stripped bytecode. CPU is the mean number of Lua VM instructions per 50 ms cycle, with the script's screen shown and hidden. Memory is the peak Lua heap over the session. Bars are to scale. Above each chart, both scripts' screens with the same telemetry, drawn by the same renderer.

### QFlght vs INAV LuaTelemetry 1.7.5, Pilot (glass cockpit) view

![QFlght vs INAV Pilot](img/flight_vs_inav.png)

This is not a fair fight. The glass cockpit is a small part of what INAV LuaTelemetry does: it has several views, a menu, settings, alerts, voice callouts and support for many radios. The comparison is still useful, because it shows how much lighter the bare minimum I actually use in the air can be.

### recovr vs GPS QR 1.0.0

![recovr vs GPS QR](img/recovr_vs_gpsqr.png)

GPS QR builds its QR in a single call of about 826,000 instructions, roughly 250–400 ms on the radio, and drops close to 1 MB of garbage. It warns not to open it in flight. recovr's worst cycle is about 3,500 instructions.

## Tested on a Mac, not on the field

Every script ran under real Lua 5.2.4 and Lua 5.3.6 built with `LUA_32BITS` (as in EdgeTX 2.11+), against a mocked EdgeTX API that rejects anything the radio would reject. Each one went through scripted flights, link losses, missing sensors and tens of thousands of fuzzed calls per version, with 0 errors. Every screen image here, the other scripts' included, was drawn by a pixel-exact renderer of the 128x64 screen using EdgeTX's own fonts, from what the real scripts drew.
