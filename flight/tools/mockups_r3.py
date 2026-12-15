"""Flight screen sketches, round 3: C2 (OSD) with long-range numbers, small readouts.

- Cruise line at -30 deg, 0.5 px/deg, solid ground (round 2 pick).
- Speed / altitude in small boxes (SML number, TIN unit inside the box).
- Altitude and distance switch to km at 1000 m (1.25 km, 12.6 km).
- Long-range sample values: 6S pack, 40-50 A, 1+ km altitude, 10+ km out.
"""
import os

from mockups import (LCD, house, rel, strip, vsi, arrow, sheet, OUT,
                     RIGHT, CENTERED, SMLSIZE, TINSIZE, FORCE, ERASE, SOLID)  # noqa: F401
from mockups_r2 import attitude

K, REF = 0.5, -30


def km(m):
    """(number, unit): 850 M, 1.25 KM, 12.6 KM."""
    if m < 1000:
        return "%d" % m, "M"
    if m < 10000:
        return "%.2f" % (m / 1000.0), "KM"
    return "%.1f" % (m / 1000.0), "KM"


def rbox(l, x, y, num, unit, right=False, outline=True):
    """Small readout: SML number + TIN unit in one black box, 10 px high.
    x is the left edge, or the right edge when right=True. Returns the box width."""
    nw = l.textWidth(num, SMLSIZE)
    uw = l.textWidth(unit, TINSIZE)
    w = nw + uw + 7
    bx = x - w + 1 if right else x
    l.drawFilledRectangle(bx, y, w, 10, ERASE)
    if outline:
        l.drawRectangle(bx, y, w, 10, FORCE)
    l.drawText(bx + 2, y + 2, num, SMLSIZE)
    l.drawText(bx + 2 + nw + 2, y + 3, unit, TINSIZE)
    return w


def hdgbox(l, cx, y, s, outline=True):
    l.drawFilledRectangle(cx - 11, y, 23, 10, ERASE)
    if outline:
        l.drawRectangle(cx - 11, y, 23, 10, FORCE)
    l.drawText(cx + 1, y + 2, "%03d" % s["hdg"], SMLSIZE | CENTERED)


def homebox(l, cx, y, s, outline=True):
    n, u = km(s["dist"])
    nw, uw = l.textWidth(n, SMLSIZE), l.textWidth(u, TINSIZE)
    w = 13 + nw + 2 + uw + 3
    bx = cx - w // 2
    l.drawFilledRectangle(bx, y, w, 13, ERASE)
    if outline:
        l.drawRectangle(bx, y, w, 13, FORCE)
    arrow(l, bx + 6, y + 6, rel(s), 4)
    l.drawText(bx + 13, y + 4, n, SMLSIZE)
    l.drawText(bx + 13 + nw + 2, y + 5, u, TINSIZE)


def row(l, y, items, x0=0, x1=127):
    """items: list of (prefix_fn or None, text). Evenly spread."""
    ws = [l.textWidth(t, SMLSIZE) + (pw if pf else 0) for pf, pw, t in items]
    gap = (x1 - x0 + 1 - sum(ws)) / float(len(items) - 1)
    x = float(x0)
    for (pf, pw, t), w in zip(items, ws):
        xi = int(round(x))
        if pf:
            pf(xi)
        l.drawText(xi + (pw if pf else 0), y, t, SMLSIZE)
        x += w + gap


def powrow(s):
    return [(None, 0, "%.1f V" % s["v"]), (None, 0, "%.1f A" % s["a"]), (None, 0, "%d %%" % s["thr"])]


def spd(s):
    return "%d" % s["spd"], "KMH"


# ------------------------------------------------------------------ variants
def c3a(s):
    """Small boxes at mid-height on the edges; heading top, home bottom."""
    l = LCD()
    strip(l, s)
    attitude(l, (0, 9, 123, 55), s["pitch"], s["roll"], K, REF, wing=16)
    rbox(l, 0, 27, *spd(s))
    rbox(l, 123, 27, *km(s["alt"]), right=True)
    vsi(l, 125, 9, 55, s["vs"])
    hdgbox(l, 62, 9, s)
    homebox(l, 62, 43, s)
    row(l, 58, powrow(s), 8, 119)
    return l


def c3b(s):
    """Speed, heading, altitude along the top of the horizon; home box at the foot:
    the middle of the horizon is left clear."""
    l = LCD()
    strip(l, s)
    attitude(l, (0, 9, 123, 55), s["pitch"], s["roll"], K, REF, wing=16, ltop=20)
    rbox(l, 0, 9, *spd(s))
    rbox(l, 123, 9, *km(s["alt"]), right=True)
    hdgbox(l, 62, 9, s)
    vsi(l, 125, 9, 55, s["vs"])
    homebox(l, 62, 43, s)
    row(l, 58, powrow(s), 8, 119)
    return l


def c3c(s):
    """As B, but home goes to the bottom line (arrow + distance), so only the top
    edge of the horizon is covered. Boxes without outline (plain black notches)."""
    l = LCD()
    strip(l, s)
    attitude(l, (0, 9, 123, 55), s["pitch"], s["roll"], K, REF, wing=16, ltop=20)
    rbox(l, 0, 9, *spd(s), outline=False)
    rbox(l, 123, 9, *km(s["alt"]), right=True, outline=False)
    hdgbox(l, 62, 9, s, outline=False)
    vsi(l, 125, 9, 55, s["vs"])
    n, u = km(s["dist"])

    def home(x):
        arrow(l, x + 3, 60, rel(s), 3)

    items = [(home, 9, "%s %s" % (n, u.lower()))] + powrow(s)
    row(l, 58, items, 0, 127)
    return l


def c3d(s):
    """As C with outlines, and a thin rule between the horizon and the bottom line."""
    l = LCD()
    strip(l, s)
    attitude(l, (0, 9, 123, 54), s["pitch"], s["roll"], K, REF, wing=16, ltop=20)
    rbox(l, 0, 9, *spd(s))
    rbox(l, 123, 9, *km(s["alt"]), right=True)
    hdgbox(l, 62, 9, s)
    vsi(l, 125, 9, 54, s["vs"])
    n, u = km(s["dist"])

    def home(x):
        arrow(l, x + 3, 60, rel(s), 3)

    items = [(home, 9, "%s %s" % (n, u.lower()))] + powrow(s)
    row(l, 58, items, 0, 127)
    return l


BASE = dict(live=True, age=0, lq=100, v=22.8, thr=64)
STATES = [
    ("Hover after take-off", dict(BASE, pitch=0, roll=0, spd=0, alt=12, vs=0.4, a=8.6, thr=41,
                                  hdg=18, home=200, dist=6)),
    ("Cruise out -35, bank 10", dict(BASE, pitch=-35, roll=10, spd=96, alt=1250, vs=-0.8, a=45.2,
                                     hdg=324, home=141, dist=8420)),
    ("Coming home -28, bank -22", dict(BASE, pitch=-28, roll=-22, spd=112, alt=1180, vs=1.6, a=52.8,
                                       v=21.4, thr=72, hdg=152, home=131, dist=12640)),
    ("LOST 12s, frozen -55 / 25", dict(BASE, live=False, age=12, lq=0, pitch=-55, roll=25, spd=128,
                                       alt=980, vs=-3.5, a=61.0, v=20.9, thr=88, hdg=331, home=146,
                                       dist=15300)),
]


def main():
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in
            (("C3a  small boxes mid-edge, home box at the foot", c3a),
             ("C3b  speed / heading / altitude along the top, home box at the foot", c3b),
             ("C3c  as C3b, home in the bottom line, boxes without outline", c3c),
             ("C3d  as C3c with outlines", c3d))]
    sheet("flight round 3: C (OSD), cruise line -30, long-range numbers", rows,
          os.path.join(OUT, "layouts_r3.png"))
    print("written")


if __name__ == "__main__":
    main()
