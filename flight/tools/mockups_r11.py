"""Flight screen sketches, round 11: R10 VSI, direction told by fill as well as shape.

Climb = white (filled), sink = black (hollow, outlined). The track is 3 px (x 124..126)
inside the 5 px ruler (marks at 5 m/s and caps at 10 m/s on x 123..127).
Same sqrt scale as round 10 (full at 10 m/s, at least 4 px when moving).

  a  3 px bar: filled up, hollow down
  b  same bar, with a 5 px arrowhead at its end (filled up, hollow down)
  c  thin chevrons, 3 x 2 px every 3 rows: filled up, hollow down
  d  thin chevrons, outline both ways (a thinner R10c)
"""
import os

from PIL import Image, ImageDraw

from mockups import LCD, strip, sheet, OUT, SOLID, FORCE, ERASE, font
from mockups_r2 import attitude
from mockups_r3 import STATES, K, REF
from mockups_r5 import column
from mockups_r6 import homeline
from mockups_r7 import tape
from mockups_r9 import pointer, spd, alt, amp, volt
from mockups_r10 import WIN, AY, VX, TOP, BOT, vpx, SWEEP


def P(l, x, y, on=True):
    l._pt(x, y, FORCE if on else ERASE)


def ruler(l, c, half):
    l.drawFilledRectangle(VX - 2, TOP, 5, BOT - TOP + 1, ERASE)
    d = vpx(5)
    for yy in (c - d, c + d):
        P(l, VX - 2, yy)
        P(l, VX + 2, yy)
    for yy in (c - half, c + half):
        l.drawLine(VX - 2, yy, VX + 2, yy, SOLID, FORCE)
    l.drawLine(VX - 4, c, VX + 2, c, SOLID, FORCE)


def bar(l, c, n, sg, filled):
    """3 px bar from zero (exclusive) to c + sg*n; hollow = outline, closed at the end."""
    for k in range(1, n + 1):
        y = c + sg * k
        if filled or k == n:
            l.drawLine(VX - 1, y, VX + 1, y, SOLID, FORCE)
        else:
            P(l, VX - 1, y)
            P(l, VX, y, False)
            P(l, VX + 1, y)


def head5(l, tip, sg, filled):
    """5 px wide, 3 rows: point at tip."""
    for r in range(3):
        y = tip - sg * r
        if filled:
            l.drawLine(VX - r, y, VX + r, y, SOLID, FORCE)
        else:
            for xx in range(VX - r, VX + r + 1):
                P(l, xx, y, abs(xx - VX) == r or r == 2)


def chev3(l, tip, sg, filled):
    """3 x 2 chevron, point at tip. Filled: a small solid triangle; else a V."""
    P(l, VX, tip)
    P(l, VX - 1, tip, False)
    P(l, VX + 1, tip, False)
    y = tip - sg
    P(l, VX - 1, y)
    P(l, VX + 1, y)
    P(l, VX, y, filled)


def vsi(l, vs, style):
    c = AY + 3
    half = min(c - TOP, BOT - c)
    ruler(l, c, half)
    n = vpx(vs)
    if not n:
        return
    sg = -1 if vs > 0 else 1                     # screen direction (up = climb)
    up = vs > 0
    tip = c + sg * n
    if style == "a":
        bar(l, c, n, sg, up)
    elif style == "b":
        bar(l, c, n - 2, sg, up)
        head5(l, tip, sg, up)
    elif style in ("c", "d"):
        k = n
        while k >= 2:
            chev3(l, c + sg * k, sg, up and style == "c")
            k -= 3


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


STYLES = (("a", "R11a  3 px bar: white climbing, hollow sinking"),
          ("b", "R11b  same, with an arrowhead at the end"),
          ("c", "R11c  thin chevrons: solid climbing, hollow sinking"),
          ("d", "R11d  thin chevrons, outline both ways"))


def strip_sheet(path, scale=10):
    base = dict(STATES[1][1])
    cw, ch = 32 * scale, (BOT - TOP + 5) * scale
    pad, lab = 24, 40
    W = pad + len(SWEEP) * (cw + pad)
    H = 70 + len(STYLES) * (ch + lab + 30)
    img = Image.new("RGB", (W, H), (18, 19, 22))
    d = ImageDraw.Draw(img)
    d.text((pad, 18), "round 11: VSI close-up, right edge", fill=(240, 240, 240), font=font(30))
    y = 70
    for style, name in STYLES:
        d.text((pad, y), name, fill=(240, 200, 120), font=font(24))
        y += lab
        for i, vs in enumerate(SWEEP):
            im = lay(dict(base, vs=vs), style).image(scale=scale)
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
    sheet("flight round 11: VSI white climbing, hollow sinking", rows,
          os.path.join(OUT, "layouts_r11.png"))
    strip_sheet(os.path.join(OUT, "vsi_r11.png"))
    print("written")


if __name__ == "__main__":
    main()
