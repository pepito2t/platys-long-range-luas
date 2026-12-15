"""Round 3: C1 with the flag strip on top, permanent section titles, raw voltages,
no ready/not-ready judgment. Inverted = telemetry state only (plus the titles).
Also: recovr with its QR moved right, to check the flag lands on the same pixels."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RECOVR = os.path.join(HERE, "..", "..", "recovr", "tools")
sys.path.insert(0, RECOVR)

from PIL import Image, ImageDraw  # noqa: E402
from mockups import (LCD, INVERS, RIGHT, SMLSIZE, MIDSIZE, TINSIZE, DOTTED, FORCE,  # noqa: E402
                     CENTERED, bar, rssi_frac, font, OUT)

BASE = dict(Sats=14, lat=45.50731, lon=-73.55912, RxBt=16.6, tx=7.9, TPWR=250, RQly=100,
            r1=-38, r2=-41)
STATES = [
    dict(BASE, name="Live", live=True),
    dict(BASE, name="Live, bench oddities", live=True, Sats=5, RxBt=14.9, tx=6.8, TPWR=10, r2=-71),
    dict(BASE, name="Lost 12 s ago, held", live=False, age=12),
    dict(BASE, name="Lost 2 min ago, held", live=False, age=125),
    dict(name="No telemetry yet", live=False, never=True, tx=7.9),
]

FLAG_X, FLAG_Y = 0, 1       # shared with recovr (QR moved to the right)


def age(a):
    """At most 5 chars, so the flag never reaches the clock: 12s, 2m05s, 12m, 1h05m."""
    if a < 60:
        return "%ds" % a
    if a < 600:
        return "%dm%02ds" % (a // 60, a % 60)
    if a < 3600:
        return "%dm" % (a // 60)
    return "%dh%02dm" % (min(a // 3600, 9), a // 60 % 60)


def flag(l, s):
    """LIVE plain; LOST / NO DATA inverted (inverted text needs x+1 for its margin,
    as recovr does at 66/67)."""
    if s["live"]:
        l.drawText(FLAG_X, FLAG_Y, "LIVE", SMLSIZE)
    elif s.get("never"):
        l.drawText(FLAG_X + 1, FLAG_Y, "NO DATA", SMLSIZE | INVERS)
    else:
        l.drawText(FLAG_X + 1, FLAG_Y, "LOST " + age(s["age"]), SMLSIZE | INVERS)


def val(s, fmt, k):
    return "--" if s.get("never") else fmt % s[k]


def preflt(s):
    l = LCD()
    never = s.get("never")
    # strip: flag + LQ
    flag(l, s)
    l.drawText(127, 1, val(s, "LQ %d", "RQly"), RIGHT | SMLSIZE)
    l.drawText(64, 1, "16:24", CENTERED | SMLSIZE)    # radio clock, getDateTime() hour:min
    # titles, always highlighted
    for x, t in ((0, "GPS"), (43, "BAT"), (86, "LINK")):
        l.drawFilledRectangle(x, 9, 42, 8, FORCE)   # starts 1 row above the text: covers INVERS's top margin row
        l.drawText(x + 21, 10, t, CENTERED | SMLSIZE | INVERS)
    l.drawLine(42, 17, 42, 63, DOTTED, FORCE)
    l.drawLine(85, 17, 85, 63, DOTTED, FORCE)
    # heroes
    for cx, k, fmt, unit in ((21, "Sats", "%d", "SATS"), (64, "RxBt", "%.1f", "V"),
                             (107, "TPWR", "%d", "mW")):
        l.drawText(cx, 20, val(s, fmt, k), CENTERED | MIDSIZE)
        l.drawText(cx, 34, unit, CENTERED | SMLSIZE)
    # GPS: position
    l.drawText(21, 46, val(s, "%.5f", "lat"), CENTERED | TINSIZE)
    l.drawText(21, 54, val(s, "%.5f", "lon"), CENTERED | TINSIZE)
    # BAT: radio battery (local, always live)
    l.drawText(64, 49, "TX %.1f V" % s["tx"], CENTERED | SMLSIZE)
    # LINK: both antennas, 1 on top
    for k, y in (("r1", 43), ("r2", 54)):
        l.drawText(127, y, val(s, "%d dBm", k), RIGHT | SMLSIZE)
        bar(l, 88, y + 7, 40, 3, 0 if never else rssi_frac(s[k]))
    return l


def recovr_flipped():
    """recovr's real render (LOST state), QR block moved to the right edge."""
    import mirror
    S = dict(LA=45.50731, LO=-73.55912, HLA=45.50170, HLO=-73.56730, DALT=-23.6, SATS=12,
             live=False, tFix=0)
    lcd, _, _ = mirror.render(S, 12500)
    old = lcd.buf
    new = [[0] * 128 for _ in range(64)]
    for y in range(64):
        for x in range(62):            # text area 66..127 -> 0..61
            new[y][x] = old[y][x + 66]
        for x in range(62, 128):       # QR area 0..65 -> 62..127
            new[y][x] = old[y][x - 62]
    lcd.buf = new
    return lcd


def frame(lcd, scale=4):
    img = lcd.image(scale, on=(226, 238, 255), off=(8, 10, 14))
    fr = Image.new("RGB", (img.width + 24, img.height + 24), (34, 36, 40))
    fr.paste(img, (12, 12))
    return fr


def main():
    pad = 30
    frames = [(frame(preflt(s)), s["name"]) for s in STATES]
    fw, fh = frames[0][0].size
    cols = 3
    rows = (len(frames) + 1 + cols - 1) // cols
    sheet = Image.new("RGB", (pad + cols * (fw + pad), 70 + rows * (fh + 60)), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 18), "preflt round 3: C1, flag on top, raw voltages, no judgment",
           fill=(240, 240, 240), font=font(30))
    tiles = frames + [(frame(recovr_flipped()), "recovr, QR moved right: flag on the same pixels")]
    for i, (fr, cap) in enumerate(tiles):
        x = pad + (i % cols) * (fw + pad)
        y = 70 + (i // cols) * (fh + 60)
        sheet.paste(fr, (x, y))
        d.text((x, y + fh + 6), cap, fill=(150, 156, 166), font=font(18))
    sheet.save(os.path.join(OUT, "layouts_r3.png"))
    preflt(STATES[0]).mono().save(os.path.join(OUT, "r3_raw_128x64.png"))
    print("written")


if __name__ == "__main__":
    main()
