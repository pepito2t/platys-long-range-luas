<p align="center"><img src="img/header.gif" alt="Platy's Long Range LUAs: telemetry screens for long range FPV. preflt, QFlght and recovr running side by side"></p>

**Use one, or all three.** Each script works on its own but are mostly thought to run together and fit well within the radio's Lua CPU load and Memory limits.

## Requirements

As simple as it gets : all you need is 
- An ELRS/CRSF Control link,
- Telemetry turned on in Betaflight/iNav (On by default),
- A compatible controller listed down below.

## The idea

- **Only what matters.** Each screen shows only what you need at that moment of the flight. No menus, no pages, no bloat.
- **Raw values, no verdicts.** Values are shown as the flight controller sends them. The scripts never guess a cell count or say "ready". You decide.
- **Universal formatting.** Every screen has the same flag in the top left corner. `LQ 96` in plain text means telemetry is arriving. `LOST 2m05s`, `NO DATA` or `SAVED 14:32` means it isn't, last packet alaways stays on screen.
- **Light enough to forget.** The scripts performances are measured and thoroughly optimized to run in the background all the time and to be right there the day you'll need that holy QR Code, even if you turned off your controller it'll still be there waiting for you !

## Preflt: before take-off

Before any long-range flight, check your radio link, batteries and GPS status on one screen.

![preflt](img/annot_preflt.png)

![preflt: no data, GPS locking, lost](img/preflt.gif)

## QFlght and WFlght: in the air

Mostly a rescue screen. If you lose video, you can still watch how RTH is doing, or even fly home IFR from it.

![QFlght](img/annot_flight.png)

![QFlght: no data, turning home, lost](img/flight.gif)

### Quad or wing

The two scripts differ only in where they put the horizon line. A quad cruises about 30° nose down and a wing cruises level (0°), so both puts the ground edge where it needs to be. They are two scripts, not a setting, so each stays as light as possible and can be used on specific models.

![QFlght vs WFlght](img/horizon.png)

### How fast the horizon moves

QFlght and WFlght read telemetry every 0.2 s, so 5 fps is their ceiling. Most of the time the limit is the ELRS downlink: on the **Std** telemetry ratio, a new attitude gets through only every 5 to 8 s. For a live-looking horizon, raise the ratio in the ELRS Lua menu: 500 Hz at 1:8, 250 Hz at 1:4 or 150 Hz at 1:2 give 4 to 5 fps. A higher ratio costs stick updates: at 1:4, one packet in four is telemetry instead of sticks. **Race** turns telemetry off while armed, so the screen shows `LOST` in flight.

![QFlght and WFlght refresh per ELRS packet rate and telemetry ratio](img/fps.png)

Calculated from the ExpressLRS source for a Betaflight GPS quad, not measured. INAV sends baro altitude too, so it is about 15 % slower; a quad without GPS is about 30 % faster.

## Recovr: When there's no hope left

Everything you need to get ready for a recovery hike. It shows the horizontal distance and direction from take-off, the altitude relative to take-off, and a QR code of the last GPS fix pointing to Google Maps.

![recovr](img/annot_recovr.png)

![recovr: no data, flying out, saved after a reboot](img/recovr.gif)

It is built to still work when everything else has failed:
- **Lives in the background.** You can fly and open recovr after the crash (as long as you had it assigned in your model telemetry screens)
- **Survives a reboot.** The last fix is saved to the SD card. After the radio is switched off and on, it shows `SAVED` with the time of the save. It gets wiped the next time you plug a quad in.
- **Scans off an OLED in sunlight.** The QR Code is optimized for high error-correction in rough conditions. The raw coordinates stay on screen if the QR won't scan.

## Compatibility

Built for **ExpressLRS** (CRSF telemetry) with **Betaflight** or **INAV**, on EdgeTX 2.9 / 2.10 (Lua 5.2) and 2.11+ (Lua 5.3, 32-bit).
A missing sensor leaves its field blank; the rest of the screen keeps working.

The scripts draw on the 128x64 screen layout, so every EdgeTX radio built with it should show them pixel for pixel, OLED or LCD (set `OLED = false` in recovr on an LCD).
On 212x64 radios they spread over the full width: wider horizon and heading tape, wider columns in preflt, the QR moves to the right edge in recovr.

**Confirmed working, same chip as the T20 V2 (Tested), current EdgeTX:**

| Brand | Radios |
|---|---|
| Jumper | T20, T20 V2, T-Pro V2, T-Pro S, T14, T12 MAX, Bumblebee |
| RadioMaster | Boxer, Zorro, Pocket, TX12 MKII, GX12, MT12 |
| FrSky | QX7 Access (X7 Access) |
| iFlight | Commando 8 |
| HelloRadioSky | V14, V14 LCD |
| BETAFPV | NexRadio 14 (EdgeTX 3.0, untested) |

**Should work (Untested yet), older and slower chip with less memory, last supported by EdgeTX 2.11:**

| Brand | Radios |
|---|---|
| FrSky | QX7, X9 Lite, X9 Lite S, X-Lite, X-Lite S |
| Jumper | T12, T-Lite, T-Pro (first version) |
| RadioMaster | TX12 (first version), T8 |
| BETAFPV | LiteRadio 3 Pro |

**212x64 screen, tested on the FrSky X9D Plus 2019** (EdgeTX 2.11.9, TBS Crossfire). It has the older chip: the X9D, X9D Plus and X9E should work the same, untested.
Load only the screens you use: Lua memory is tight on this chip (all four scripts at once ran out of it on EdgeTX 2.8).

**Not supported:** TBS Tango 2 and Mambo (no EdgeTX build).

**EdgeTX versions:** tested on 2.9 to 2.11. 2.12 should behave like 2.11. The 3.0 release candidate is untested.

Safety aspect worth noting aswell : Scripts can't delay your sticks or crash your controller because EdgeTX runs Lua in a lower-priority task than the mixer.

## Install

![Copy the scripts: plug the radio in by USB, pick USB Storage (SD), copy the .lua files to /SCRIPTS/TELEMETRY/](img/install_1.png)

![Discover the sensors: Model > Telemetry, aircraft powered and GPS locked, Discover new](img/install_2.png)

![Pick the script: Model > Display, set a screen to Script, pick the script; it runs in the background while the model is selected](img/install_3.png)

**Settings** are at the top of each script. Ones you may want to change:

| Script | Setting | Default | What it does |
|---|---|---|---|
| recovr | `OLED` | `true` | `false` on radios with a classic LCD, so the QR's dark modules draw dark |
| all four | `INVERT` | `false` | `true` draws white on black, for radios that can't invert their screen (212x64). recovr's QR keeps its colours |
| recovr | `SAVE_FILE` | `/SCRIPTS/TELEMETRY/recovr.dat` | Where the last fix is saved. `nil` turns saving off |

## Inspirations and optimisations

These scripts grew out of two open-source projects:
- [INAV LuaTelemetry](https://github.com/iNavFlight/LuaTelemetry) for QFlght;
- [alufers' EdgeTX GPS QR code](https://github.com/alufers/edgetx-gps-qrcode) for recovr.

Both inspired the idea and the code, and credit goes to their authors.

Each pair was run through the same 15-minute flight session under real Lua 5.2 (EdgeTX 2.9 / 2.10), with stripped bytecode. CPU is the mean number of Lua VM instructions per 50 ms cycle, with the script's screen shown and while it runs in the background. Memory is the peak Lua heap over the session. Bars are to scale. Above each chart, both scripts' screens with the same telemetry, drawn by the same renderer.

### QFlght vs INAV LuaTelemetry 1.7.5, Pilot (glass cockpit) view

![QFlght vs INAV Pilot](img/flight_vs_inav.png)

This is not a fair fight. The glass cockpit is a small part of what INAV LuaTelemetry does: it has several views, a menu, settings, alerts, voice callouts and support for many radios. The comparison is still useful, because it shows how much lighter the bare minimum I actually use in the air can be.

### recovr vs GPS QR 1.0.0

![recovr vs GPS QR](img/recovr_vs_gpsqr.png)
