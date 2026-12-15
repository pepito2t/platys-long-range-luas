"""Render and check the frames the real wing.lua drew (written by test.lua).

    lua5.2    test.lua ../SCRIPTS/TELEMETRY/wing.lua f52.txt
    lua5.3-32 test.lua ../SCRIPTS/TELEMETRY/wing.lua f53.txt
    python check.py f52.txt f53.txt          # checks, then previews/screens.png

Forked from flight/tools/check.py. Lines are drawn with the radio's own algorithm
(lcdDrawLine of EdgeTX's B&W LCD), so the previews are what the radio shows.

Checks:
- every text stays legible: around its pixels (1 px margin) the frame holds exactly
  the text alone. Ladder and tape labels may be covered by what is drawn over them
  (aircraft, pointers, the home house): listed, not failed.
- Lua 5.3 (32-bit floats) frames against Lua 5.2's.
The ground itself is checked pixel by pixel against the true horizon by test.lua, over
every pitch x roll in 5 deg steps. Everything outside the attitude window is flight.lua's
code unchanged, checked against the approved mockup by flight/tools/check.py.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "recovr", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "flight", "tools"))

import edgetx_lcd as E  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

OUT = os.path.join(HERE, "..", "previews")
fails, warns = [], []


def fail(m):
    fails.append(m)
    print("FAIL", m)


def rline(l, x1, y1, x2, y2, pat, att, clip=None):
    """EdgeTX B&W: luaLcdDrawLine + lcdDrawLine."""
    def pt(x, y):
        if clip is None or (clip[0] <= x <= clip[2] and clip[1] <= y <= clip[3]):
            l._pt(x, y, att)
    if pat == E.SOLID and (x1 == x2 or y1 == y2):
        for x in range(min(x1, x2), max(x1, x2) + 1):
            for y in range(min(y1, y2), max(y1, y2) + 1):
                pt(x, y)
        return
    dx, dy = x2 - x1, y2 - y1
    dxa, dya = abs(dx), abs(dy)
    sdx, sdy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
    x, y, px, py = dya >> 1, dxa >> 1, x1, y1
    if dxa >= dya:
        for _ in range(dxa + 1):
            if (1 << (px % 8)) & pat:
                pt(px, py)
            y += dya
            if y >= dxa:
                y -= dxa
                py += sdy
            px += sdx
    else:
        for _ in range(dya + 1):
            if (1 << (py % 8)) & pat:
                pt(px, py)
            x += dxa
            if x >= dya:
                x -= dya
                px += sdx
            py += sdy


class LCD(E.LCD):
    def drawLine(self, x1, y1, x2, y2, pattern=E.SOLID, flags=0, clip=None):
        self.calls += 1
        rline(self, x1, y1, x2, y2, pattern, flags, clip)


def read(path):
    frames, cur = [], None
    for ln in open(path):
        f = ln.rstrip("\n").split("\t")
        if f[0] == "FRAME":
            cur = (f[1], [])
            frames.append(cur)
        else:
            cur[1].append([f[0]] + [x if i == 3 and f[0] == "T" else int(x) for i, x in enumerate(f[1:], 1)])
    return frames


def op(l, c):
    k = c[0]
    if k == "C":
        l.clear()
    elif k == "T":
        l.drawText(c[1], c[2], c[3], c[4])
    elif k == "F":
        l.drawFilledRectangle(*c[1:6])
    elif k == "R":
        l.drawRectangle(*c[1:6])
    elif k == "L":
        l.drawLine(*c[1:7])


def lit(c):
    l = LCD()
    op(l, c)
    return {(x, y) for y in range(64) for x in range(128) if l.buf[y][x]}


def render(calls):
    l = LCD()
    for c in calls:
        op(l, c)
    return l


AIRCRAFT = ["F", 44, 29, 14, 4, E.ERASE]


def check_frame(name, calls):
    img = render(calls).buf
    after_aircraft = False
    for i, c in enumerate(calls):
        if c[:6] == AIRCRAFT:
            after_aircraft = True
        if c[0] != "T":
            continue
        own = lit(c)
        if not own:
            fail("%s: text %r draws nothing" % (name, c[3]))
            continue
        xs, ys = [p[0] for p in own], [p[1] for p in own]
        x0, x1, y0, y1 = min(xs) - 1, max(xs) + 1, min(ys) - 1, max(ys) + 1
        if min(xs) < 0 or max(xs) > 127 or min(ys) < 0 or max(ys) > 63:
            fail("%s: text %r runs off the screen" % (name, c[3]))
        bad = [(x, y) for x in range(max(x0, 0), min(x1, 127) + 1) for y in range(max(y0, 0), min(y1, 63) + 1)
               if img[y][x] != ((x, y) in own)]
        if bad:
            label = (not after_aircraft and c[4] == E.TINSIZE) or (c[2] == 58 and c[4] == E.TINSIZE)
            m = "%s: %r at %d,%d not clear (%d px)" % (name, c[3], c[1], c[2], len(bad))
            if label:
                warns.append(m)
            else:
                fail(m)


def tile(lcd, scale=4):
    img = lcd.image(scale, on=(226, 238, 255), off=(8, 10, 14))
    fr = Image.new("RGB", (img.width + 24, img.height + 24), (34, 36, 40))
    fr.paste(img, (12, 12))
    return fr


def font(sz):
    from mockups import font as f
    return f(sz)


def main():
    f52 = read(sys.argv[1])
    f53 = read(sys.argv[2]) if len(sys.argv) > 2 else None
    for name, calls in f52 + (f53 or []):
        check_frame(name, calls)
    for w in sorted(set(warns)):
        print("covered:", w)
    if f53:
        for (n2, c2), (n3, c3) in zip(f52, f53):
            d = [(a, b) for a, b in zip(c2, c3) if a != b]
            if len(c2) != len(c3):
                fail("%s: 5.3 draws %d calls, 5.2 %d" % (n2, len(c3), len(c2)))
            pix = sum(x != y for r2, r3 in zip(render(c2).buf, render(c3).buf) for x, y in zip(r2, r3))
            print("%-42s Lua 5.3-32 vs 5.2: %d calls, %d pixels differ %s" % (n2, len(d), pix, d[:2] if d else ""))
            for a, b in d:                   # a ladder line end or label on an exact .5 tie (roll 180:
                n = {"L": 5, "F": 3, "R": 3, "T": 3}.get(a[0], 1)   # float32 sin/cos) may round 1 px apart
                if not (a[0] == b[0] and a[n:] == b[n:] and max(abs(x - y) for x, y in zip(a[1:n], b[1:n])) <= 1):
                    fail("%s: 5.3 draws %r, 5.2 %r" % (n2, b, a))
    # previews
    os.makedirs(OUT, exist_ok=True)
    pad = 30
    tiles = [(tile(render(c)), n) for n, c in f52]
    fw, fh = tiles[0][0].size
    cols = 3
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (pad + cols * (fw + pad), 70 + rows * (fh + 60)), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 18), "wing.lua, drawn by the real script (Lua 5.2, EdgeTX fonts, radio line algorithm)",
           fill=(240, 240, 240), font=font(30))
    for i, (fr, cap) in enumerate(tiles):
        x = pad + (i % cols) * (fw + pad)
        y = 70 + (i // cols) * (fh + 60)
        sheet.paste(fr, (x, y))
        d.text((x, y + fh + 6), cap, fill=(150, 156, 166), font=font(18))
    sheet.save(os.path.join(OUT, "screens.png"))
    render(dict(f52)["Cruise out +3, bank 10"]).mono().save(os.path.join(OUT, "raw_128x64.png"))
    print("%d frames checked; previews/screens.png written" % len(f52 + (f53 or [])))
    print("ALL OK" if not fails else "%d FAILED" % len(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
