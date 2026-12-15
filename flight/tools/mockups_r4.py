"""Flight screen sketches, round 4.

- Speed / altitude at mid-edge, no outline (black patch only), a size up: STD number
  (MID shown once for comparison), TIN unit.
- Home arrow as a delta (paper-plane) shape instead of a line arrow: three shapes x
  three sizes, at real pixel size, on an arrow sheet.
- Three places for the home readout: box at the foot of the horizon, in the bottom
  line, or next to the heading at the top.
"""
import math
import os

from mockups import (LCD, rel, strip, vsi, sheet, OUT, RIGHT, CENTERED, SMLSIZE,
                     MIDSIZE, TINSIZE, FORCE, ERASE)  # noqa: F401
from mockups_r2 import attitude
from mockups_r3 import km, STATES, K, REF

# unit shapes, tip up, y down; roughly centred on 0,0
SHAPES = {
    "delta": [(0, -1), (0.85, 0.85), (0, 0.4), (-0.85, 0.85)],     # notched paper plane
    "tri": [(0, -1), (0.75, 0.8), (-0.75, 0.8)],                  # plain triangle
    "slim": [(0, -1), (0.6, 0.9), (0, 0.55), (-0.6, 0.9)],        # narrow, deep notch
}


def inside(poly, x, y):
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


_SPR = {}


def sprite(ang, size, shape):
    """Pixel offsets of the shape, angle snapped to 16 directions (what the Lua would
    hold as a table of horizontal spans). Lit where >= 7/16 of the pixel is covered."""
    q = int(round(ang / 22.5)) % 16
    key = (q, size, shape)
    if key not in _SPR:
        a = math.radians(q * 22.5)
        ca, sa = math.cos(a), math.sin(a)
        h = size / 2.0
        poly = [((u * ca - v * sa) * h, (u * sa + v * ca) * h) for u, v in SHAPES[shape]]
        r = int(h) + 2
        _SPR[key] = [(x, y) for y in range(-r, r + 1) for x in range(-r, r + 1)
                     if sum(inside(poly, x + (i + .5) / 4 - .5, y + (j + .5) / 4 - .5)
                            for i in range(4) for j in range(4)) >= 7]
    return _SPR[key]


def spans(ang, size, shape="delta"):
    rows = {}
    for x, y in sprite(ang, size, shape):
        rows.setdefault(y, []).append(x)
    n = 0
    for xs in rows.values():
        xs.sort()
        n += 1 + sum(1 for a, b in zip(xs, xs[1:]) if b != a + 1)
    return n


def delta(l, cx, cy, ang, size=9, shape="delta", halo=False):
    """Filled shape, size px tall, pointing at ang (deg, 0 = up, clockwise)."""
    pts = [(cx + x, cy + y) for x, y in sprite(ang, size, shape)]
    if halo:
        for x, y in pts:
            l.drawFilledRectangle(x - 1, y - 1, 3, 3, ERASE)
    for x, y in pts:
        l._pt(x, y, FORCE)


def readout(l, x, y, num, unit, right=False, big=False):
    """Number + unit on a black patch, no outline. y = top of the number."""
    f = MIDSIZE if big else 0
    nw, uw = l.textWidth(num, f), l.textWidth(unit, TINSIZE)
    hgt = 10 if big else 7
    w = nw + 2 + uw
    bx = x - w + 1 if right else x
    l.drawFilledRectangle(bx - 1, y - 2, w + 3, hgt + 4, ERASE)
    l.drawText(bx, y, num, f)
    l.drawText(bx + nw + 2, y + hgt - 5, unit, TINSIZE)


def edges(l, s, big=False, y=None):
    y = y if y is not None else (27 if big else 29)
    readout(l, 1, y, "%d" % s["spd"], "KMH", big=big)
    n, u = km(s["alt"])
    readout(l, 122, y, n, u, right=True, big=big)


def hdg(l, cx, s):
    l.drawFilledRectangle(cx - 11, 9, 23, 10, ERASE)
    l.drawText(cx + 1, 11, "%03d" % s["hdg"], SMLSIZE | CENTERED)


def dist(s):
    n, u = km(s["dist"])
    return n, u


def powrow(l, s, x0, x1, y=58, home=False):
    items = []
    if home:
        n, u = dist(s)
        items.append(("home", "%s %s" % (n, u.lower())))
    items += [(None, "%.1f V" % s["v"]), (None, "%.1f A" % s["a"]), (None, "%d %%" % s["thr"])]
    ws = [l.textWidth(t, SMLSIZE) + (11 if h else 0) for h, t in items]
    gap = (x1 - x0 + 1 - sum(ws)) / float(len(items) - 1)
    x = float(x0)
    for (h, t), w in zip(items, ws):
        xi = int(round(x))
        if h:
            delta(l, xi + 4, y + 2, rel(s), 8)
            l.drawText(xi + 11, y, t, SMLSIZE)
        else:
            l.drawText(xi, y, t, SMLSIZE)
        x += w + gap


def base(s):
    l = LCD()
    strip(l, s)
    attitude(l, (0, 9, 123, 55), s["pitch"], s["roll"], K, REF, wing=16, ltop=20)
    vsi(l, 125, 9, 55, s["vs"])
    hdg(l, 62, s)
    return l


def p1(s, big=False):
    """Home at the foot of the horizon, black patch, delta 9 px."""
    l = base(s)
    edges(l, s, big)
    n, u = dist(s)
    nw, uw = l.textWidth(n, SMLSIZE), l.textWidth(u, TINSIZE)
    w = 13 + nw + 2 + uw
    bx = 62 - w // 2
    l.drawFilledRectangle(bx - 2, 43, w + 4, 13, ERASE)
    delta(l, bx + 4, 49, rel(s), 11)
    l.drawText(bx + 13, 46, n, SMLSIZE)
    l.drawText(bx + 13 + nw + 2, 47, u, TINSIZE)
    powrow(l, s, 8, 119)
    return l


def p1m(s):
    return p1(s, big=True)


def p2(s):
    """Home first in the bottom line, delta 7 px."""
    l = base(s)
    edges(l, s)
    powrow(l, s, 0, 127, home=True)
    return l


def p3(s):
    """Home next to the heading at the top: 324 | delta 8.42 km."""
    l = LCD()
    strip(l, s)
    attitude(l, (0, 9, 123, 55), s["pitch"], s["roll"], K, REF, wing=16, ltop=20)
    vsi(l, 125, 9, 55, s["vs"])
    n, u = dist(s)
    t = "%03d" % s["hdg"]
    tw, nw, uw = l.textWidth(t, SMLSIZE), l.textWidth(n, SMLSIZE), l.textWidth(u, TINSIZE)
    w = tw + 5 + 11 + nw + 2 + uw
    bx = 62 - w // 2
    l.drawFilledRectangle(bx - 2, 9, w + 4, 12, ERASE)
    l.drawText(bx, 11, t, SMLSIZE)
    l.drawLine(bx + tw + 2, 10, bx + tw + 2, 18, 0x55, FORCE)
    delta(l, bx + tw + 9, 14, rel(s), 9)
    l.drawText(bx + tw + 15, 11, n, SMLSIZE)
    l.drawText(bx + tw + 15 + nw + 2, 12, u, TINSIZE)
    edges(l, s)
    powrow(l, s, 8, 119)
    return l


def arrow_sheet():
    tiles = []
    for shape in ("delta", "slim", "tri"):
        l = LCD()
        l.drawText(0, 1, shape.upper(), SMLSIZE)
        for row, size in enumerate((9, 11)):
            for half in range(2):
                y = 15 + row * 26 + half * 13
                if half == 0:
                    l.drawText(0, y - 2, "%d" % size, TINSIZE)
                for i in range(8):
                    delta(l, 18 + i * 14, y, (half * 8 + i) * 22.5, size, shape)
        tiles.append((l, shape + ": 9 / 11 px, 16 directions"))
    l = LCD()
    for i, (size, ang) in enumerate([(11, 0), (11, 157.5), (11, -22.5), (9, 45)]):
        x, y = 2 + (i % 2) * 64, 6 + (i // 2) * 30
        l.drawFilledRectangle(x, y, 60, 15, FORCE)
        l.drawFilledRectangle(x + 2, y + 1, 56, 13, ERASE)
        delta(l, x + 9, y + 7, ang, size)
        l.drawText(x + 17, y + 4, ["6", "8.42", "12.6", "980"][i], SMLSIZE)
        l.drawText(x + 17 + l.textWidth(["6", "8.42", "12.6", "980"][i], SMLSIZE) + 2, y + 5,
                   ["M", "KM", "KM", "M"][i], TINSIZE)
    tiles.append((l, "delta in the home box, on ground"))
    sheet("flight round 4: home arrow shapes at real pixel size", [("Shapes", tiles)],
          os.path.join(OUT, "arrows_r4.png"))
    for sh in ("delta", "tri"):
        for sz in (9, 11):
            print(sh, sz, "max drawLine spans", max(spans(a * 22.5, sz, sh) for a in range(16)))


def main():
    arrow_sheet()
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in
            (("P1  home at the foot of the horizon (speed / alt in STD, no outline)", p1),
             ("P1  same, speed / alt in MID for comparison", p1m),
             ("P2  home first in the bottom line", p2),
             ("P3  home next to the heading at the top", p3))]
    sheet("flight round 4: speed / altitude mid-edge without outline, delta home arrow", rows,
          os.path.join(OUT, "layouts_r4.png"))
    print("written")


if __name__ == "__main__":
    main()
