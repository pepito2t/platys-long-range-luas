"""Render pixel-exact previews of the screen (OLED look) into ../previews."""
import os

from PIL import Image, ImageDraw, ImageFont

import mirror

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "previews")
SCALE = 4

# A believable crash: took off at the field, drone went down in the woods.
HOME = (45.50170, -73.56730)
CRASH = (45.50731, -73.55912)          # ~860 m NE
STATES = [
    ("Crashed, link lost", dict(LA=CRASH[0], LO=CRASH[1], HLA=HOME[0], HLO=HOME[1],
                               DALT=-23.6, SATS=12, live=False, tFix=0), 12500),
    ("Flying, live", dict(LA=45.50392, LO=-73.56210, HLA=HOME[0], HLO=HOME[1],
                          DALT=48.2, SATS=14, live=True, lq=100, tFix=12500), 12500),
    ("After a radio reboot", dict(LA=CRASH[0], LO=CRASH[1], HLA=HOME[0], HLO=HOME[1],
                                  DALT=-24.0, SATS=0, live=False, saved="14:32", tFix=0), 0),
    ("Quad linked, GPS cold", dict(live=True, lq=87, SATS=3), 0),
    ("Radio on, no quad yet", dict(), 0),
]


def font(sz):
    for p in ("/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"):
        try:
            return ImageFont.truetype(p, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def screen(S, t):
    lcd, V, qr = mirror.render(S, t)
    img = lcd.image(SCALE, on=(226, 238, 255), off=(8, 10, 14))
    frame = Image.new("RGB", (img.width + 24, img.height + 24), (34, 36, 40))
    frame.paste(img, (12, 12))
    return frame, lcd


def main():
    os.makedirs(OUT, exist_ok=True)
    f_title, f_cap = font(30), font(20)
    row = [screen(S, t) for _, S, t in STATES]
    w = sum(fr.width for fr, _ in row) + 30 * (len(row) + 1)
    h = row[0][0].height + 110
    sheet = Image.new("RGB", (w, h), (18, 19, 22))
    d = ImageDraw.Draw(sheet)
    d.text((30, 18), "Recovr on a 128x64 OLED", fill=(240, 240, 240), font=f_title)
    x = 30
    for (fr, _), (cap, _, _) in zip(row, STATES):
        sheet.paste(fr, (x, 70))
        d.text((x, 70 + fr.height + 8), cap, fill=(150, 156, 166), font=f_cap)
        x += fr.width + 30
    sheet.save(os.path.join(OUT, "screens.png"))
    row[0][1].mono().save(os.path.join(OUT, "raw_128x64.png"))
    print("previews written to", OUT)


if __name__ == "__main__":
    main()
