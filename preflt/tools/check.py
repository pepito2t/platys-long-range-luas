"""Render and check the frames the real preflt.lua drew (written by test.lua).

    lua5.2    test.lua ../SCRIPTS/TELEMETRY/preflt.lua f52.txt
    lua5.3-32 test.lua ../SCRIPTS/TELEMETRY/preflt.lua f53.txt
    python check.py f52.txt f53.txt          # checks, then previews/screens.png

Checks, on every frame: every text inside the screen; no text touches another text,
a line, a bar or a title bar (titles: only their own); the flag keeps 2 px clear of
the clock. The frames of the five design states must equal the approved mockup
(mockups_r3.py) pixel for pixel. Every age the flag can show (0 s .. 10000 h) is
checked for width. Lua 5.3 (32-bit floats) frames are compared with Lua 5.2's.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "recovr", "tools"))

import edgetx_lcd as E  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

OUT = os.path.join(HERE, "..", "previews")
fails = []


def fail(m):
    fails.append(m)
    print("FAIL", m)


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
        l.clear() if hasattr(l, "clear") else None
    elif k == "T":
        l.drawText(c[1], c[2], c[3], c[4])
    elif k == "F":
        l.drawFilledRectangle(*c[1:6])
    elif k == "R":
        l.drawRectangle(*c[1:6])
    elif k == "L":
        l.drawLine(*c[1:7])


def lit(c):
    l = E.LCD()
    op(l, c)
    return {(x, y) for y in range(64) for x in range(128) if l.buf[y][x]}


def render(calls):
    l = E.LCD()
    for c in calls:
        op(l, c)
    return l


def text_box(c):
    w = E.LCD().textWidth(c[3], c[4])
    x0 = c[1] - w if c[4] & E.RIGHT else c[1]
    return x0, x0 + w - 1


def check_frame(name, calls):
    texts = [c for c in calls if c[0] == "T"]
    for c in texts:
        x0, x1 = text_box(c)
        if x0 - (1 if c[4] & E.INVERS else 0) < 0 or x1 > 127 or c[2] < 0 or c[2] + 7 > 64:
            fail("%s: text %r runs off the screen (%d..%d)" % (name, c[3], x0, x1))
    shapes = [(c, lit(c)) for c in calls if c[0] in "TFRL"]
    for i, (a, pa) in enumerate(shapes):
        for b, pb in shapes[i + 1:]:
            if a[0] != "T" and b[0] != "T":
                continue
            t, o = (a, b) if a[0] == "T" else (b, a)
            if o[0] == "F" and t[4] & E.INVERS and o[1] <= t[1] <= o[1] + o[3] and o[2] <= t[2] <= o[2] + o[4]:
                continue                       # a title on its own bar
            near = {(x + dx, y + dy) for x, y in pb for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            if pa & near:
                fail("%s: %r touches %r" % (name, a[1:4] if a[0] == "T" else a, b[1:4] if b[0] == "T" else b))
    flag = [c for c in texts if c[2] == 1 and c[1] in (0, 1)]
    clock = [c for c in texts if c[2] == 1 and c[1] == 53]
    if len(flag) != 1 or len(clock) != 1:
        fail("%s: flag/clock missing" % name)
    elif text_box(flag[0])[1] + 2 >= text_box(clock[0])[0]:
        fail("%s: flag %r within 2 px of the clock" % (name, flag[0][3]))


def fage(s):                                   # the Lua fage(), line for line
    if s < 60:
        return "%ds" % s
    if s < 600:
        return "%dm%02ds" % (s // 60, s % 60)
    if s < 3600:
        return "%dm" % (s // 60)
    if s < 36000:
        return "%dh%02dm" % (s // 3600, s // 60 % 60)
    return "%dh" % min(s // 3600, 9999)


def check_ages():
    l = E.LCD()
    widest, seen = ("", 0), set()
    for s in list(range(0, 36000)) + list(range(36000, 10001 * 3600, 60)):
        t = "LOST " + fage(s)
        if t in seen:
            continue
        seen.add(t)
        w = l.textWidth(t, E.SMLSIZE | E.INVERS)
        if w > widest[1]:
            widest = (t, w)
    right = 1 + widest[1] - 1
    print("flag: %d distinct strings, widest %r ends at x %d (clock starts at x 53)" % (len(seen), widest[0], right))
    if right + 2 >= 53:
        fail("flag %r reaches the clock" % widest[0])


def tile(lcd, scale=4):
    img = lcd.image(scale, on=(226, 238, 255), off=(8, 10, 14))
    fr = Image.new("RGB", (img.width + 24, img.height + 24), (34, 36, 40))
    fr.paste(img, (12, 12))
    return fr


def font(sz):
    from mockups import font as f
    return f(sz)


def topbar(l, s):
    """The approved mockup with the top bar agreed since (Dec 2026): the link quality in
    place of LIVE (top left), the flight mode in place of the LQ (top right)."""
    from mockups import SMLSIZE, INVERS, RIGHT, ERASE
    import mockups_r3 as M
    l.drawFilledRectangle(0, 0, 128, 9, ERASE)
    if s["live"]:
        l.drawText(0, 1, "LQ %d" % s["RQly"], SMLSIZE)
    elif s.get("never"):
        l.drawText(1, 1, "NO DATA", SMLSIZE | INVERS)
    else:
        l.drawText(1, 1, "LOST " + M.age(s["age"]), SMLSIZE | INVERS)
    l.drawText(53, 1, "16:24", SMLSIZE)
    l.drawText(127, 1, "--" if s.get("never") else "AIR*", RIGHT | SMLSIZE)
    # LINK and GPS columns swapped (Dec 2026): LINK on the left, under the link quality
    b = [row[:] for row in l.buf]
    for y in range(9, 64):
        for x in range(42):
            l.buf[y][x], l.buf[y][x + 86] = b[y][x + 86], b[y][x]
    # then mirrored inside the column: the RSSI bars touch the screen edge (x 0..39) and
    # keep 2 px off the divider, the dBm text ends with them (x 39)
    for rows, n in ((range(43, 50), 1), (range(54, 61), 1), (range(50, 53), 2), (range(61, 64), 2)):
        for y in rows:
            l.buf[y][0:42] = l.buf[y][n:42] + [0] * n
    # TX voltage (Dec 2026): text on the row of the 2nd RSSI line, a bar on the bottom row
    # like the RSSI bars, on the battery range of Radio Setup (test.lua: 6.6..8.4 V, warning
    # 7.0 V), split by a dark column at the warning voltage. Drawn here pixel by pixel from
    # that description, not with the script's arithmetic.
    from mockups import CENTERED
    import math
    for y in range(41, 64):
        for x in range(43, 85):
            l.buf[y][x] = 0
    l.drawText(64, 54, "TX %.1f V" % s["tx"], CENTERED | SMLSIZE)
    mn, mx, wn = 6.6, 8.4, 7.0
    lvl = lambda v: math.floor((v - mn) / (mx - mn) * 36 + 0.5)   # 0..36 px of 36
    gap = 46 + min(max(lvl(wn), 2), 33)
    fill = min(max(lvl(s["tx"]), 0), 36)
    for x in range(45, 83):
        l.buf[61][x] = l.buf[63][x] = 1                # outline top and bottom
    for x in (45, 82, gap - 1, gap + 1):
        l.buf[62][x] = 1                               # the walls of both boxes
    for x in range(46, 46 + fill):
        l.buf[62][x] = 1                               # the level
    for y in (61, 62, 63):
        l.buf[y][gap] = 0                              # the split
    return l


def main():
    f52 = read(sys.argv[1])
    f53 = read(sys.argv[2]) if len(sys.argv) > 2 else None
    for name, calls in f52 + (f53 or []):
        check_frame(name, calls)
    check_ages()
    # the approved design
    import mockups_r3 as M
    want = {"Live": 0, "Live, bench oddities": 1, "Lost 12 s": 2, "Lost 2 min": 3, "No telemetry yet": 4}
    got = dict(f52)
    for name, i in want.items():
        a, b = render(got[name]).buf, topbar(M.preflt(M.STATES[i]), M.STATES[i]).buf
        diff = sum(a[y][x] != b[y][x] for y in range(64) for x in range(128))
        print("%-22s vs mockup: %d pixels differ" % (name, diff))
        if diff:
            fail("%s differs from the mockup by %d pixels" % (name, diff))
    if f53:
        for (n2, c2), (n3, c3) in zip(f52, f53):
            d = [(a, b) for a, b in zip(c2, c3) if a != b]
            print("%-42s Lua 5.3-32 vs 5.2: %d calls differ %s" % (n2, len(d), d[:2] if d else ""))
            for a, b in d:
                if a[0] != "T" or not (a[3].replace("-", "").replace(".", "").isdigit()):
                    fail("%s: 5.3 draws %r, 5.2 %r" % (n2, b, a))
                elif abs(float(a[3]) - float(b[3])) > 1.5e-5:
                    fail("%s: 5.3 coordinate %s vs %s" % (n2, b[3], a[3]))
    # previews
    os.makedirs(OUT, exist_ok=True)
    pad = 30
    tiles = [(tile(render(c)), n) for n, c in f52]
    fw, fh = tiles[0][0].size
    cols = 3
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (pad + cols * (fw + pad), 70 + rows * (fh + 60)), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    d.text((pad, 18), "preflt.lua, drawn by the real script (Lua 5.2, EdgeTX fonts)",
           fill=(240, 240, 240), font=font(30))
    for i, (fr, cap) in enumerate(tiles):
        x = pad + (i % cols) * (fw + pad)
        y = 70 + (i // cols) * (fh + 60)
        sheet.paste(fr, (x, y))
        d.text((x, y + fh + 6), cap, fill=(150, 156, 166), font=font(18))
    sheet.save(os.path.join(OUT, "screens.png"))
    render(dict(f52)["Live"]).mono().save(os.path.join(OUT, "raw_128x64.png"))
    print("%d frames checked; previews/screens.png written" % len(f52 + (f53 or [])))
    print("ALL OK" if not fails else "%d FAILED" % len(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
