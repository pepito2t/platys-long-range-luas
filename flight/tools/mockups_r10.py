"""Flight screen sketches, round 10: R9e (pointer patches) with a new vertical-speed
indicator.

- VSI zero sits level with the altitude pointer (y 31), joined to it by a short line,
  so altitude and climb read as one instrument. 22 px each way (y 9..53, stops at
  the tape).
- 5 px wide (x 123..127) instead of 3, so the moving end can carry an arrowhead; the
  altitude column moves 2 px left to make room.
- Square-root scale, full at 10 m/s: 0.5 m/s already moves 5 px, 3.5 m/s is 13 px.
  Small marks either side at 5 m/s, caps at 10.
  Anything moving shows at least 4 px, so the arrowhead clears the zero line.

Three ways to make the direction obvious in a still frame:
  A  bar + arrowhead     B  needle + arrowhead     C  stack of chevrons
No dotted track: the scale is marks at 5 m/s and caps at 10 m/s.
"""
import math
import os

from PIL import Image, ImageDraw

from mockups import LCD, strip, sheet, OUT, SOLID, DOTTED, FORCE, ERASE, font
from mockups_r2 import attitude
from mockups_r3 import STATES, K, REF
from mockups_r5 import column
from mockups_r6 import homeline
from mockups_r7 import tape
from mockups_r9 import pointer, spd, alt, amp, volt

WIN = (0, 9, 121, 53)
AY = 28                      # altitude / speed text top; pointer centre = AY + 3
VX = 125                     # VSI centre column (x 123..127)
TOP, BOT = 9, 53
FULL = 10.0                  # m/s at full deflection


def vpx(vs):
    """Pixels from zero for a vertical speed (sqrt scale, at least 2 when moving)."""
    half = min(AY + 3 - TOP, BOT - AY - 3)
    if abs(vs) < 0.1:
        return 0
    return max(4, int(round(half * math.sqrt(min(1.0, abs(vs) / FULL)))))


def vsi(l, vs, style):
    c = AY + 3
    half = min(c - TOP, BOT - c)
    l.drawFilledRectangle(VX - 2, TOP, 5, BOT - TOP + 1, ERASE)
    for m in (5,):                                                       # scale marks
        d = vpx(m)
        for yy in (c - d, c + d):
            l._pt(VX - 2, yy, FORCE)
            l._pt(VX + 2, yy, FORCE)
    for yy in (c - half, c + half):                                      # end caps
        l.drawLine(VX - 2, yy, VX + 2, yy, SOLID, FORCE)
    l.drawLine(VX - 4, c, VX + 2, c, SOLID, FORCE)                       # zero, joined
    n = vpx(vs)
    if not n:
        return
    sg = -1 if vs > 0 else 1                                             # screen dir
    tip = c + sg * n
    if style == "bar":
        for k in range(1, n - 1):
            l.drawLine(VX - 1, c + sg * k, VX + 1, c + sg * k, SOLID, FORCE)
        head(l, tip, sg)
    elif style == "needle":
        l.drawLine(VX, c, VX, tip, SOLID, FORCE)
        for k in range(1, n):                                            # clear dots
            l._pt(VX - 1, c + sg * k, ERASE)
            l._pt(VX + 1, c + sg * k, ERASE)
        head(l, tip, sg)
    elif style == "chev":
        k = n
        while k >= 2:
            head(l, c + sg * k, sg, hollow=True)
            k -= 4


def head(l, tip, sg, hollow=False):
    """5 px arrowhead whose point is at row tip, opening back towards zero."""
    for r in range(3):
        y = tip - sg * r
        if hollow:
            l._pt(VX - r, y, FORCE)
            l._pt(VX + r, y, FORCE)
            if r:
                for xx in range(VX - r + 1, VX + r):
                    l._pt(xx, y, ERASE)
        else:
            l.drawLine(VX - r, y, VX + r, y, SOLID, FORCE)


def lay(s, style):
    l = LCD()
    strip(l, s)
    attitude(l, WIN, s["pitch"], s["roll"], K, REF, wing=16, ltop=10, lbot=41)
    homeline(l, s, y=44)
    tape(l, s)
    pointer(l, 1, AY, *spd(s)[:2])
    pointer(l, 120, AY, *alt(s)[:2], right=True)
    column(l, 1, AY + 10, [amp(s), volt(s)])
    vsi(l, s["vs"], style)
    return l


STYLES = (("bar", "R10a  VSI bar with an arrowhead at its end"),
          ("needle", "R10b  VSI needle: thin line + arrowhead"),
          ("chev", "R10c  VSI as a stack of chevrons"))
SWEEP = (-10, -3.5, -1, -0.3, 0, 0.3, 1, 3.5, 10)


def strip_sheet(path, scale=10):
    """Close-up of the right edge (x 96..127) for each style over a sweep of speeds."""
    base = dict(STATES[1][1])
    cw, ch = 32 * scale, (BOT - TOP + 5) * scale
    pad, lab = 24, 40
    W = pad + len(SWEEP) * (cw + pad)
    H = 70 + len(STYLES) * (ch + lab + 30)
    img = Image.new("RGB", (W, H), (18, 19, 22))
    d = ImageDraw.Draw(img)
    d.text((pad, 18), "round 10: VSI close-up, right edge, 0.3 to 10 m/s", fill=(240, 240, 240),
           font=font(30))
    y = 70
    for style, name in STYLES:
        d.text((pad, y), name, fill=(240, 200, 120), font=font(24))
        y += lab
        for i, vs in enumerate(SWEEP):
            s = dict(base, vs=vs)
            im = lay(s, style).image(scale=scale)
            im = im.crop((96 * scale, (TOP - 2) * scale, 128 * scale, (BOT + 3) * scale))
            x = pad + i * (cw + pad)
            img.paste(im, (x, y))
            d.text((x, y + ch + 2), "%+g m/s" % vs if vs else "0", fill=(170, 170, 170),
                   font=font(20))
        y += ch + 30
    img.save(path)


def main():
    rows = [(name, [(lay(s, st), cap + "  VS %+.1f" % s["vs"]) for cap, s in STATES])
            for st, name in STYLES]
    sheet("flight round 10: R9e, VSI zero level with the altitude", rows,
          os.path.join(OUT, "layouts_r10.png"))
    strip_sheet(os.path.join(OUT, "vsi_r10.png"))
    print("written")


if __name__ == "__main__":
    main()
