"""Layout studies for preflt: pixel-exact 128x64 mock-ups, drawn with the same
lcd.* calls the Lua script would make (recovr/tools/edgetx_lcd.py)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "recovr", "tools"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from edgetx_lcd import LCD, INVERS, RIGHT, SMLSIZE, MIDSIZE, TINSIZE, DOTTED, FORCE, ERASE, CENTERED  # noqa: E402

OUT = os.path.join(HERE, "..", "previews")

# Two believable bench states (sensor names are the EdgeTX CRSF ones)
GOOD = dict(name="Ready", Sats=14, lat=45.50731, lon=-73.55912, RxBt=16.62, cells=4,
            tx=7.9, TPWR=250, RQly=100, r1=-38, r2=-41, link=True)
BAD = dict(name="Not ready", Sats=5, lat=45.50731, lon=-73.55912, RxBt=14.95, cells=4,
           tx=6.8, TPWR=10, RQly=100, r1=-38, r2=-71, link=True)
LOST = dict(GOOD, name="Link lost 12 s ago (held)", live=False, age=12)
GOOD["live"] = BAD["live"] = True

MIN_SATS, MIN_CELL, MIN_TX, MAX_IMB = 8, 3.95, 7.0, 10


def checks(s):
    """A held (LOST) packet never passes a check: nothing is green on old data."""
    live = s["live"]
    gps = live and s["Sats"] >= MIN_SATS
    bat = live and s["RxBt"] / s["cells"] >= MIN_CELL and s["tx"] >= MIN_TX
    rf = live and abs(s["r1"] - s["r2"]) <= MAX_IMB
    return gps, bat, rf


def status(l, x, y, s, flags=0):
    """The link flag, right-aligned at x: LIVE, or inverted LOST + age."""
    if s["live"]:
        l.drawText(x, y, "LIVE", RIGHT | flags)
    else:
        l.drawText(x, y, "LOST %ds" % s["age"], RIGHT | INVERS | flags)


def coord(v, neg="S", pos="N"):
    return "--" if v is None else "%.5f" % v


def dbm(v):
    return "--" if v is None else "%d" % v


def bar(l, x, y, w, h, frac):
    l.drawRectangle(x, y, w, h, FORCE)
    fw = int(round((w - 2) * max(0.0, min(1.0, frac))))
    if fw > 0:
        l.drawFilledRectangle(x + 1, y + 1, fw, h - 2, FORCE)


def rssi_frac(v):
    return 0 if v is None else (v + 110) / 80.0      # -110..-30 dBm


# ------------------------------------------------------------------ A: rows
def a_rows(s):
    """recovr's look: label left, value right, dotted rules. Flag top right."""
    l = LCD()
    g, b, r = checks(s)
    def tag(y, t, ok):
        l.drawText(0, y, t, 0 if ok else INVERS)
    tag(0, "GPS", g)
    l.drawText(22, 0, "%d SATS" % s["Sats"], 0)
    status(l, 127, 0, s)
    l.drawText(0, 8, coord(s["lat"]), 0)
    l.drawText(127, 8, coord(s["lon"]), RIGHT)
    l.drawLine(0, 17, 127, 17, DOTTED, FORCE)
    tag(20, "QUAD", b)
    l.drawText(127, 20, "%dS %.2f V/C %.1f V" % (s["cells"], s["RxBt"] / s["cells"], s["RxBt"]), RIGHT | SMLSIZE)
    l.drawText(0, 28, "RADIO", 0)
    l.drawText(127, 28, "%.1f V" % s["tx"], RIGHT)
    l.drawLine(0, 37, 127, 37, DOTTED, FORCE)
    tag(40, "LINK", r)
    l.drawText(127, 40, "%d mW  LQ %d" % (s["TPWR"], s["RQly"]), RIGHT)
    l.drawText(0, 49, "ANT1", SMLSIZE)
    l.drawText(60, 49, "%s dBm" % dbm(s["r1"]), RIGHT | SMLSIZE)
    l.drawText(68, 49, "ANT2", SMLSIZE)
    l.drawText(127, 49, "%s dBm" % dbm(s["r2"]), RIGHT | SMLSIZE)
    bar(l, 0, 57, 60, 6, rssi_frac(s["r1"]))
    bar(l, 68, 57, 60, 6, rssi_frac(s["r2"]))
    return l


# ------------------------------------------------------------------ B: checklist
def b_check(s):
    """Flag top left, GO / WAIT verdict top right, a box per section fills when good."""
    l = LCD()
    g, b, r = checks(s)
    allok = g and b and r
    if s["live"]:
        l.drawText(0, 0, "LIVE", 0)
    else:
        l.drawText(0, 0, "LOST %ds" % s["age"], INVERS)
    if allok:
        l.drawFilledRectangle(98, 0, 30, 9, FORCE)
        l.drawText(113, 1, "GO", CENTERED | INVERS)
    else:
        l.drawRectangle(98, 0, 30, 9, FORCE)
        l.drawText(113, 1, "WAIT", CENTERED)
    l.drawLine(0, 11, 127, 11, 0xFF, FORCE)

    def row(y, ok, label, value, small):
        if ok:
            l.drawFilledRectangle(0, y, 7, 7, FORCE)
        else:
            l.drawRectangle(0, y, 7, 7, FORCE)
        l.drawText(10, y, label, 0)
        l.drawText(127, y, value, RIGHT)
        l.drawText(127, y + 8, small, RIGHT | SMLSIZE)

    row(14, g, "GPS", "%d SATS" % s["Sats"], "%s  %s" % (coord(s["lat"]), coord(s["lon"])))
    row(29, b, "BAT", "%dS %.1f V" % (s["cells"], s["RxBt"]),
        "%.2f V/C   RADIO %.1f V" % (s["RxBt"] / s["cells"], s["tx"]))
    row(44, r, "LINK", "%d mW  LQ %d" % (s["TPWR"], s["RQly"]),
        "ANT %s / %s dBm" % (dbm(s["r1"]), dbm(s["r2"])))
    return l


# ------------------------------------------------------------------ C: columns
def c_cols(s):
    """Three columns, one hero number each. Flag across the bottom."""
    l = LCD()
    g, b, r = checks(s)
    for x, t, ok in ((0, "GPS", g), (43, "BAT", b), (86, "LINK", r)):
        if ok:
            l.drawText(x + 21, 0, t, CENTERED | SMLSIZE)
        else:
            l.drawFilledRectangle(x, 0, 42, 7, FORCE)
            l.drawText(x + 21, 0, t, CENTERED | SMLSIZE | INVERS)
    l.drawLine(42, 0, 42, 53, DOTTED, FORCE)
    l.drawLine(85, 0, 85, 53, DOTTED, FORCE)
    # GPS
    l.drawText(21, 10, "%d" % s["Sats"], CENTERED | MIDSIZE)
    l.drawText(21, 24, "SATS", CENTERED | SMLSIZE)
    l.drawText(1, 36, coord(s["lat"]), TINSIZE)
    l.drawText(1, 43, coord(s["lon"]), TINSIZE)
    # BAT
    l.drawText(64, 10, "%.2f" % (s["RxBt"] / s["cells"]), CENTERED | MIDSIZE)
    l.drawText(64, 24, "V/C %dS" % s["cells"], CENTERED | SMLSIZE)
    l.drawText(64, 35, "%.1f V" % s["RxBt"], CENTERED | SMLSIZE)
    l.drawText(64, 44, "TX %.1f V" % s["tx"], CENTERED | SMLSIZE)
    # LINK
    l.drawText(107, 10, "%d" % s["TPWR"], CENTERED | MIDSIZE)
    l.drawText(107, 24, "mW", CENTERED | SMLSIZE)
    for i, (k, y) in enumerate((("r1", 33), ("r2", 43))):
        pass  # antenna 1 on top, 2 below
        l.drawText(127, y, "%s dBm" % dbm(s[k]), RIGHT | SMLSIZE)
        bar(l, 88, y + 7, 40, 3, rssi_frac(s[k]))
    # status strip
    l.drawLine(0, 55, 127, 55, 0xFF, FORCE)
    if s["live"]:
        l.drawText(0, 57, "LIVE", SMLSIZE)
    else:
        l.drawFilledRectangle(0, 56, 128, 8, FORCE)
        l.drawText(64, 57, "LOST %ds  HOLDING LAST PACKET" % s["age"], CENTERED | SMLSIZE | INVERS)
    if s["live"]:
        l.drawText(127, 57, "LQ %d" % s["RQly"], RIGHT | SMLSIZE)
    return l


# ------------------------------------------------------------------ D: gauges
def d_gauges(s):
    """Every item is a label, a value and a gauge. Flag top right."""
    l = LCD()
    g, b, r = checks(s)
    live = s["live"]
    cell = s["RxBt"] / s["cells"]
    imb = abs(s["r1"] - s["r2"]) > MAX_IMB
    rows = [
        ("SATS", "%d" % s["Sats"], s["Sats"] / 20.0, live and s["Sats"] >= MIN_SATS),
        ("QUAD", "%.2f V/C" % cell, (cell - 3.3) / 0.9, live and cell >= MIN_CELL),
        ("RADIO", "%.1f V" % s["tx"], (s["tx"] - 6.4) / 2.0, s["tx"] >= MIN_TX),
        ("TX", "%d mW" % s["TPWR"], {10: .1, 25: .2, 50: .3, 100: .4, 250: .6, 500: .8, 1000: 1}[s["TPWR"]], live),
        ("ANT1", "%s dBm" % dbm(s["r1"]), rssi_frac(s["r1"]), live and not (imb and s["r1"] < s["r2"])),
        ("ANT2", "%s dBm" % dbm(s["r2"]), rssi_frac(s["r2"]), live and not (imb and s["r2"] < s["r1"])),
    ]
    l.drawText(0, 0, "%s %s" % (coord(s["lat"]), coord(s["lon"])), SMLSIZE)
    status(l, 127, 0, s, SMLSIZE)
    l.drawLine(0, 7, 127, 7, 0xFF, FORCE)
    for i, (lab, val, frac, ok) in enumerate(rows):
        y = 10 + i * 9
        l.drawText(0, y, lab, SMLSIZE | (0 if ok else INVERS))
        l.drawText(73, y, val, RIGHT | SMLSIZE)
        bar(l, 78, y, 50, 6, frac)
    return l


VARIANTS = [
    ("A  Rows", "recovr's grammar: label left, value right, dotted rules", a_rows),
    ("B  Checklist", "GO / WAIT verdict, a box per section fills when good", b_check),
    ("C  Columns", "GPS | BAT | LINK, one big number each", c_cols),
    ("D  Gauges", "every value with a bar; the two antennas side by side", d_gauges),
]
STATES = [GOOD, BAD, LOST]


def font(sz):
    for p in ("/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(p, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def main():
    os.makedirs(OUT, exist_ok=True)
    SCALE = 4
    fw, fh = 128 * SCALE + 24, 64 * SCALE + 24
    pad, top, rowh = 30, 70, fh + 90
    sheet = Image.new("RGB", (pad + len(STATES) * (fw + pad), top + len(VARIANTS) * rowh),
                      (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 18), "preflt: layout studies (128x64, EdgeTX fonts, pixel-exact)",
           fill=(240, 240, 240), font=font(30))
    for vi, (title, sub, fn) in enumerate(VARIANTS):
        y = top + vi * rowh
        d.text((pad, y), title, fill=(240, 240, 240), font=font(24))
        d.text((pad + 190, y + 4), sub, fill=(150, 156, 166), font=font(20))
        for si, s in enumerate(STATES):
            lcd = fn(s)
            img = lcd.image(SCALE, on=(226, 238, 255), off=(8, 10, 14))
            fr = Image.new("RGB", (fw, fh), (34, 36, 40))
            fr.paste(img, (12, 12))
            x = pad + si * (fw + pad)
            sheet.paste(fr, (x, y + 36))
            d.text((x, y + 36 + fh + 6), s["name"], fill=(150, 156, 166), font=font(18))
            fr.save(os.path.join(OUT, "%s_%s.png" % (title.split()[0].lower(), s["name"].replace(" ", "_").lower())))
    sheet.save(os.path.join(OUT, "layouts.png"))
    print("written", os.path.abspath(OUT))


if __name__ == "__main__":
    main()
