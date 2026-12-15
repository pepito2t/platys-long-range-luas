"""Flight screen sketches, round 2: readability with solid ground.

Rules tried here:
- Solid ground (the eye reads it at a glance); pitch lines and labels are drawn black
  on the ground and lit on the sky, so nothing is ever lost against the fill.
- Text is never inverted (inverted stays "no telemetry"): any number that sits over
  the ground gets an opaque black box.
- Pitch lines every 15 deg, short; long and labelled (-30, 30...) every 30 deg only.
- Airbus aircraft symbol: two thick wings with a black outline, centre square.
- Cruise line option: the ground edge sits at a set cruise pitch (CRUISE = -30) instead of
  the true horizon, so a quad holding cruise sees half sky, half ground, like its uptilted
  camera. The true horizon stays visible as a black dashed line across the ground; the
  ladder is labelled in true pitch (centre of the screen = the quad's pitch).
"""
import math
import os

from mockups import (LCD, house, fdist, rel, strip, vsi, arrow, batrow, sheet, OUT,
                     INVERS, RIGHT, CENTERED, SMLSIZE, MIDSIZE, TINSIZE, FORCE, ERASE,
                     DOTTED, SOLID)  # noqa: F401

R = lambda v: int(round(v))  # noqa: E731


def attitude(l, win, p, r, k=0.5, ref=-30, wing=14, labels=True, ltop=None, lbot=None, cskip=None):
    x0, y0, x1, y1 = win
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    a = math.radians(r)
    ca, sa = math.cos(a), math.sin(a)

    def scr(u, v):
        return cx + u * ca + v * sa, cy - u * sa + v * ca

    v0 = (p - ref) * k                     # ground edge offset (+ = down), 0 = centre
    # ground: below the edge, one vertical line per column (a filled rect does the
    # part every column shares in the real script)
    for x in range(x0, x1 + 1):
        yh = -(x - cx - v0 * sa) * math.tan(a) + v0 * ca + cy
        yt = max(y0, int(math.ceil(yh)))
        if yt <= y1:
            l.drawLine(x, yt, x, y1, SOLID, FORCE)

    def ground(v):
        return v >= v0

    def seg(u1, u2, v, pat, ink):
        ax, ay = scr(u1, v)
        bx, by = scr(u2, v)
        l.drawLine(R(ax), R(ay), R(bx), R(by), pat, ink, clip=win)

    # true horizon, when the edge is a cruise line
    if ref != 0:
        v = p * k
        if abs(v) < (y1 - y0):
            seg(-120, 120, v, DOTTED, ERASE if ground(v) else FORCE)
    # ladder
    for th in range(-90, 91, 15):
        if th == ref or th == 0:
            continue
        v = (p - th) * k
        if abs(v) > (y1 - y0) / 2.0 + 2:
            continue
        if ltop is not None and min(scr(-9, v)[1], scr(9, v)[1]) < ltop:
            continue
        if lbot is not None and max(scr(-9, v)[1], scr(9, v)[1]) + 3 > lbot:
            continue
        g = ground(v)
        ink = ERASE if g else FORCE
        big = th % 30 == 0
        hw = 9 if big else 4
        seg(-hw, hw, v, SOLID, ink)
        if big and labels:
            t = "%d" % th
            lx, ly = scr(hw + 3, v)
            lx, ly = R(lx), R(ly) - 2
            tw = l.textWidth(t, TINSIZE)
            if x0 + 1 <= lx and lx + tw <= x1 and y0 + 1 <= ly and ly + 5 <= y1:
                l.drawFilledRectangle(lx - 1, ly - 1, tw + 2, 7, ERASE)
                l.drawText(lx, ly, t, TINSIZE)
    # label on the cruise line itself (right end)
    if ref != 0 and labels:
        t = "%d" % ref
        tw = l.textWidth(t, TINSIZE)
        lx, ly = scr((x1 - x0) / 2.0 - tw - 3, v0)
        lx, ly = R(lx), R(ly) - 7
        if x0 + 1 <= lx and lx + tw <= x1 and max(y0 + 1, ltop or 0) <= ly and ly + 5 <= y1 \
                and not (cskip and cskip[0] <= ly + 6 and ly - 1 <= cskip[1]):
            l.drawFilledRectangle(lx - 1, ly - 1, tw + 2, 7, ERASE)
            l.drawText(lx, ly, t, TINSIZE)
    # aircraft symbol (fixed, Airbus-ish): thick wings with stubs, black outline
    icx, icy = R(cx), R(cy)
    for sgn in (-1, 1):
        xa, xb = (icx - wing, icx - 5) if sgn < 0 else (icx + 5, icx + wing)
        l.drawFilledRectangle(xa - 1, icy - 2, xb - xa + 3, 4, ERASE)
        xs = xb if sgn < 0 else xa
        l.drawFilledRectangle(xs - 1, icy - 2, 3, 6, ERASE)
        l.drawFilledRectangle(xa, icy - 1, xb - xa + 1, 2, FORCE)
        l.drawLine(xs, icy + 1, xs, icy + 2, SOLID, FORCE)
    l.drawFilledRectangle(icx - 2, icy - 2, 5, 5, ERASE)
    l.drawFilledRectangle(icx - 1, icy - 1, 3, 3, FORCE)


def tape(l, x0, x1, y0, y1, val, step, ppu, unit, num, right=False):
    """Airbus-like column: unit on top, ticks that scroll with the value, boxed value."""
    cy = (y0 + y1) // 2
    tw = l.textWidth(unit, TINSIZE)
    l.drawText(x1 - tw + 1 if right else x0, y0 + 1, unit, TINSIZE)
    base = int(val // step) * step
    for m in range(base - 6 * step, base + 7 * step, step):
        y = R(cy - (m - val) * ppu)
        if y0 + 8 <= y <= y1:
            if right:
                l.drawLine(x0, y, x0 + 2, y, SOLID, FORCE)
            else:
                l.drawLine(x1 - 2, y, x1, y, SOLID, FORCE)
    h = 13
    by = cy - h // 2
    l.drawFilledRectangle(x0, by, x1 - x0 + 1, h, ERASE)
    l.drawRectangle(x0, by, x1 - x0 + 1, h, FORCE)
    if right:
        l.drawText(x1 - 1, by + 2, num, MIDSIZE | RIGHT)
    else:
        l.drawText(x1 - 1, by + 2, num, MIDSIZE | RIGHT)


def hdgtape(l, y, s, x0=0, x1=127):
    c = (x0 + x1) // 2
    for d in range(-(c - x0), x1 - c + 1):
        hd = (s["hdg"] + d) % 360
        x = c + d
        if hd % 10 == 0:
            l.drawLine(x, y, x, y + (2 if hd % 30 else 3), SOLID, FORCE)
        if hd % 90 == 0 and abs(d) > 14:
            l.drawText(x, y + 4, "NESW"[hd // 90], TINSIZE | CENTERED)
    rd = rel(s)
    span = min(c - x0, x1 - c) - 4
    if abs(rd) <= span:
        hx = c + rd
        if abs(rd) > 13:
            l.drawFilledRectangle(hx - 3, y + 3, 7, 6, ERASE)
            house(l, hx - 2, y + 4)
        l.drawLine(hx, y, hx, y + 3, SOLID, FORCE)
    else:
        hx = x0 if rd < 0 else x1 - 8
        l.drawFilledRectangle(hx, y + 3, 9, 6, ERASE)
        if rd < 0:
            l.drawText(hx, y + 4, "<", TINSIZE)
            house(l, hx + 4, y + 4)
        else:
            house(l, hx, y + 4)
            l.drawText(hx + 6, y + 4, ">", TINSIZE)
    l.drawFilledRectangle(c - 11, y - 1, 23, 9, ERASE)
    l.drawRectangle(c - 11, y - 1, 23, 9, FORCE)
    l.drawText(c, y + 1, "%03d" % s["hdg"], SMLSIZE | CENTERED)


# ------------------------------------------------------------------ layouts
def lay_a(s, k=0.5, ref=-30):
    """A2, Airbus PFD: opaque speed / altitude tapes, attitude between them, VSI on
    the edge, heading tape with home, one line of numbers."""
    l = LCD()
    strip(l, s)
    attitude(l, (27, 9, 99, 46), s["pitch"], s["roll"], k, ref, wing=14)
    tape(l, 0, 25, 9, 46, s["spd"], 10, 0.8, "KMH", "%d" % s["spd"])
    tape(l, 101, 123, 9, 46, s["alt"], 10, 0.8, "M", "%d" % s["alt"], right=True)
    vsi(l, 125, 9, 46, s["vs"])
    hdgtape(l, 48, s)
    batrow(l, 58, s)
    return l


def lay_b(s, k=0.5, ref=-30):
    """B2, PFD + ND: attitude left with speed / altitude in black boxes at its foot,
    heading-up rose right with the home needle and the distance in the middle."""
    l = LCD()
    strip(l, s)
    win = (0, 9, 62, 55)
    attitude(l, win, s["pitch"], s["roll"], k, ref, wing=11)
    for x, val, unit, rt in ((0, s["spd"], "KMH", False), (40, s["alt"], "M", True)):
        w, h, y = 23, 13, 43
        l.drawFilledRectangle(x, y, w, h, ERASE)
        l.drawRectangle(x, y, w, h, FORCE)
        l.drawText(x + w - 2, y + 2, "%d" % val, MIDSIZE | RIGHT)
        uw = l.textWidth(unit, TINSIZE)
        l.drawFilledRectangle(x + (w - uw - 2 if rt else 0), y - 7, uw + 2, 7, ERASE)
        l.drawText(x + (w - uw - 1 if rt else 1), y - 6, unit, TINSIZE)
    vsi(l, 64, 9, 55, s["vs"])
    cx, cy, r = 97, 32, 20
    for d in range(0, 360, 30):
        aa = math.radians(d - s["hdg"])
        l._pt(R(cx + math.sin(aa) * r), R(cy - math.cos(aa) * r), FORCE)
        if d % 90 == 0:
            tx, ty = cx + math.sin(aa) * (r - 5), cy - math.cos(aa) * (r - 5)
            l.drawText(R(tx) - 1, R(ty) - 2, "NESW"[d // 90], TINSIZE)
    l.drawLine(cx, cy - r - 3, cx, cy - r + 1, SOLID, FORCE)
    aa = math.radians(rel(s))
    for t in range(9, r - 3):
        for o in (0, 1):
            l._pt(R(cx + math.sin(aa) * t + o * math.cos(aa)), R(cy - math.cos(aa) * t + o * math.sin(aa)), FORCE)
    hx, hy = R(cx + math.sin(aa) * r), R(cy - math.cos(aa) * r)
    l.drawFilledRectangle(hx - 3, hy - 3, 7, 7, ERASE)
    house(l, hx - 2, hy - 2)
    d = fdist(s["dist"]).split()
    l.drawFilledRectangle(cx - 10, cy - 4, 21, 9, ERASE)
    l.drawText(cx + 1, cy - 4, d[0], SMLSIZE | CENTERED)
    l.drawText(cx + 1, cy + 3, d[1].upper(), TINSIZE | CENTERED)
    l.drawText(cx + 1, 57, "%03d" % s["hdg"], SMLSIZE | CENTERED)
    l.drawText(0, 58, "%.1f V" % s["v"], SMLSIZE)
    l.drawText(62, 58, "%.1f A" % s["a"], SMLSIZE | RIGHT)
    return l


def lay_c(s, k=0.5, ref=-30):
    """C2, OSD: full-width attitude, black boxes for speed / altitude / heading / home."""
    l = LCD()
    strip(l, s)
    win = (0, 9, 123, 55)
    attitude(l, win, s["pitch"], s["roll"], k, ref, wing=16)
    for x, val, unit, rt in ((0, s["spd"], "KMH", False), (99, s["alt"], "M", True)):
        w, h, y = 25, 13, 25
        l.drawFilledRectangle(x, y, w, h, ERASE)
        l.drawRectangle(x, y, w, h, FORCE)
        l.drawText(x + w - 2, y + 2, "%d" % val, MIDSIZE | RIGHT)
        uw = l.textWidth(unit, TINSIZE)
        ux = x + (w - uw - 2 if rt else 0)
        l.drawFilledRectangle(ux, y + h, uw + 2, 7, ERASE)
        l.drawText(ux + 1, y + h + 1, unit, TINSIZE)
    vsi(l, 125, 9, 55, s["vs"])
    l.drawFilledRectangle(50, 9, 24, 9, ERASE)
    l.drawRectangle(50, 9, 24, 9, FORCE)
    l.drawText(62, 11, "%03d" % s["hdg"], SMLSIZE | CENTERED)
    t = fdist(s["dist"])
    tw = l.textWidth(t, SMLSIZE)
    w = 15 + tw + 3
    bx = 62 - w // 2
    l.drawFilledRectangle(bx, 42, w, 14, ERASE)
    l.drawRectangle(bx, 42, w, 14, FORCE)
    arrow(l, bx + 7, 49, rel(s), 5)
    l.drawText(bx + 15, 46, t, SMLSIZE)
    batrow(l, 58, s, 4, 123, with_home=False)
    return l


BASE = dict(live=True, age=0, lq=100, spd=68, alt=52, vs=-0.8, hdg=324, home=141, dist=1240,
            v=15.2, a=24.6, thr=58)
STATES = [
    ("Hover, level", dict(BASE, pitch=0, roll=0, spd=0, vs=0.0, a=9.8, thr=38)),
    ("Cruise -35, bank 10", dict(BASE, pitch=-35, roll=10)),
    ("Coming home -28, bank -22", dict(BASE, pitch=-28, roll=-22, hdg=152, home=131, dist=620,
                                       spd=74, alt=61, vs=1.6, a=21.3, thr=52)),
    ("LOST 12s, frozen -55 / 25", dict(BASE, live=False, age=12, lq=0, pitch=-55, roll=25,
                                       spd=96, alt=38, vs=-3.5, hdg=331, home=146, dist=1480,
                                       a=31.0, thr=71)),
]


def main():
    rows = [(name, [(fn(s), cap) for cap, s in STATES]) for name, fn in
            (("A2  Airbus PFD: tapes left/right, heading tape + home", lay_a),
             ("B2  PFD + ND: compass rose with home needle", lay_b),
             ("C2  OSD: full-width attitude", lay_c))]
    sheet("flight round 2: solid ground, cruise line at -30 deg, 0.5 px/deg", rows,
          os.path.join(OUT, "layouts_r2.png"))
    att = [("Hover", 0, 0), ("-20", -20, 0), ("Cruise -35, bank 10", -35, 10), ("-55, bank 25", -55, 25)]
    scales = [("1  True horizon, 0.5 px/deg", 0.5, 0),
              ("2  Cruise line -30, 0.5 px/deg (true horizon = dashed line)", 0.5, -30),
              ("3  Cruise line -30, 0.8 px/deg (finer, hover off screen)", 0.8, -30)]
    rows = [(lab, [(lay_a(dict(BASE, pitch=p, roll=r), k, ref), n) for n, p, r in att])
            for lab, k, ref in scales]
    sheet("flight round 2: pitch scales, solid ground (layout A2)", rows,
          os.path.join(OUT, "pitch_r2.png"))
    print("written")


if __name__ == "__main__":
    main()
