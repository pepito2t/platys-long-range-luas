"""Flight screen sketches, round 7: R6a with the heading tape at the bottom.

R7a: delta + distance right above the tape. R7b: delta + distance stays at the top,
under the status bar.
"""
import os

from mockups import (LCD, rel, strip, vsi, sheet, house, OUT, CENTERED, SMLSIZE,
                     TINSIZE, FORCE, ERASE, SOLID)  # noqa: F401
from mockups_r2 import attitude
from mockups_r3 import STATES, K, REF
from mockups_r5 import column, spd, alt, power
from mockups_r6 import homeline

C = 62
TY = 54         # tape top (base line); band 54..63


def chev(l, x, y, d):
    """3x5 chevron (the TIN font has no < >): d -1 points left, +1 right."""
    for j, i in enumerate((2, 1, 0, 1, 2)):
        l._pt(x + (i if d < 0 else 2 - i), y + j, FORCE)


def tape(l, s, ppd=1.0):
    """Black band y 54..63: base line on top, ticks hanging from it every 10 deg,
    N/E/S/W and 3 6 12 .. every 30 under, lubber at the centre, home house."""
    y = TY
    l.drawFilledRectangle(0, y, 124, 64 - y, ERASE)
    l.drawLine(0, y, 123, y, SOLID, FORCE)
    span = int(62 / ppd) + 1
    for d in range(-span, span + 1):
        hd = (s["hdg"] + d) % 360
        x = C + int(round(d * ppd))
        if not 0 <= x <= 123:
            continue
        if hd % 30 == 0:
            if abs(x - C) > 5 and 2 < x < 121:
                lab = "NESW"[hd // 90] if hd % 90 == 0 else "%d" % (hd // 10)
                l.drawText(x + 1, y + 4, lab, TINSIZE | CENTERED)
            l.drawLine(x, y + 1, x, y + 1, SOLID, FORCE)
        elif hd % 10 == 0:
            l.drawLine(x, y + 1, x, y + 2, SOLID, FORCE)
    rd = rel(s)
    lim = int(55 / ppd)
    if abs(rd) <= lim:
        hx = C + int(round(rd * ppd))
        l.drawFilledRectangle(hx - 3, y + 2, 7, 7, ERASE)
        house(l, hx - 2, y + 4)
    else:
        hx = 0 if rd < 0 else 113
        l.drawFilledRectangle(hx, y + 2, 11, 8, ERASE)
        if rd < 0:
            chev(l, hx + 1, y + 4, -1)
            house(l, hx + 5, y + 4)
        else:
            house(l, hx, y + 4)
            chev(l, hx + 7, y + 4, 1)
    # lubber: down from the base line, with a 3 px cap on it
    l.drawLine(C, y, C, 63, SOLID, FORCE)
    l.drawLine(C - 1, y + 1, C + 1, y + 1, SOLID, FORCE)


def r7a(s, size=True):
    """Tape at the bottom, delta + distance just above it."""
    win = (0, 9, 123, 53)
    l = LCD()
    strip(l, s)
    attitude(l, win, s["pitch"], s["roll"], K, REF, wing=16, ltop=10, lbot=41)
    vsi(l, 125, 9, 63, s["vs"])
    homeline(l, s, y=44)
    tape(l, s)
    column(l, 1, 28 if size == "std" else 22, [spd(s)[:2] + (size,)] + power(s, thr=False))
    column(l, 122, 28 if size == "std" else 22, [alt(s)[:2] + (size,)], right=True)
    return l


def r7b(s, size=True):
    """Tape at the bottom, delta + distance at the top under the status bar."""
    win = (0, 9, 123, 53)
    l = LCD()
    strip(l, s)
    attitude(l, win, s["pitch"], s["roll"], K, REF, wing=16, ltop=21)
    vsi(l, 125, 9, 63, s["vs"])
    homeline(l, s, y=11)
    tape(l, s)
    column(l, 1, 28 if size == "std" else 24, [spd(s)[:2] + (size,)] + power(s, thr=False))
    column(l, 122, 28 if size == "std" else 24, [alt(s)[:2] + (size,)], right=True)
    return l


def std(fn):
    """Same layout, speed / altitude at P3 size (STD number + TIN unit)."""
    return lambda s: fn(s, size="std")


def r6a(s):
    from mockups_r6 import lay
    return lay(s)


def main():
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in
            (("R7a  tape at the bottom, delta + distance just above it", r7a),
             ("R7a  speed / altitude at P3 size", std(r7a)),
             ("R7b  tape at the bottom, delta + distance at the top", r7b),
             ("R7b  speed / altitude at P3 size", std(r7b)))]
    sheet("flight round 7: heading tape at the bottom, speed / altitude size", rows,
          os.path.join(OUT, "layouts_r7b.png"))
    print("written")


if __name__ == "__main__":
    main()
