"""Render and check the frames the real flight.lua drew (written by test.lua).

    lua5.2    test.lua ../SCRIPTS/TELEMETRY/flight.lua f52.txt
    lua5.3-32 test.lua ../SCRIPTS/TELEMETRY/flight.lua f53.txt
    python check.py f52.txt f53.txt          # checks, then previews/screens.png

Lines are drawn with the radio's own algorithm (lcdDrawLine of EdgeTX's B&W LCD:
solid horizontal / vertical lines as such, the rest stepped with the pattern bit
taken from x % 8 or y % 8), so the previews are what the radio shows.

Checks:
- every text stays legible: around its pixels (1 px margin) the frame holds exactly
  the text alone. Ladder and tape labels may be covered by what is drawn over them
  (aircraft, pointers, the home house): listed, not failed.
- the four design states equal the approved mockup (R11c: mockups_r11.lay(s, "c")),
  with the changes agreed since: the mockup's rounding of .5 made the same as the
  script's (floor(x + 0.5): the aircraft sits on x 61, not 60), lines drawn with the
  radio's algorithm, VSI scale 20 px without the 5 m/s marks and chevrons from 3 px
  (none touches the zero line or a cap), no home arrow or house under 10 m (GPS noise),
  and the LQ held from the last packet when lost (like preflt). Pixels that differ
  only on the clipped true horizon (the mockup clips per pixel, the script ends the
  line on the window edge: the dot phase can move) are counted apart.
- Lua 5.3 (32-bit floats) frames against Lua 5.2's.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "recovr", "tools"))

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


# ------------------------------------------------------------------ the approved design
def reference(s):
    import mockups
    import mockups_r2
    import mockups_r6
    import mockups_r11 as M
    from mockups_r7 import chev
    from mockups import house, rel, strip, SOLID, FORCE, ERASE, TINSIZE

    mockups_r2.R = lambda v: int(math.floor(v + 0.5))
    mockups.LCD.drawLine = LCD.drawLine
    home = s["dist"] >= 10
    if not hasattr(mockups_r6, "delta0"):
        mockups_r6.delta0 = mockups_r6.delta
    mockups_r6.delta = mockups_r6.delta0 if home else (lambda *a, **k: None)

    def tape(l, s):
        y, C = 54, 62
        l.drawLine(0, y, 127, y, SOLID, FORCE)
        for d in range(-63, 64):
            hd = (s["hdg"] + d) % 360
            x = C + d
            if not 0 <= x <= 123:
                continue
            if hd % 30 == 0:
                if abs(x - C) > 5 and 2 < x < 121:
                    lab = "NESW"[hd // 90] if hd % 90 == 0 else "%d" % (hd // 10)
                    l.drawText(x + 1, y + 4, lab, TINSIZE | E.CENTERED)
                l.drawLine(x, y + 1, x, y + 1, SOLID, FORCE)
            elif hd % 10 == 0:
                l.drawLine(x, y + 1, x, y + 2, SOLID, FORCE)
        rd = rel(s)
        if home and abs(rd) <= 55:
            hx = C + rd
            l.drawFilledRectangle(hx - 3, y + 2, 7, 7, ERASE)
            house(l, hx - 2, y + 4)
        elif home:
            hx = 0 if rd < 0 else 113
            l.drawFilledRectangle(hx, y + 2, 11, 8, ERASE)
            if rd < 0:
                chev(l, hx + 1, y + 4, -1)
                house(l, hx + 5, y + 4)
            else:
                house(l, hx, y + 4)
                chev(l, hx + 7, y + 4, 1)
        l.drawLine(C, y, C, 63, SOLID, FORCE)
        l.drawLine(C - 1, y + 1, C + 1, y + 1, SOLID, FORCE)

    def vsi(l, vs):                          # the agreed final VSI
        c, half, VX = 31, 22, 125
        l.drawLine(VX - 4, c, VX + 2, c, SOLID, FORCE)
        n = 0 if abs(vs) < 0.1 else max(4, int(math.floor(20 * math.sqrt(min(1.0, abs(vs) / 10)) + 0.5)))
        sg = -1 if vs > 0 else 1
        k = n
        while k >= 3:
            tip = c + sg * k
            l._pt(VX, tip, FORCE)
            l._pt(VX - 1, tip - sg, FORCE)
            l._pt(VX + 1, tip - sg, FORCE)
            if vs > 0:
                l._pt(VX, tip - sg, FORCE)
            k -= 3

    l = mockups.LCD()
    # top bar agreed since R11c: the LQ in place of LIVE, the flight mode in place of the LQ
    if s["live"]:
        l.drawText(0, 1, "LQ %d" % s["lq"], E.SMLSIZE)
    else:
        l.drawText(1, 1, "LOST " + mockups.fage(s["age"]), E.SMLSIZE | E.INVERS)
    l.drawText(53, 1, "16:24", E.SMLSIZE)
    l.drawText(127, 1, "AIR", E.RIGHT | E.SMLSIZE)
    M.attitude(l, M.WIN, s["pitch"], s["roll"], M.K, M.REF, wing=16, ltop=10, lbot=41)
    mockups_r6.homeline(l, s, y=44)
    tape(l, s)
    # left column agreed since R11c: pack voltage over the speed, current and capacity
    # used (AH, 2 decimals) under it. Since Dec 2026 (option A): SML number, a 3 px space,
    # then the unit in TIN with its bottom on the number's; a black patch 9 px tall from
    # y - 2 reaching 3 px past the unit
    def small(y, item):
        num, unit = item[0], item[1]
        nw, uw = l.textWidth(num, E.SMLSIZE), l.textWidth(unit, TINSIZE)
        l.drawFilledRectangle(0, y - 2, nw + 3 + uw + 3, 9, ERASE)
        l.drawText(1, y, num, E.SMLSIZE)
        l.drawText(1 + nw + 3, y + 1, unit, TINSIZE)
    cap = int(math.floor(s.get("mah", 850) / 10 + 0.5))
    small(M.AY - 9, M.volt(s))           # Dec 15 2026: touches the speed pointer, no 1 px gap
    M.pointer(l, 1, M.AY, *M.spd(s)[:2])
    M.pointer(l, 120, M.AY, *M.alt(s)[:2], right=True)
    small(M.AY + 10, M.amp(s))
    small(M.AY + 18, ("%d.%02d" % (cap // 100, cap % 100), "AH", False))
    vsi(l, s["vs"])
    return l


def horizon_band(calls):
    """Pixels within 1 px of the true horizon line the script drew (dotted)."""
    out = set()
    for c in calls:
        if c[0] == "L" and c[5] == E.DOTTED:
            l = LCD()
            rline(l, c[1], c[2], c[3], c[4], E.SOLID, E.FORCE)
            for y in range(64):
                for x in range(128):
                    if l.buf[y][x]:
                        out |= {(x + a, y + b) for a in (-1, 0, 1) for b in (-1, 0, 1)}
    return out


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
    import mockups_r3 as M3
    got = dict(f52)
    for cap, s in M3.STATES:
        s = dict(s, lq=100, mah=1237.4 if cap.startswith("LOST") else 850)   # held once lost
        a, b = render(got[cap]).buf, reference(s).buf
        diff = {(x, y) for y in range(64) for x in range(128) if a[y][x] != b[y][x]}
        hb = horizon_band(got[cap])
        print("%-28s vs mockup: %d pixels differ (%d of them on the clipped horizon's dots)"
              % (cap, len(diff), len(diff & hb)))
        if diff - hb:
            fail("%s differs from the mockup: %s" % (cap, sorted(diff - hb)[:12]))
    if f53:
        for (n2, c2), (n3, c3) in zip(f52, f53):
            d = [(a, b) for a, b in zip(c2, c3) if a != b]
            if len(c2) != len(c3):
                fail("%s: 5.3 draws %d calls, 5.2 %d" % (n2, len(c3), len(c2)))
            pix = sum(x != y for r2, r3 in zip(render(c2).buf, render(c3).buf) for x, y in zip(r2, r3))
            print("%-42s Lua 5.3-32 vs 5.2: %d calls, %d pixels differ %s" % (n2, len(d), pix, d[:2] if d else ""))
            for a, b in d:                   # a line end on an exact .5 tie may round 1 px apart
                if not (a[0] == b[0] == "L" and a[5:] == b[5:] and max(abs(x - y) for x, y in zip(a[1:5], b[1:5])) <= 1):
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
    d.text((pad, 18), "flight.lua, drawn by the real script (Lua 5.2, EdgeTX fonts, radio line algorithm)",
           fill=(240, 240, 240), font=font(30))
    for i, (fr, cap) in enumerate(tiles):
        x = pad + (i % cols) * (fw + pad)
        y = 70 + (i // cols) * (fh + 60)
        sheet.paste(fr, (x, y))
        d.text((x, y + fh + 6), cap, fill=(150, 156, 166), font=font(18))
    sheet.save(os.path.join(OUT, "screens.png"))
    render(got["Cruise out -35, bank 10"]).mono().save(os.path.join(OUT, "raw_128x64.png"))
    print("%d frames checked; previews/screens.png written" % len(f52 + (f53 or [])))
    print("ALL OK" if not fails else "%d FAILED" % len(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
