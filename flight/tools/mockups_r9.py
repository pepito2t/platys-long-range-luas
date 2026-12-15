"""Flight screen sketches, round 9: variations on R7a (tape at the bottom, home box
above it, P3-size speed / altitude, A above V). Same information everywhere.
"""
import os

from mockups import (LCD, rel, strip, vsi, sheet, house, OUT, SMLSIZE, TINSIZE,
                     CENTERED, RIGHT, FORCE, ERASE, SOLID)  # noqa: F401
from mockups_r2 import attitude
from mockups_r3 import km, STATES, K, REF
from mockups_r4 import delta
from mockups_r5 import column
from mockups_r6 import homeline
from mockups_r7 import tape, chev

C = 62
TY = 54
WIN = (0, 9, 123, 53)


def spd(s):
    return ("%d" % s["spd"], "KMH", "std")


def alt(s):
    return km(s["alt"]) + ("std",)


def amp(s):
    return ("%.1f" % s["a"], "A", False)


def volt(s):
    return ("%.1f" % s["v"], "V", False)


def base(s, lbot=41, cskip=None):
    l = LCD()
    strip(l, s)
    attitude(l, WIN, s["pitch"], s["roll"], K, REF, wing=16, ltop=10, lbot=lbot,
             cskip=cskip)
    vsi(l, 125, 9, 63, s["vs"])
    return l


# ------------------------------------------------------------------ layouts
def r9a(s):
    """R7a as picked: speed + A + V left, altitude right, home box over the tape."""
    l = base(s)
    homeline(l, s, y=44)
    tape(l, s)
    column(l, 1, 28, [spd(s), amp(s), volt(s)])
    column(l, 122, 28, [alt(s)], right=True)
    return l


def r9b(s):
    """Balanced: speed + A left, altitude + V right."""
    l = base(s, lbot=34, cskip=(35, 45))
    homeline(l, s, y=44)
    tape(l, s)
    column(l, 1, 28, [spd(s), amp(s)])
    column(l, 122, 28, [alt(s), volt(s)], right=True)
    return l


def r9c(s):
    """Speed / altitude alone at mid edge; one line over the tape: A, home, V."""
    l = base(s, lbot=34, cskip=(41, 53))
    homeline(l, s, y=44)
    tape(l, s)
    column(l, 1, 28, [spd(s)])
    column(l, 122, 28, [alt(s)], right=True)
    column(l, 1, 44, [amp(s)])
    column(l, 122, 44, [volt(s)], right=True)
    return l


def tape_n(l, s, x0, x1):
    """Heading tape squeezed between x0 and x1 (lubber still at the centre)."""
    y = TY
    l.drawFilledRectangle(x0, y, x1 - x0 + 1, 64 - y, ERASE)
    l.drawLine(x0, y, x1, y, SOLID, FORCE)
    for d in range(x0 - C, x1 - C + 1):
        hd = (s["hdg"] + d) % 360
        x = C + d
        if hd % 30 == 0:
            if abs(d) > 5 and x0 + 2 < x < x1 - 2:
                lab = "NESW"[hd // 90] if hd % 90 == 0 else "%d" % (hd // 10)
                l.drawText(x + 1, y + 4, lab, TINSIZE | CENTERED)
            l.drawLine(x, y + 1, x, y + 1, SOLID, FORCE)
        elif hd % 10 == 0:
            l.drawLine(x, y + 1, x, y + 2, SOLID, FORCE)
    rd = rel(s)
    if x0 + 4 <= C + rd <= x1 - 4:
        hx = C + rd
        l.drawFilledRectangle(hx - 3, y + 2, 7, 7, ERASE)
        house(l, hx - 2, y + 4)
    elif rd < 0:
        l.drawFilledRectangle(x0, y + 2, 14, 8, ERASE)
        chev(l, x0 + 1, y + 4, -1)
        house(l, x0 + 5, y + 4)
    else:
        l.drawFilledRectangle(x1 - 13, y + 2, 14, 8, ERASE)
        house(l, x1 - 10, y + 4)
        chev(l, x1 - 3, y + 4, 1)
    l.drawLine(C, y, C, 63, SOLID, FORCE)
    l.drawLine(C - 1, y + 1, C + 1, y + 1, SOLID, FORCE)


def r9d(s):
    """Bottom bar: A | short tape | V. Speed / altitude alone, home box over the tape."""
    l = base(s)
    homeline(l, s, y=44)
    l.drawFilledRectangle(0, TY, 124, 64 - TY, ERASE)
    tape_n(l, s, 33, 91)
    a, v = amp(s), volt(s)
    l.drawText(1, TY + 3, a[0] + " " + a[1], SMLSIZE)
    l.drawText(122, TY + 3, v[0] + " " + v[1], SMLSIZE | RIGHT)
    column(l, 1, 28, [spd(s)])
    column(l, 122, 28, [alt(s)], right=True)
    return l


def pointer(l, x, y, num, unit, right=False):
    """P3-size readout whose black patch ends in a point aimed at the aircraft."""
    nw, uw = l.textWidth(num, 0), l.textWidth(unit, TINSIZE)
    w = nw + 2 + uw
    bx = x - w + 1 if right else x
    x0, x1, y0, y1 = bx - 1, bx + w + 1, y - 2, y + 8
    l.drawFilledRectangle(x0, y0, x1 - x0 + 1, y1 - y0 + 1, ERASE)
    cy = (y0 + y1) // 2
    for i in range(1, 6):
        xx = x1 + i if not right else x0 - i
        l.drawLine(xx, cy - (5 - i), xx, cy + (5 - i), SOLID, ERASE)
    l.drawText(bx, y, num, 0)
    l.drawText(bx + nw + 2, y + 2, unit, TINSIZE)


def r9e(s):
    """Glass-cockpit pointers: speed / altitude patches point at the aircraft."""
    l = base(s)
    homeline(l, s, y=44)
    tape(l, s)
    pointer(l, 1, 28, *spd(s)[:2])
    pointer(l, 122, 28, *alt(s)[:2], right=True)
    column(l, 1, 38, [amp(s), volt(s)])
    return l


def tape_home(l, s):
    """Tape whose house carries the distance: no home box over the horizon."""
    tape(l, s)
    y = TY
    n, u = km(s["dist"])
    txt = n + " " + u
    tw = l.textWidth(txt, SMLSIZE)
    rd = rel(s)
    w = 6 + tw + 1
    if abs(rd) <= 52:
        hx = C + rd                                   # house centre on the tape
        out = (hx - w + 3 >= 1) if rd < 0 else (hx + w - 3 <= 122)
        left = (rd < 0) == out                        # text left of the house?
        x0 = hx - w + 3 if left else hx - 3
        l.drawFilledRectangle(x0 - 1, y + 2, w + 2, 8, ERASE)
        house(l, hx - 2, y + 4)
        l.drawText(x0 if left else hx + 4, y + 3, txt, SMLSIZE)
    else:                                             # clamped at the edge
        if rd < 0:
            l.drawFilledRectangle(0, y + 2, w + 6, 8, ERASE)
            chev(l, 1, y + 4, -1)
            house(l, 5, y + 4)
            l.drawText(11, y + 3, txt, SMLSIZE)
        else:
            x0 = 122 - (w + 6)
            l.drawFilledRectangle(x0, y + 2, w + 7, 8, ERASE)
            l.drawText(x0 + 1, y + 3, txt, SMLSIZE)
            house(l, x0 + tw + 2, y + 4)
            chev(l, x0 + tw + 8, y + 4, 1)


def r9f(s):
    """No home box: the house on the tape carries the distance. Delta arrow dropped
    (the house's place on the tape already says where home is)."""
    l = base(s, lbot=51)
    tape_home(l, s)
    column(l, 1, 28, [spd(s), amp(s), volt(s)])
    column(l, 122, 28, [alt(s)], right=True)
    return l


def r9g(s):
    """Home box docked into the tape: the tape's top line steps up around it."""
    l = base(s)
    tape(l, s)
    n, u = km(s["dist"])
    nw, uw = l.textWidth(n, SMLSIZE), l.textWidth(u, TINSIZE)
    w = 11 + nw + 2 + uw
    bx = C - w // 2 + 1
    x0, x1, y0 = bx - 3, bx + w + 2, 42
    l.drawFilledRectangle(x0, y0, x1 - x0 + 1, TY - y0 + 1, ERASE)
    l.drawLine(x0, y0, x1, y0, SOLID, FORCE)
    l.drawLine(x0, y0, x0, TY, SOLID, FORCE)
    l.drawLine(x1, y0, x1, TY, SOLID, FORCE)
    delta(l, bx + 4, 48, rel(s), 9)
    l.drawText(bx + 10, 45, n, SMLSIZE)
    l.drawText(bx + 10 + nw + 2, 46, u, TINSIZE)
    l.drawLine(C, TY + 1, C, 63, SOLID, FORCE)        # lubber hangs from the box
    l.drawLine(C - 1, TY + 1, C + 1, TY + 1, SOLID, FORCE)
    column(l, 1, 28, [spd(s), amp(s), volt(s)])
    column(l, 122, 28, [alt(s)], right=True)
    return l


ROWS = (
    ("R9a  R7a as picked", r9a),
    ("R9b  balanced: speed + A left, altitude + V right", r9b),
    ("R9c  speed / altitude alone, A + home + V on one line over the tape", r9c),
    ("R9d  A + V moved into the bottom bar, shorter tape", r9d),
    ("R9e  speed / altitude patches pointing at the aircraft", r9e),
    ("R9f  no home box: distance rides on the house in the tape", r9f),
    ("R9g  home box docked into the tape, outlined by the tape's line", r9g),
)


def main():
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in ROWS]
    sheet("flight round 9: variations on R7a", rows, os.path.join(OUT, "layouts_r9.png"))
    print("written")


if __name__ == "__main__":
    main()
