"""Draw the comparison as vertical bar charts in the T20's pixel look (EdgeTX's own fonts,
monochrome OLED), on a canvas larger than the radio's 128x64, into ../img. Stats only: the
bars, their values and the ratio; titles and method live in the README text.

Numbers: Lua 5.2 (EdgeTX 2.9/2.10), stripped bytecode, from compare/README.md.
    python graphics.py          (needs Pillow; uses recovr/tools/edgetx_lcd.py)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "recovr", "tools"))

from PIL import Image  # noqa: E402

import edgetx_lcd as L  # noqa: E402

OUT = os.path.join(os.path.dirname(HERE), "img")
SCALE = 4
CW, CH = 360, 136              # canvas in OLED pixels; the renderer reads L.W / L.H at draw time
GW = CW // 3                   # one group of two bars per metric
BASE, TALL = 106, 82           # bar baseline and the height of the larger bar
BAR, SPREAD = 30, 30           # bar width, offset of each bar centre from the group centre


def num(v):
    return f"{v:,.0f}" if v >= 1000 else f"{v:g}"


def ratio(mine, theirs):
    r = theirs / mine
    return f"{r:.1f}x LESS" if r < 10 else f"{r:.0f}x LESS"


def group(lcd, gx, head, unit, mine, theirs):
    cx = gx + GW // 2
    lcd.drawText(cx, 1, head, L.SMLSIZE | L.CENTERED)
    top = max(mine[1], theirs[1])
    for k, (name, v) in enumerate((mine, theirs)):
        bx = cx + (SPREAD if k else -SPREAD)
        h = max(1, round(TALL * v / top))
        x = bx - BAR // 2
        if k == 0:
            lcd.drawFilledRectangle(x, BASE - h, BAR, h, L.FORCE)
        else:                                      # theirs: outlined, dotted fill
            lcd.drawRectangle(x, BASE - h, BAR, h)
            for y in range(BASE - h + 2, BASE - 1, 2):
                lcd.drawLine(x + 2, y, x + BAR - 3, y, L.DOTTED, L.FORCE)
        lcd.drawText(bx, BASE - h - 9, f"{num(v)}{unit}", L.SMLSIZE | L.CENTERED)
        lcd.drawText(bx, BASE + 4, name, L.SMLSIZE | L.CENTERED)
    lcd.drawText(cx, BASE + 16, ratio(mine[1], theirs[1]), L.MIDSIZE | L.CENTERED)


def chart(mine, theirs, metrics):
    L.W, L.H = CW, CH
    lcd = L.LCD()
    for i, (h, unit, a, b) in enumerate(metrics):
        group(lcd, i * GW, h, unit, (mine, a), (theirs, b))
        if i:
            lcd.drawLine(i * GW, 0, i * GW, CH - 1, L.DOTTED, L.FORCE)
    return lcd


SHEETS = [
    ("flight_vs_inav.png", chart("FLIGHT", "INAV PILOT", [
        ("CPU, SCREEN SHOWN", "", 592, 3818),
        ("CPU, SCREEN HIDDEN", "", 18.6, 594),
        ("MEMORY", " KB", 30.7, 73.5),
    ])),
    ("recovr_vs_gpsqr.png", chart("RECOVR", "GPS QR", [
        ("CPU, SCREEN SHOWN", "", 371, 8763),
        ("CPU, SCREEN HIDDEN", "", 20.7, 26),
        ("MEMORY", " KB", 41.3, 447),
    ])),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, lcd in SHEETS:
        L.W, L.H = CW, CH
        img = lcd.image(SCALE, on=(226, 238, 255), off=(8, 10, 14))
        frame = Image.new("RGB", (img.width + 48, img.height + 48), (34, 36, 40))
        frame.paste(img, (24, 24))
        frame.save(os.path.join(OUT, name))
        print("wrote", os.path.join(OUT, name))


if __name__ == "__main__":
    main()
