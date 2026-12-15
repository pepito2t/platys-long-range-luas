"""Flight screen sketches, round 8: R7a (tape at the bottom, home above it), P3-size
speed / altitude, amps above volts.

The home arrow + distance lose their black box: where they sit on the ground they are
cut into it, black on white (INVERS text, ERASE arrow over a white patch that melts into
the ground). Over sky they stay white on black, so a white box never shows up in the sky
and can't be mistaken for the LOST flag. One choice per frame, from which of the two
covers most of the readout's rectangle.
"""
import os

from mockups import (LCD, rel, strip, vsi, sheet, OUT, SMLSIZE, TINSIZE, INVERS, FORCE,
                     ERASE)  # noqa: F401
from mockups_r2 import attitude
from mockups_r3 import km, STATES, K, REF
from mockups_r4 import sprite
from mockups_r7 import tape

C = 62
WIN = (0, 9, 123, 53)


def on_ground(l, x, y, w, h):
    lit = sum(l.buf[j][i] for j in range(max(y, 0), min(y + h, 64))
              for i in range(max(x, 0), min(x + w, 128)))
    return lit * 2 > w * h


def home(l, s, y=44, cut=True):
    n, u = km(s["dist"])
    nw, uw = l.textWidth(n, SMLSIZE), l.textWidth(u, TINSIZE)
    w = 11 + nw + 2 + uw
    bx = C - w // 2 + 1
    rx, ry, rw, rh = bx - 2, y - 2, w + 4, 12
    g = cut and on_ground(l, rx, ry, rw, rh)
    l.drawFilledRectangle(rx, ry, rw, rh, FORCE if g else ERASE)
    for px, py in sprite(rel(s), 9, "delta"):
        l._pt(bx + 4 + px, y + 3 + py, ERASE if g else FORCE)
    inv = INVERS if g else 0
    l.drawText(bx + 10, y, n, SMLSIZE | inv)
    l.drawText(bx + 10 + nw + 2, y + 1, u, TINSIZE | inv)


def column(l, x, y, lines, right=False, cut=False):
    """lines: (num, unit, big). big: STD number + TIN unit, else SML + SML."""
    for num, unit, big in lines:
        nf, uf, h, step, gap = (0, TINSIZE, 7, 10, 2) if big else (SMLSIZE, SMLSIZE, 6, 8, 3)
        nw, uw = l.textWidth(num, nf), l.textWidth(unit, uf)
        w = nw + gap + uw
        bx = x - w + 1 if right else x
        rx, ry, rw, rh = bx - 1, y - 2, w + 3, (h + 4 if big else h + 2)
        g = cut and on_ground(l, rx, ry, rw, rh)
        l.drawFilledRectangle(rx, ry, rw, rh, FORCE if g else ERASE)
        inv = INVERS if g else 0
        l.drawText(bx, y, num, nf | inv)
        l.drawText(bx + nw + gap, y + h - 5 if big else y, unit, uf | inv)
        y += step


def lay(s, cut_home=True, cut_all=False):
    l = LCD()
    strip(l, s)
    attitude(l, WIN, s["pitch"], s["roll"], K, REF, wing=16, ltop=10, lbot=41)
    vsi(l, 125, 9, 63, s["vs"])
    n, u = km(s["alt"])
    column(l, 1, 28, [("%d" % s["spd"], "KMH", True), ("%.1f" % s["a"], "A", False),
                      ("%.1f" % s["v"], "V", False)], cut=cut_all)
    column(l, 122, 28, [(n, u, True)], right=True, cut=cut_all)
    home(l, s, cut=cut_home)
    tape(l, s)
    return l


def main():
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in
            (("R7a  as last round (black box), A above V", lambda s: lay(s, False)),
             ("R8a  home arrow + distance cut into the ground, black on white", lambda s: lay(s)),
             ("R8b  same treatment for speed / altitude / A / V",
              lambda s: lay(s, True, True)))]
    sheet("flight round 8: R7a, home readout without the box", rows,
          os.path.join(OUT, "layouts_r8.png"))
    print("written")


if __name__ == "__main__":
    main()
