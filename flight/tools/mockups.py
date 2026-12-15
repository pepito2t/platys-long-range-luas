"""Flight screen sketches, round 1: three layouts x three states, and four pitch scales.

Drawn with recovr/tools/edgetx_lcd.py (EdgeTX's own fonts, pixel-exact). Diagonal
lines are plain Bresenham here, as the radio's lcd.drawLine does them.
Top strip is preflt's: flag (LIVE plain, LOST/NO DATA inverted), 24 h clock, LQ.
Inverted is kept for lost telemetry only: value boxes are outlined, not inverted.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "recovr", "tools"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
import edgetx_lcd as E  # noqa: E402
from edgetx_lcd import INVERS, RIGHT, CENTERED, SMLSIZE, MIDSIZE, TINSIZE, FORCE, ERASE, DOTTED, SOLID  # noqa: E402

OUT = os.path.join(HERE, "..", "previews")


class LCD(E.LCD):
    def drawLine(self, x1, y1, x2, y2, pattern=SOLID, flags=0, clip=None):
        if x1 == x2 or y1 == y2:
            if clip is None:
                return super().drawLine(x1, y1, x2, y2, pattern, flags)
        self.calls += 1
        dx, dy = abs(x2 - x1), -abs(y2 - y1)
        sx, sy = (1 if x1 < x2 else -1), (1 if y1 < y2 else -1)
        err, x, y, i = dx + dy, x1, y1, 0
        while True:
            if (pattern == SOLID or i % 2 == 0) and (clip is None or (clip[0] <= x <= clip[2] and clip[1] <= y <= clip[3])):
                self._pt(x, y, flags)
            i += 1
            if x == x2 and y == y2:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy


# ------------------------------------------------------------------ states
BASE = dict(live=True, age=0, lq=100, spd=68, alt=52, vs=-0.8, hdg=324, home=141, dist=1240,
            v=15.2, a=24.6, thr=58, pitch=-35, roll=10)
STATES = [
    dict(BASE, name="Cruise out, home behind"),
    dict(BASE, name="Coming home, banking left", hdg=152, home=131, dist=620, roll=-22, pitch=-28,
         spd=74, alt=61, vs=1.6, a=21.3, thr=52),
    dict(BASE, name="Link lost 12 s ago (frozen)", live=False, age=12, lq=0, pitch=-40, roll=18,
         spd=81, alt=38, vs=-3.5, hdg=331, home=146, dist=1480),
]
ATTS = [("Hover", 0, 0), ("Cruise -35 deg", -35, 10), ("Hard -60 deg, bank 30", -60, 30)]


def fage(s):
    if s < 60:
        return "%ds" % s
    if s < 600:
        return "%dm%02ds" % (s // 60, s % 60)
    return "%dm" % (s // 60)


def strip(l, s):
    if s["live"]:
        l.drawText(0, 1, "LIVE", SMLSIZE)
    else:
        l.drawText(1, 1, "LOST " + fage(s["age"]), SMLSIZE | INVERS)
    l.drawText(53, 1, "16:24", SMLSIZE)
    l.drawText(127, 1, "LQ %d" % s["lq"], RIGHT | SMLSIZE)


def house(l, x, y):
    """5x5 home glyph, top-left at x,y."""
    for dx, dy in ((2, 0), (1, 1), (2, 1), (3, 1)):
        l._pt(x + dx, y + dy, FORCE)
    for dx in range(5):
        l._pt(x + dx, y + 2, FORCE)
    for dx in (1, 3):
        l._pt(x + dx, y + 3, FORCE)
        l._pt(x + dx, y + 4, FORCE)
    l._pt(x + 2, y + 4, FORCE)


def fdist(m):
    if m < 1000:
        return "%d m" % m
    return "%.2f km" % (m / 1000)


def rel(s):
    return (s["home"] - s["hdg"] + 540) % 360 - 180      # -180..180, + = to the right


# ------------------------------------------------------------------ attitude
PITCH = dict(
    inav=dict(k=1.5, ref=0, fill="solid", step=10, rung=None),
    comp=dict(k=0.4, ref=0, fill="dots", step=15, rung=None),
    cam=dict(k=0.6, ref=-30, fill="dots", step=10, rung=None),
    bug=dict(k=0.4, ref=0, fill="dots", step=15, rung=-30),
)


def attitude(l, win, p, r, mode="comp", wing=16):
    """win = (x0, y0, x1, y1). Horizon + ground + pitch ladder + aircraft symbol."""
    m = PITCH[mode]
    x0, y0, x1, y1 = win
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    a = math.radians(r)
    ca, sa = math.cos(a), math.sin(a)
    k = m["k"]

    def to_screen(u, v):
        return cx + u * ca + v * sa, cy - u * sa + v * ca

    v0 = (p - m["ref"]) * k                       # horizon offset (nose down: up)
    # ground: one vertical line per column (solid) or every 2nd column, dotted
    for x in range(x0, x1 + 1):
        if m["fill"] == "dots" and x % 3:
            continue
        xr = x - cx
        yh = -(xr - v0 * sa) * math.tan(a) + v0 * ca + cy
        yt = max(y0, int(math.ceil(yh)) + 1)
        if yt <= y1:
            l.drawLine(x, yt, x, y1, SOLID if m["fill"] == "solid" else DOTTED, FORCE)
    # horizon line, full width
    L = 200
    ax, ay = to_screen(-L, v0)
    bx, by = to_screen(L, v0)
    l.drawLine(int(round(ax)), int(round(ay)), int(round(bx)), int(round(by)), SOLID, FORCE, clip=win)
    # ladder
    ink = ERASE if m["fill"] == "solid" else FORCE
    for th in range(-90, 91, m["step"]):
        if th == 0:
            continue
        v = (p - m["ref"] - th) * k
        if abs(v) > (y1 - y0):
            continue
        hw = 9 if th % (2 * m["step"]) == 0 else 5
        ax, ay = to_screen(-hw, v)
        bx, by = to_screen(hw, v)
        pat = SOLID if th > 0 else DOTTED
        l.drawLine(int(round(ax)), int(round(ay)), int(round(bx)), int(round(by)), pat, ink, clip=win)
        if hw == 9:
            lx, ly = to_screen(hw + 4, v)
            lx, ly = int(round(lx)), int(round(ly)) - 2
            if x0 <= lx and lx + 8 <= x1 and y0 <= ly and ly + 5 <= y1:
                l.drawFilledRectangle(lx - 1, ly - 1, 9, 7, ERASE)
                l.drawText(lx, ly, "%d" % abs(th), TINSIZE)
    if m["rung"] is not None:                    # cruise target: bracketed rung
        v = (p - m["ref"] - m["rung"]) * k
        if abs(v) <= (y1 - y0) / 2.0:
            for sgn in (-1, 1):
                ax, ay = to_screen(sgn * (wing + 3), v)
                bx, by = to_screen(sgn * (wing + 8), v)
                for o in (-1, 0, 1):
                    l.drawLine(int(round(ax)), int(round(ay)) + o, int(round(bx)), int(round(by)) + o, SOLID, ERASE, clip=win)
                l.drawLine(int(round(ax)), int(round(ay)), int(round(bx)), int(round(by)), SOLID, FORCE, clip=win)
                l.drawLine(int(round(ax)), int(round(ay)) - 2, int(round(ax)), int(round(ay)) + 2, SOLID, FORCE, clip=win)
    # aircraft symbol (fixed): Airbus-style wings + centre dot, with a dark halo
    icx, icy = int(cx), int(cy)
    for dx0, dx1 in ((-wing, -6), (6, wing)):
        l.drawFilledRectangle(icx + dx0 - 1, icy - 1, dx1 - dx0 + 3, 4, ERASE)
        l.drawLine(icx + dx0, icy, icx + dx1, icy, SOLID, FORCE)
        l.drawLine(icx + dx0, icy + 1, icx + dx1, icy + 1, SOLID, FORCE)
    l.drawFilledRectangle(icx - 2, icy - 1, 5, 4, ERASE)
    l.drawFilledRectangle(icx - 1, icy, 3, 2, FORCE)
    if mode == "cam":                            # the reference the horizon is measured from
        l.drawFilledRectangle(x0, y0, 22, 7, ERASE)
        l.drawText(x0 + 1, y0 + 1, "CAM %d" % abs(m["ref"]), TINSIZE)


def vbox(l, x, y, w, s, unit, ux, right=False):
    """Outlined value box over the horizon, unit underneath on a cleared strip."""
    h = 14
    l.drawFilledRectangle(x - 1, y - 1, w + 2, h + 2, ERASE)
    l.drawRectangle(x, y, w, h, FORCE)
    if right:
        l.drawText(x + w - 2, y + 2, s, MIDSIZE | RIGHT)
    else:
        l.drawText(x + 2, y + 2, s, MIDSIZE)
    uw = 4 * len(unit) + 1
    uxx = x + w - uw if right else x
    l.drawFilledRectangle(uxx, y + h, uw, 7, ERASE)
    l.drawText(uxx + 1, y + h + 1, unit, TINSIZE)


def vsi(l, x, y0, y1, vs, full=5.0):
    """3 px bar on the edge: grows up (climb) or down (sink) from the middle."""
    l.drawFilledRectangle(x, y0, 3, y1 - y0 + 1, ERASE)
    l.drawLine(x + 1, y0, x + 1, y1, DOTTED, FORCE)
    c = (y0 + y1) // 2
    l.drawLine(x, c, x + 2, c, SOLID, FORCE)
    n = int(round(min(1.0, abs(vs) / full) * ((y1 - y0) // 2)))
    if n:
        if vs > 0:
            l.drawFilledRectangle(x, c - n, 3, n, FORCE)
        else:
            l.drawFilledRectangle(x, c + 1, 3, n, FORCE)


def arrow(l, cx, cy, ang, ln=6):
    a = math.radians(ang)
    dx, dy = math.sin(a), -math.cos(a)
    tx, ty = cx + dx * ln, cy + dy * ln
    bx, by = cx - dx * ln, cy - dy * ln
    R = lambda v: int(round(v))  # noqa: E731
    l.drawLine(R(bx), R(by), R(tx), R(ty), SOLID, FORCE)
    for side in (-1, 1):
        h = a + math.pi + side * 0.55
        l.drawLine(R(tx), R(ty), R(tx + math.sin(h) * 5), R(ty - math.cos(h) * 5), SOLID, FORCE)


def batrow(l, y, s, x0=0, x1=127, with_home=True, thr=True):
    items = []
    if with_home:
        items.append(("H", fdist(s["dist"])))
    items += [(None, "%.1f V" % s["v"]), (None, "%.1f A" % s["a"])]
    if thr:
        items.append((None, "%d %%" % s["thr"]))
    ws = [l.textWidth(t, SMLSIZE) + (7 if h else 0) for h, t in items]
    gap = (x1 - x0 + 1 - sum(ws)) / (len(items) - 1)
    x = x0
    for (h, t), w in zip(items, ws):
        xi = int(round(x))
        if h:
            house(l, xi, y)
            l.drawText(xi + 7, y, t, SMLSIZE)
        else:
            l.drawText(xi, y, t, SMLSIZE)
        x += w + gap


# ------------------------------------------------------------------ layouts
def lay_a(s, mode="comp"):
    """A, tapes: full-width horizon, speed/alt boxes, VSI on the edge, heading tape
    with the home marker, one line of numbers."""
    l = LCD()
    strip(l, s)
    win = (0, 9, 127, 45)
    attitude(l, win, s["pitch"], s["roll"], mode)
    vbox(l, 0, 17, 26, "%d" % s["spd"], "KMH", 0)
    vbox(l, 98, 17, 26, "%d" % s["alt"], "M", 0, right=True)
    vsi(l, 125, 9, 45, s["vs"])
    # heading tape, 1 px per degree, home marker
    ty = 47
    l.drawLine(0, ty, 127, ty, SOLID, FORCE)
    for d in range(-70, 71):
        hd = (s["hdg"] + d) % 360
        x = 64 + d
        if not 0 <= x <= 127:
            continue
        if hd % 10 == 0:
            l.drawLine(x, ty + 1, x, ty + 2 if hd % 30 else ty + 3, SOLID, FORCE)
        if hd % 45 == 0 and abs(d) > 14:
            t = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][hd // 45]
            l.drawText(x, ty + 4, t, TINSIZE | CENTERED)
    rd = rel(s)
    if abs(rd) <= 58:
        house(l, 64 + rd - 2, ty + 4)
        l.drawLine(64 + rd, ty + 1, 64 + rd, ty + 3, SOLID, FORCE)
    else:                                         # off the tape: house + arrow at the edge
        if rd < 0:
            house(l, 0, ty + 4)
            l.drawText(6, ty + 4, "<", TINSIZE)
        else:
            house(l, 123, ty + 4)
            l.drawText(119, ty + 4, ">", TINSIZE)
    l.drawFilledRectangle(53, ty, 23, 9, ERASE)
    l.drawRectangle(53, ty, 23, 9, FORCE)
    l.drawText(64, ty + 2, "%03d" % s["hdg"], SMLSIZE | CENTERED)
    batrow(l, 57, s)
    return l


def lay_b(s, mode="comp"):
    """B, PFD + ND (Airbus side by side): horizon on the left, heading-up rose on the
    right with the home needle, numbers on one line."""
    l = LCD()
    strip(l, s)
    win = (0, 9, 66, 54)
    attitude(l, win, s["pitch"], s["roll"], mode, wing=12)
    for x, val, unit, rt in ((0, "%d" % s["spd"], "KMH", False), (49, "%d" % s["alt"], "M", True)):
        w = 18
        l.drawFilledRectangle(x - 1, 24, w + 2, 10, ERASE)
        l.drawRectangle(x, 25, w, 9, FORCE)
        l.drawText(x + w - 2 if rt else x + 2, 27, val, SMLSIZE | (RIGHT if rt else 0))
        uw = 4 * len(unit) + 1
        ux = x + w - uw if rt else x
        l.drawFilledRectangle(ux, 34, uw, 7, ERASE)
        l.drawText(ux + 1, 35, unit, TINSIZE)
    vsi(l, 68, 9, 54, s["vs"])
    # rose: heading up, cardinals rotate, lubber at the top
    cx, cy, r = 99, 32, 21
    for d in range(0, 360, 15):
        a = math.radians(d - s["hdg"])
        rr = r if d % 45 else r - 1
        l._pt(int(round(cx + math.sin(a) * rr)), int(round(cy - math.cos(a) * rr)), FORCE)
        if d % 90 == 0:
            t = "NESW"[d // 90]
            tx, ty = cx + math.sin(a) * (r - 6), cy - math.cos(a) * (r - 6)
            l.drawText(int(round(tx)) - 1, int(round(ty)) - 2, t, TINSIZE)
    l.drawLine(cx, cy - r - 2, cx, cy - r + 2, SOLID, FORCE)
    l.drawText(cx, cy - 2, "%03d" % s["hdg"], TINSIZE | CENTERED)
    a = math.radians(rel(s))
    hx, hy = cx + math.sin(a) * (r + 1), cy - math.cos(a) * (r + 1)
    for t in range(8, r - 2):
        l._pt(int(round(cx + math.sin(a) * t)), int(round(cy - math.cos(a) * t)), FORCE)
    l.drawFilledRectangle(int(round(hx)) - 3, int(round(hy)) - 3, 7, 7, ERASE)
    house(l, int(round(hx)) - 2, int(round(hy)) - 2)
    # numbers
    batrow(l, 57, s, 0, 66, with_home=False, thr=False)
    l.drawText(cx, 57, fdist(s["dist"]), SMLSIZE | CENTERED)
    return l


def lay_c(s, mode="comp"):
    """C, OSD style: full horizon, heading on top, home arrow + distance at the bottom
    of the horizon, numbers on one line."""
    l = LCD()
    strip(l, s)
    win = (0, 9, 127, 54)
    attitude(l, win, s["pitch"], s["roll"], mode)
    vbox(l, 0, 21, 26, "%d" % s["spd"], "KMH", 0)
    vbox(l, 98, 21, 26, "%d" % s["alt"], "M", 0, right=True)
    vsi(l, 125, 9, 54, s["vs"])
    # heading
    l.drawFilledRectangle(51, 9, 25, 9, ERASE)
    l.drawRectangle(52, 9, 23, 9, FORCE)
    l.drawText(64, 11, "%03d" % s["hdg"], SMLSIZE | CENTERED)
    # home arrow + distance
    t = fdist(s["dist"])
    tw = l.textWidth(t, SMLSIZE)
    w = 16 + tw + 3
    bx = 64 - w // 2
    l.drawFilledRectangle(bx - 1, 40, w + 2, 15, ERASE)
    l.drawRectangle(bx, 41, w, 14, FORCE)
    arrow(l, bx + 8, 48, rel(s), 5)
    l.drawText(bx + 16, 45, t, SMLSIZE)
    batrow(l, 57, s, 8, 119, with_home=False)
    return l


LAYOUTS = [("A  tapes", lay_a), ("B  PFD + ND", lay_b), ("C  OSD style", lay_c)]


# ------------------------------------------------------------------ sheets
def font(sz):
    for p in ("/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(p, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def frame(lcd, scale=4):
    img = lcd.image(scale, on=(226, 238, 255), off=(8, 10, 14))
    fr = Image.new("RGB", (img.width + 24, img.height + 24), (34, 36, 40))
    fr.paste(img, (12, 12))
    return fr


def sheet(title, rows, path):
    """rows: [(row label, [(lcd, caption), ...]), ...]"""
    pad, lab = 30, 60
    fw, fh = frame(rows[0][1][0][0]).size
    cols = max(len(r[1]) for r in rows)
    W = pad + cols * (fw + pad)
    H = 70 + len(rows) * (fh + lab + 40)
    img = Image.new("RGB", (W, H), (18, 19, 22))
    d = ImageDraw.Draw(img)
    d.text((pad, 18), title, fill=(240, 240, 240), font=font(30))
    y = 70
    for label, tiles in rows:
        d.text((pad, y), label, fill=(240, 200, 120), font=font(24))
        y += 36
        for i, (lcd, cap) in enumerate(tiles):
            x = pad + i * (fw + pad)
            img.paste(frame(lcd), (x, y))
            d.text((x, y + fh + 6), cap, fill=(150, 156, 166), font=font(18))
        y += fh + lab
    img.save(path)


def main():
    rows = [(name, [(fn(s), s["name"]) for s in STATES]) for name, fn in LAYOUTS]
    sheet("flight round 1: layouts (compressed pitch scale, 0.4 px per degree)", rows,
          os.path.join(OUT, "layouts_r1.png"))
    labels = dict(inav="1  INAV today: 1.5 px/deg, solid ground",
                  comp="2  Compressed: 0.4 px/deg (90 deg = 36 px), dotted ground",
                  cam="3  Camera-tilt reference: horizon measured from 30 deg nose down, 0.6 px/deg",
                  bug="4  Compressed + cruise rung: bracketed -30 rung to sit the wings on")
    rows = []
    for mode in ("inav", "comp", "cam", "bug"):
        rows.append((labels[mode], [(lay_a(dict(BASE, pitch=p, roll=r), mode), n) for n, p, r in ATTS]))
    sheet("flight round 1: pitch scales (layout A)", rows, os.path.join(OUT, "pitch_r1.png"))
    print("written")


if __name__ == "__main__":
    main()
