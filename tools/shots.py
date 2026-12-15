"""Screenshots for the top-level README: three scenarios per script in one row, drawn from
the frames the real scripts drew under Lua 5.2 (each script's tools/test.lua writes f52.txt,
run it first). Pixel-exact EdgeTX fonts and the radio's line algorithm (flight/tools/check.py).
recovr's row comes from recovr/tools/previews.py.

    python tools/shots.py          # writes img/preflt.png, img/flight.png, img/wing.png, img/recovr.png
"""
import importlib.util
import os
import sys

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "img")
sys.path.insert(0, os.path.join(ROOT, "recovr", "tools"))
sys.path.insert(0, os.path.join(ROOT, "flight", "tools"))
spec = importlib.util.spec_from_file_location("fcheck", os.path.join(ROOT, "flight", "tools", "check.py"))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)

PICKS = {
    "preflt": [("Live", "Live: link, packs, GPS"), ("Lost 12 s", "Link lost 12 s ago"),
               ("Live, no fix yet", "Linked, no GPS fix yet")],
    "flight": [("Cruise out -35, bank 10", "Cruising out, 8.4 km from home"),
               ("Coming home -28, bank -22", "Coming home, banked"),
               ("LOST 12s, frozen -55 / 25", "Link lost, last attitude held")],
    "wing": [("Cruise out +3, bank 10", "Cruise, level horizon"), ("RTH -2, bank -22", "RTH turn"),
             ("LOST 12s, frozen -25 / 40", "Link lost, last attitude held")],
}
BG, CAP = (18, 19, 22), (170, 176, 186)


def row(tiles, caps, path):
    pad = 24
    fw, fh = tiles[0].size
    img = Image.new("RGB", (pad + len(tiles) * (fw + pad), pad + fh + 44), BG)
    d = ImageDraw.Draw(img)
    for i, (t, c) in enumerate(zip(tiles, caps)):
        x = pad + i * (fw + pad)
        img.paste(t, (x, pad))
        d.text((x, pad + fh + 10), c, fill=CAP, font=C.font(20))
    img.save(path)


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, picks in PICKS.items():
        frames = dict(C.read(os.path.join(ROOT, name, "tools", "f52.txt")))
        row([C.tile(C.render(frames[k])) for k, _ in picks], [c for _, c in picks],
            os.path.join(OUT, name + ".png"))
    import previews as P
    picks = [("Crashed, link lost", "Crashed: QR to the last fix"), ("Flying, live", "Flying, live position"),
             ("After a radio reboot", "After a reboot: saved fix")]
    states = {cap: (S, t) for cap, S, t in P.STATES}
    row([P.screen(*states[k])[0] for k, _ in picks], [c for _, c in picks], os.path.join(OUT, "recovr.png"))
    print("written:", sorted(os.listdir(OUT)))


if __name__ == "__main__":
    main()
