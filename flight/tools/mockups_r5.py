"""Flight screen sketches, round 5: P3 (heading | home at the top) grown.

- The bottom power line moves under the speed (V, A, throttle %), so the horizon can
  run to the bottom of the screen.
- Or the bottom line becomes a heading tape with the home marker on it.
"""
import os

from mockups import (LCD, rel, strip, vsi, sheet, house, OUT, RIGHT, CENTERED, SMLSIZE,
                     MIDSIZE, TINSIZE, FORCE, ERASE, SOLID)  # noqa: F401
from mockups_r2 import attitude
from mockups_r3 import km, STATES, K, REF
from mockups_r4 import delta

FULL = (0, 9, 123, 63)
BAR = (0, 9, 123, 54)


def column(l, x, y, lines, right=False):
    """Stack of readouts on black patches fitted to each line, no outline.
    lines: (num, unit, big). Big = MID number + TIN unit, else SML number + SML unit."""
    for num, unit, big in lines:
        if big == "std":                      # P3 size: STD number, TIN unit
            nf, uf, h, step = 0, TINSIZE, 7, 10
        elif big:
            nf, uf, h, step = MIDSIZE, TINSIZE, 10, 13
        else:
            nf, uf, h, step = SMLSIZE, SMLSIZE, 6, 8
        nw, uw = l.textWidth(num, nf), l.textWidth(unit, uf)
        w = nw + (2 if big else 3) + uw
        bx = x - w + 1 if right else x
        l.drawFilledRectangle(bx - 1, y - 2, w + 3, h + 4 if big else h + 2, ERASE)
        l.drawText(bx, y, num, nf)
        l.drawText(bx + nw + (2 if big else 3), y + h - 5 if big else y, unit, uf)
        y += step


def spd(s):
    return ("%d" % s["spd"], "KMH", True)


def alt(s):
    n, u = km(s["alt"])
    return (n, u, True)


def power(s, thr=True):
    out = [("%.1f" % s["v"], "V", False), ("%.1f" % s["a"], "A", False)]
    return out + [("%d" % s["thr"], "%", False)] if thr else out


def top(l, s, heading=True):
    """P3 strip: [324 |] delta 8.42 km."""
    n, u = km(s["dist"])
    t = "%03d" % s["hdg"]
    tw = l.textWidth(t, SMLSIZE) + 5 if heading else 0
    nw, uw = l.textWidth(n, SMLSIZE), l.textWidth(u, TINSIZE)
    w = tw + 11 + nw + 2 + uw
    bx = 62 - w // 2
    l.drawFilledRectangle(bx - 2, 9, w + 4, 12, ERASE)
    if heading:
        l.drawText(bx, 11, t, SMLSIZE)
        l.drawLine(bx + tw - 3, 10, bx + tw - 3, 18, 0x55, FORCE)
    delta(l, bx + tw + 4, 14, rel(s), 9)
    l.drawText(bx + tw + 10, 11, n, SMLSIZE)
    l.drawText(bx + tw + 10 + nw + 2, 12, u, TINSIZE)


def tapebar(l, s, y=55, box=True):
    """Heading tape on black, 1 px/deg: ticks every 10, letters at 90, 3/6/12... at 30;
    home as a house on the tape (clamped to the edge with an arrow when out of view)."""
    l.drawFilledRectangle(0, y, 128, 64 - y, ERASE)
    l.drawLine(0, y, 127, y, SOLID, FORCE)
    c = 62
    for d in range(-62, 66):
        hd = (s["hdg"] + d) % 360
        x = c + d
        if hd % 30 == 0 and abs(d) > (15 if box else 4) and 3 < x < 124:
            lab = "NESW"[hd // 90] if hd % 90 == 0 else "%d" % (hd // 10)
            l.drawText(x + 1, y + 3, lab, TINSIZE | CENTERED)
        elif hd % 10 == 0:
            l.drawLine(x, y + 1, x, y + 2, SOLID, FORCE)
    rd = rel(s)
    if abs(rd) <= 56:
        hx = c + rd
        l.drawFilledRectangle(hx - 3, y + 2, 7, 7, ERASE)
        house(l, hx - 2, y + 3)
    else:
        hx = 0 if rd < 0 else 117
        l.drawFilledRectangle(hx, y + 2, 11, 7, ERASE)
        if rd < 0:
            l.drawText(hx + 1, y + 3, "<", TINSIZE)
            house(l, hx + 5, y + 3)
        else:
            house(l, hx, y + 3)
            l.drawText(hx + 7, y + 3, ">", TINSIZE)
    if box:
        l.drawFilledRectangle(c - 10, y - 1, 21, 10, ERASE)
        l.drawRectangle(c - 10, y - 1, 21, 10, FORCE)
        l.drawText(c + 1, y + 1, "%03d" % s["hdg"], SMLSIZE | CENTERED)
    else:
        l.drawLine(c, y + 1, c, y + 5, SOLID, FORCE)


def base(s, win):
    l = LCD()
    strip(l, s)
    attitude(l, win, s["pitch"], s["roll"], K, REF, wing=16, ltop=20)
    vsi(l, 125, 9, win[3], s["vs"])
    return l


def r5a(s):
    """Full screen, speed then V / A / % down the left, altitude right."""
    l = base(s, FULL)
    top(l, s)
    column(l, 1, 26, [spd(s)] + power(s))
    column(l, 122, 26, [alt(s)], right=True)
    return l


def r5b(s):
    """Full screen, V / A under speed, throttle under altitude."""
    l = base(s, FULL)
    top(l, s)
    column(l, 1, 26, [spd(s)] + power(s, thr=False))
    column(l, 122, 26, [alt(s), ("%d" % s["thr"], "%", False)], right=True)
    return l


def r5c(s):
    """Heading tape at the bottom (heading box + home house), delta + distance on top."""
    l = base(s, BAR)
    top(l, s, heading=False)
    column(l, 1, 20, [spd(s)] + power(s))
    column(l, 122, 20, [alt(s)], right=True)
    tapebar(l, s)
    return l


def r5d(s):
    """Heading tape at the bottom, nothing on top: distance under the altitude."""
    l = base(s, BAR)
    column(l, 1, 20, [spd(s)] + power(s))
    n, u = km(s["dist"])
    column(l, 122, 20, [alt(s)], right=True)
    # home distance under altitude with the house glyph
    t = "%s %s" % (n, u)
    w = l.textWidth(t, SMLSIZE)
    x = 122 - w + 1
    l.drawFilledRectangle(x - 8, 31, w + 10, 9, ERASE)
    house(l, x - 7, 32)
    l.drawText(x, 32, t, SMLSIZE)
    tapebar(l, s)
    return l


def main():
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in
            (("R5a  full screen: V / A / % under the speed", r5a),
             ("R5b  full screen: V / A under the speed, throttle under the altitude", r5b),
             ("R5c  heading tape at the bottom with home, delta + distance on top", r5c),
             ("R5d  heading tape at the bottom, distance under the altitude, top clear", r5d))]
    sheet("flight round 5: P3 grown, power under the speed", rows,
          os.path.join(OUT, "layouts_r5.png"))
    print("written")


if __name__ == "__main__":
    main()
