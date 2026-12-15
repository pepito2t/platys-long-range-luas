"""Round 2: refinements of layout C (three columns, one hero number each)."""
import os

from PIL import Image, ImageDraw

from mockups import (LCD, INVERS, RIGHT, SMLSIZE, MIDSIZE, TINSIZE, DOTTED, FORCE, ERASE,
                     CENTERED, GOOD, BAD, MIN_SATS, MIN_CELL, MIN_TX, MAX_IMB, bar, rssi_frac,
                     font, OUT)

LOST = dict(GOOD, name="Lost 12 s ago, held", live=False, age=12)
LOST2 = dict(BAD, name="Lost 2 min ago, held", live=False, age=125)
NONE = dict(name="No telemetry yet", live=False, never=True, tx=7.9)
GOOD = dict(GOOD, name="Ready")
BAD = dict(BAD, name="Not ready")
STATES = [GOOD, BAD, LOST, NONE]


def age(s):
    a = s["age"]
    return "%ds" % a if a < 60 else "%dm%02ds" % (a // 60, a % 60)


def ev(s):
    """What fails, item by item. Held data never passes."""
    if s.get("never"):
        return dict(gps=False, sats=False, quad=False, tx=s["tx"] >= MIN_TX, r1=False, r2=False,
                    bat=False, link=False)
    live = s["live"]
    cell = s["RxBt"] / s["cells"]
    imb = abs(s["r1"] - s["r2"]) > MAX_IMB
    e = dict(sats=live and s["Sats"] >= MIN_SATS,
             quad=live and cell >= MIN_CELL,
             tx=s["tx"] >= MIN_TX,
             r1=live and not (imb and s["r1"] < s["r2"]),
             r2=live and not (imb and s["r2"] < s["r1"]))
    e["gps"] = e["sats"]
    e["bat"] = e["quad"] and e["tx"]
    e["link"] = e["r1"] and e["r2"]
    return e


def v(s, fmt, key, div=None):
    if s.get("never"):
        return "--"
    x = s[key] / s[div] if div else s[key]
    return fmt % x


def inv(ok):
    return 0 if ok else INVERS


def flag(l, x, y, s, flags=SMLSIZE):
    if s["live"]:
        return l.drawText(x, y, "LIVE", flags)
    if s.get("never"):
        return l.drawText(x, y, "NO DATA", flags | INVERS)
    return l.drawText(x, y, "LOST " + age(s), flags | INVERS)


def headers(l, e, y=0):
    for x, t, ok in ((0, "GPS", e["gps"]), (43, "BAT", e["bat"]), (86, "LINK", e["link"])):
        if ok:
            l.drawText(x + 21, y, t, CENTERED | SMLSIZE)
        else:
            l.drawFilledRectangle(x, y, 42, 7, FORCE)
            l.drawText(x + 21, y, t, CENTERED | SMLSIZE | INVERS)


def heroes(l, s, y=10):
    l.drawText(21, y, v(s, "%d", "Sats"), CENTERED | MIDSIZE)
    l.drawText(21, y + 14, "SATS", CENTERED | SMLSIZE)
    l.drawText(64, y, v(s, "%.2f", "RxBt", "cells"), CENTERED | MIDSIZE)
    l.drawText(64, y + 14, "V/C" + ("" if s.get("never") else " %dS" % s["cells"]), CENTERED | SMLSIZE)
    l.drawText(107, y, v(s, "%d", "TPWR"), CENTERED | MIDSIZE)
    l.drawText(107, y + 14, "mW", CENTERED | SMLSIZE)


def dividers(l, y0, y1):
    l.drawLine(42, y0, 42, y1, DOTTED, FORCE)
    l.drawLine(85, y0, 85, y1, DOTTED, FORCE)


# ---------------------------------------------------------------- C1 trimmed
def c1(s):
    """C as is, flag cut to LIVE / LOST 12s, and the failing value itself inverted."""
    l = LCD()
    e = ev(s)
    headers(l, e)
    dividers(l, 0, 53)
    heroes(l, s)
    l.drawText(1, 36, v(s, "%.5f", "lat"), TINSIZE)
    l.drawText(1, 43, v(s, "%.5f", "lon"), TINSIZE)
    l.drawText(64, 35, v(s, "%.1f V", "RxBt"), CENTERED | SMLSIZE)
    l.drawText(64, 44, "TX %.1f V" % s["tx"], CENTERED | SMLSIZE | inv(e["tx"]))
    for k, y in (("r1", 33), ("r2", 43)):
        l.drawText(127, y, v(s, "%d dBm", k), RIGHT | SMLSIZE | inv(e[k] or not s["live"]))
        bar(l, 88, y + 8, 40, 3, 0 if s.get("never") else rssi_frac(s[k]))
    l.drawLine(0, 55, 127, 55, 0xFF, FORCE)
    flag(l, 0, 57, s)
    l.drawText(127, 57, v(s, "LQ %d", "RQly"), RIGHT | SMLSIZE)
    return l


# ---------------------------------------------------------------- C2 gauges
def c2(s):
    """Position joins the flag in the bottom strip; each column gets a gauge with a
    tick at its go/no-go threshold."""
    l = LCD()
    e = ev(s)
    never = s.get("never")
    headers(l, e)
    dividers(l, 0, 53)
    heroes(l, s)
    # threshold gauges, same y in all three columns
    def gauge(x, w, frac, tick):
        bar(l, x, 35, w, 5, frac)
        t = x + 1 + int(round((w - 2) * tick))
        l.drawLine(t, 33, t, 41, 0xFF, FORCE)
    gauge(3, 36, 0 if never else s["Sats"] / 20.0, MIN_SATS / 20.0)
    cell = 0 if never else s["RxBt"] / s["cells"]
    gauge(46, 36, (cell - 3.3) / 0.9, (MIN_CELL - 3.3) / 0.9)
    l.drawText(3, 45, "MIN %d" % MIN_SATS, SMLSIZE)
    l.drawText(64, 45, "TX %.1f V" % s["tx"], CENTERED | SMLSIZE | inv(e["tx"]))
    for k, y in (("r1", 32), ("r2", 43)):
        l.drawText(127, y, v(s, "%d dBm", k), RIGHT | SMLSIZE | inv(e[k] or not s["live"]))
        bar(l, 88, y + 8, 40, 3, 0 if never else rssi_frac(s[k]))
    l.drawLine(0, 55, 127, 55, 0xFF, FORCE)
    flag(l, 0, 57, s)
    if not never:
        l.drawText(127, 57, "%.5f %.5f" % (s["lat"], s["lon"]), RIGHT | TINSIZE)
    return l


# ---------------------------------------------------------------- C3 cards
def card(l, x, y, w, h):
    l.drawRectangle(x, y, w, h, FORCE)
    for cx, cy in ((x, y), (x + w - 1, y), (x, y + h - 1), (x + w - 1, y + h - 1)):
        l.drawPoint(cx, cy, ERASE)


def c3(s):
    """Three rounded cards; the card header is the label, solid when it fails."""
    l = LCD()
    e = ev(s)
    never = s.get("never")
    for x, t, ok in ((0, "GPS", e["gps"]), (43, "BAT", e["bat"]), (86, "LINK", e["link"])):
        card(l, x, 0, 42, 55)
        if not ok:
            l.drawFilledRectangle(x + 1, 1, 40, 7, FORCE)
        l.drawText(x + 21, 1, t, CENTERED | SMLSIZE | inv(ok))
        l.drawLine(x + 1, 8, x + 40, 8, 0xFF, FORCE)
    heroes(l, s, 11)
    l.drawText(21, 38, v(s, "%.5f", "lat"), CENTERED | TINSIZE)
    l.drawText(21, 45, v(s, "%.5f", "lon"), CENTERED | TINSIZE)
    l.drawText(64, 37, v(s, "%.1f V", "RxBt"), CENTERED | SMLSIZE)
    l.drawText(64, 45, "TX %.1f V" % s["tx"], CENTERED | SMLSIZE | inv(e["tx"]))
    for k, y in (("r1", 33), ("r2", 44)):
        l.drawText(125, y, v(s, "%d dBm", k), RIGHT | SMLSIZE | inv(e[k] or not s["live"]))
        bar(l, 89, y + 8, 36, 2, 0 if never else rssi_frac(s[k]))
    flag(l, 0, 57, s)
    l.drawText(127, 57, v(s, "LQ %d", "RQly"), RIGHT | SMLSIZE)
    return l


# ---------------------------------------------------------------- C4 no headers
def c4(s):
    """The units already name the columns, so the header row goes. The flag and
    position take the top strip; a failing column inverts its hero number."""
    l = LCD()
    e = ev(s)
    never = s.get("never")
    flag(l, 0, 0, s)
    l.drawText(127, 0, v(s, "LQ %d", "RQly"), RIGHT | SMLSIZE)
    l.drawLine(0, 8, 127, 8, 0xFF, FORCE)
    dividers(l, 10, 63)
    for cx, key, fmt, unit, ok, div in ((21, "Sats", "%d", "SATS", e["gps"], None),
                                         (64, "RxBt", "%.2f", "V/C", e["quad"], "cells"),
                                         (107, "TPWR", "%d", "mW", s["live"], None)):
        txt = v(s, fmt, key, div)
        w = l.textWidth(txt, MIDSIZE)
        if not ok:
            l.drawFilledRectangle(cx - w // 2 - 2, 12, w + 3, 14, FORCE)
        l.drawText(cx, 13, txt, CENTERED | MIDSIZE | inv(ok))
        l.drawText(cx, 28, unit if key != "RxBt" or never else "V/C %dS" % s["cells"], CENTERED | SMLSIZE)
    l.drawText(21, 42, v(s, "%.5f", "lat"), CENTERED | TINSIZE)
    l.drawText(21, 51, v(s, "%.5f", "lon"), CENTERED | TINSIZE)
    l.drawText(64, 41, v(s, "%.1f V", "RxBt"), CENTERED | SMLSIZE)
    l.drawText(64, 52, "TX %.1f V" % s["tx"], CENTERED | SMLSIZE | inv(e["tx"]))
    for k, y in (("r1", 38), ("r2", 50)):
        l.drawText(127, y, v(s, "%d dBm", k), RIGHT | SMLSIZE | inv(e[k] or not s["live"]))
        bar(l, 88, y + 8, 40, 3, 0 if never else rssi_frac(s[k]))
    return l


VARIANTS = [
    ("C1  Trimmed", "C as is; flag cut to LIVE / LOST 12s; the failing value is inverted too", c1),
    ("C2  Thresholds", "gauges with a tick at the go/no-go line; position moves into the flag strip", c2),
    ("C3  Cards", "three rounded cards, header solid when that card fails", c3),
    ("C4  Headless", "units name the columns; flag + LQ on top; a failing hero inverts", c4),
]


def main():
    SCALE = 4
    fw, fh = 128 * SCALE + 24, 64 * SCALE + 24
    pad, top, rowh = 30, 70, fh + 90
    sheet = Image.new("RGB", (pad + len(STATES) * (fw + pad), top + len(VARIANTS) * rowh), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 18), "preflt round 2: refinements of C", fill=(240, 240, 240), font=font(30))
    for vi, (title, sub, fn) in enumerate(VARIANTS):
        y = top + vi * rowh
        d.text((pad, y), title, fill=(240, 240, 240), font=font(24))
        d.text((pad + 220, y + 4), sub, fill=(150, 156, 166), font=font(20))
        for si, s in enumerate(STATES):
            img = fn(s).image(SCALE, on=(226, 238, 255), off=(8, 10, 14))
            fr = Image.new("RGB", (fw, fh), (34, 36, 40))
            fr.paste(img, (12, 12))
            x = pad + si * (fw + pad)
            sheet.paste(fr, (x, y + 36))
            d.text((x, y + 36 + fh + 6), s["name"], fill=(150, 156, 166), font=font(18))
    sheet.save(os.path.join(OUT, "layouts_c.png"))
    print("written")


if __name__ == "__main__":
    main()
