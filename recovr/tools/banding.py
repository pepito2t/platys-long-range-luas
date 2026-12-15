"""OLED rolling-band simulation: how much banding each QR variant survives.

A phone with a fast shutter catches the OLED's row scan part-way, so some bands of
pixel rows come out dark. This draws each candidate QR the way the radio does (2 px
per module, lit 64x64 square, dark modules), blacks out random horizontal bands and
counts how many codewords the band damages against what Reed-Solomon can repair.

Also writes previews/scan_test.png: the candidates side by side, to scan with a phone
and check which ones open Google Maps.

usage: python banding.py [trials]
"""
import os
import random
import sys

import numpy as np
import segno

import qrv3
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
COORDS = "45.50731,-73.55912"
CANDIDATES = [  # (label, text, error level, mask)
    ("old: https URL, ECC L (7%)", "https://maps.google.com/?q=" + COORDS, "l", None),
    ("now: no scheme, ECC M (15%)", "maps.google.com/?q=" + COORDS, "m", 2),  # = the script
]
# A third candidate, "google.com/maps?q=", did not open Google Maps on the user's phone.


def screen(text, err, mask=None):
    """64x64 radio QR area as a 0/1 array (1 = lit), like the script draws it."""
    q = segno.make_qr(text, version=3, error=err, mask=mask, boost_error=False)
    m = np.array([[1 if v else 0 for v in row] for row in q.matrix], dtype=np.uint8)
    assert m.shape == (29, 29)
    a = np.ones((64, 64), np.uint8)
    a[3:61, 3:61] = 1 - np.kron(m, np.ones((2, 2), np.uint8))
    return a


CAP = {"l": 7, "m": 13}           # V3: 1 block, 15 / 26 ECC codewords -> 7 / 13 errors
FINDERS = [(0, 0), (0, 22), (22, 0)]


def damage(m, rows):
    """Codewords hit and finder damage when the pixel rows in `rows` go dark."""
    hit_rows = {r for r in range(29) if (3 + 2 * r) in rows or (4 + 2 * r) in rows}
    cws, finder = set(), False
    for r in hit_rows:
        for c in range(29):
            if m[r][c]:
                continue                       # already dark: a dark band changes nothing
            if any(fr <= r < fr + 7 and fc <= c < fc + 7 for fr, fc in FINDERS):
                finder = True
    for i, (r, c) in enumerate(qrv3.ORDER[:560]):
        if r in hit_rows and not m[r][c]:
            cws.add(i // 8)
    return len(cws), finder


def main():
    trials = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    rnd = random.Random(7)
    ks = (2, 4, 6, 8, 10, 12, 16)
    print("share of dark-band placements the data survives (Reed-Solomon margin)")
    print("   one band = every position; two bands = %d random placements" % trials)
    print("%-30s %-6s" % ("", "bands"), " ".join("%4dpx" % k for k in ks))
    for label, text, err, mask in CANDIDATES:
        q = segno.make_qr(text, version=3, error=err, mask=mask, boost_error=False)
        m = [[1 if v else 0 for v in row] for row in q.matrix]
        for nb in (1, 2):
            out = []
            for k in ks:
                ok = tot = 0
                if nb == 1:
                    placements = [set(range(y, y + k)) for y in range(0, 64 - k + 1)]
                else:
                    placements = []
                    for _ in range(trials):
                        h1 = k // 2
                        y1, y2 = rnd.randrange(0, 64 - h1 + 1), rnd.randrange(0, 64 - (k - h1) + 1)
                        placements.append(set(range(y1, y1 + h1)) | set(range(y2, y2 + k - h1)))
                for rows in placements:
                    n, fnd = damage(m, rows)
                    ok += n <= CAP[err]
                    tot += 1
                out.append(100.0 * ok / tot)
            print("%-30s %-6s" % (label if nb == 1 else "", nb), " ".join("%5.0f%%" % v for v in out))

    # phone scan sheet
    s = 5
    tiles = []
    font = ImageFont.load_default()
    for label, text, err, mask in CANDIDATES:
        a = screen(text, err, mask)
        im = Image.fromarray((a * 255).astype(np.uint8)).resize((64 * s, 64 * s), Image.NEAREST)
        tile = Image.new("RGB", (64 * s + 40, 64 * s + 70), (12, 14, 18))
        tile.paste(im.convert("RGB"), (20, 20))
        ImageDraw.Draw(tile).text((20, 64 * s + 32), label, fill=(220, 225, 235), font=font)
        tiles.append(tile)
    sheet = Image.new("RGB", (sum(t.width for t in tiles), tiles[0].height), (12, 14, 18))
    x = 0
    for t in tiles:
        sheet.paste(t, (x, 0))
        x += t.width
    out = os.path.join(HERE, "..", "previews", "scan_test.png")
    sheet.save(out)
    print("wrote", os.path.normpath(out))


if __name__ == "__main__":
    main()
