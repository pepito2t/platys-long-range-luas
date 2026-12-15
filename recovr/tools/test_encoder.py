"""Exhaustive checks of the radio-side algorithm (via its Python port).

1. Matrix from the merged rectangles == reference encoder, for random and
   edge-case coordinates (all hemispheres, 0, +-90/180, rounding carries).
2. The rendered 128x64 screen decodes with OpenCV to the
   exact URL (screen upscaled like a phone would see it).
3. Work statistics per encode: C calls per phase, rectangle count.
"""
import random
import sys

import numpy as np
import cv2

import mirror
import qrv3
import build


def cases(n):
    rnd = random.Random(1)
    fixed = [(0.0, 0.0), (-0.000004, 0.000004), (89.999995, 179.999996), (-90.0, -180.0),
             (45.50170, -73.56730), (48.85837, 2.29448), (-33.85678, 151.21530),
             (64.14660, -21.94260), (-54.80190, -68.30300), (35.6762, 139.6503),
             (9.999995, -9.999995), (51.5, -0.12)]
    out = list(fixed)
    for _ in range(n):
        out.append((rnd.uniform(-90, 90), rnd.uniform(-180, 180)))
    return out


def screen_decode(lcd):
    img = np.array(lcd.mono())            # 128x64, lit = 255 (white)
    big = cv2.resize(img, (128 * 6, 64 * 6), interpolation=cv2.INTER_NEAREST)
    big = cv2.copyMakeBorder(big, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=0)
    det = cv2.QRCodeDetector()
    data, _, _ = det.detectAndDecode(big)
    if not data:
        # OpenCV's finder sometimes misses a code with the screen's 1.5-module margin
        # when the image is perfectly sharp; a real camera image is slightly soft.
        data, _, _ = det.detectAndDecode(cv2.GaussianBlur(big, (5, 5), 0))
    return data


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    bad = 0
    rects, calls = [], {}
    maxlen = 0
    for la, lo in cases(n):
        url = mirror.URL + mirror.fcoord(la) + "," + mirror.fcoord(lo)
        maxlen = max(maxlen, len(url))
        q = mirror.QR()
        q.encode(url)
        ref = qrv3.matrix(url.encode(), build.MASK)
        if q.matrix() != ref:
            bad += 1
            print("MISMATCH", url)
        rects.append(q.nQ)
        for k, v in q.cnt.c.items():
            calls.setdefault(k, []).append(v)
    print("matrix check: %d/%d identical to reference encoder" % (len(rects) - bad, len(rects)))
    print("longest URL: %d bytes (V3-M capacity %d)" % (maxlen, mirror.build.qrv3.MAX_BYTES))
    print("rectangles per QR: min %d  mean %.1f  max %d" % (min(rects), sum(rects) / len(rects), max(rects)))
    for k, v in sorted(calls.items()):
        print("C calls %-5s per encode: mean %.0f  max %d" % (k, sum(v) / len(v), max(v)))

    # screen-level decode, live and lost
    ok = tot = 0
    rnd = random.Random(7)
    for i in range(240):
        la, lo = rnd.uniform(-90, 90), rnd.uniform(-180, 180)
        S = dict(LA=la, LO=lo, HLA=la + 0.003, HLO=lo - 0.002, DALT=-37.4, SATS=11,
                 live=bool(i % 2), tFix=0)
        url = mirror.URL + mirror.fcoord(la) + "," + mirror.fcoord(lo)
        lcd, V, qr = mirror.render(S, 12345)
        got = screen_decode(lcd)
        tot += 1
        if got == url:
            ok += 1
        else:
            print("decode fail", url, repr(got))
    print("OpenCV decode of rendered screens: %d/%d" % (ok, tot))
    # the matrix check above is the real test; screen decode only has to be near-perfect
    return 1 if bad or ok < 0.98 * tot else 0


if __name__ == "__main__":
    sys.exit(main())
