"""Flight screen sketches, round 6.

Heading tape at the top under the status bar (no heading number, lubber line at the
centre), delta + home distance centred right under it, V / A under the speed, no
throttle, attitude to the bottom of the screen.
"""
import os

from mockups import (LCD, rel, strip, vsi, sheet, house, OUT, CENTERED, SMLSIZE,
                     TINSIZE, FORCE, ERASE, SOLID)  # noqa: F401
from mockups_r2 import attitude
from mockups_r3 import km, STATES, K, REF
from mockups_r4 import delta
from mockups_r5 import column, spd, alt, power

TY = 9          # tape top
WIN = (0, 19, 123, 63)
C = 62


def tape(l, s, home=True, ppd=1.0):
    """Black band y 9..18: letters / 3 6 12 .. every 30 deg, ticks every 10 rising from
    the base line, lubber line at the centre, home house on the tape."""
    y = TY
    l.drawFilledRectangle(0, y, 124, 10, ERASE)
    l.drawLine(0, y + 9, 123, y + 9, SOLID, FORCE)
    span = int(62 / ppd) + 1
    for d in range(-span, span + 1):
        hd = (s["hdg"] + d) % 360
        x = C + int(round(d * ppd))
        if not 0 <= x <= 123:
            continue
        if hd % 30 == 0:
            if abs(x - C) > 5 and 2 < x < 121:
                lab = "NESW"[hd // 90] if hd % 90 == 0 else "%d" % (hd // 10)
                l.drawText(x + 1, y + 2, lab, TINSIZE | CENTERED)
            l.drawLine(x, y + 8, x, y + 8, SOLID, FORCE)
        elif hd % 10 == 0:
            l.drawLine(x, y + 7, x, y + 8, SOLID, FORCE)
    if home:
        rd = rel(s)
        lim = int(55 / ppd)
        if abs(rd) <= lim:
            hx = C + int(round(rd * ppd))
            l.drawFilledRectangle(hx - 3, y + 1, 7, 7, ERASE)
            house(l, hx - 2, y + 2)
        else:
            hx = 0 if rd < 0 else 113
            l.drawFilledRectangle(hx, y + 1, 11, 7, ERASE)
            if rd < 0:
                l.drawText(hx + 1, y + 2, "<", TINSIZE)
                house(l, hx + 5, y + 2)
            else:
                house(l, hx, y + 2)
                l.drawText(hx + 7, y + 2, ">", TINSIZE)
    # lubber: 3 px wide pointer down into the base line
    l.drawLine(C, y, C, y + 9, SOLID, FORCE)
    l.drawLine(C - 1, y + 8, C + 1, y + 8, SOLID, FORCE)


def homeline(l, s, y=21):
    n, u = km(s["dist"])
    nw, uw = l.textWidth(n, SMLSIZE), l.textWidth(u, TINSIZE)
    w = 11 + nw + 2 + uw
    bx = C - w // 2 + 1
    l.drawFilledRectangle(bx - 2, y - 2, w + 4, 12, ERASE)
    delta(l, bx + 4, y + 3, rel(s), 9)
    l.drawText(bx + 10, y, n, SMLSIZE)
    l.drawText(bx + 10 + nw + 2, y + 1, u, TINSIZE)


def lay(s, home=True, ppd=1.0):
    l = LCD()
    strip(l, s)
    attitude(l, WIN, s["pitch"], s["roll"], K, REF, wing=16, ltop=31)
    vsi(l, 125, WIN[1], WIN[3], s["vs"])
    tape(l, s, home, ppd)
    homeline(l, s)
    column(l, 1, 33, [spd(s)] + power(s, thr=False))
    column(l, 122, 33, [alt(s)], right=True)
    return l


def main():
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in
            (("R6a  tape 1 px/deg with home house, delta + distance under it", lambda s: lay(s)),
             ("R6b  same, no house on the tape (the delta alone gives home)",
              lambda s: lay(s, home=False)),
             ("R6c  tape 1.5 px/deg (+-40 deg shown) with home house",
              lambda s: lay(s, ppd=1.5)))]
    sheet("flight round 6: heading tape on top, delta + distance under it", rows,
          os.path.join(OUT, "layouts_r6.png"))
    print("written")


if __name__ == "__main__":
    main()
