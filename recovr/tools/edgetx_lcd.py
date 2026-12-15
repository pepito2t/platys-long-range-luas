"""Pixel-exact emulation of the EdgeTX 128x64 black & white LCD drawing API.

Mirrors radio/src/gui/common/stdlcd/lcd_common.cpp (getCharPattern,
lcdPutPattern, getTextWidth), gui/128x64/lcd.cpp (lcdMaskPoint, lines) and
tools/encode-font.py (how the font PNG sheets become glyph columns).
Fonts are the EdgeTX std sheets (GPLv2, copied from the EdgeTX repo).
"""
import os
from PIL import Image

W, H = 128, 64
BLINK, INVERS, RIGHT, FIXEDWIDTH, CENTERED, BOLD = 0x01, 0x02, 0x04, 0x10, 0x20, 0x40
FORCE, ERASE = 0x02, 0x04
TINSIZE, SMLSIZE, MIDSIZE, DBLSIZE = 0x100, 0x200, 0x300, 0x400
SOLID, DOTTED = 0xFF, 0x55

_FD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def _sheet(name):
    return Image.open(os.path.join(_FD, name)).convert("L")


class _Font:
    """columns[k] = list of column bitmasks (bit j = row j), skip columns already
    removed exactly like getPatternWidth/lcdPutPattern do."""

    def __init__(self, img, cw, step, per_row, height, rows_used, skip_rule):
        self.height = height
        self.glyphs = []
        n_rows = img.height // step
        for gy in range(n_rows):
            for gx in range(per_row):
                cols = []
                for x in range(cw):
                    px = gx * cw + x
                    if px >= img.width:
                        break
                    v = 0
                    for z in range(rows_used):
                        if img.getpixel((px, gy * step + z)) == 0:
                            v |= 1 << z
                    if skip_rule(v):
                        continue
                    cols.append(v)
                self.glyphs.append(cols)


_STD = _Font(_sheet("font_05x07.png"), 5, 8, 16, 7, 8, lambda v: v == 0xFF)
_SML = _Font(_sheet("font_04x06.png"), 5, 7, 16, 6, 7, lambda v: v == 0x7F)
_TIN = _Font(_sheet("font_03x05.png"), 3, 5, 59, 5, 5, lambda v: False)
_MID = _Font(_sheet("font_08x10.png"), 8, 12, 16, 12, 12, lambda v: v == 0xFFF)
_DBL = _Font(_sheet("font_10x14_compressed.png"), 10, 16, 68, 16, 16, lambda v: v == 0xFFFF)
_BLD = _Font(_sheet("font_05x07_B_compressed.png"), 5, 8, 68, 7, 8, lambda v: v == 0xFF)


def _remap(c):
    if ord(",") <= c <= ord(":"):
        return c - ord(",") + 1
    if ord("A") <= c <= ord("Z"):
        return c - ord("A") + 16
    if ord("a") <= c <= ord("z"):
        return c - ord("a") + 42
    if c == ord("_"):
        return 4
    return None if c != ord(" ") else 0


def _pattern(c, flags):
    size = flags & 0xF00
    if size == DBLSIZE:
        r = _remap(c)
        return _DBL.glyphs[r or 0], 16, flags
    if size == 0 and flags & BOLD:
        r = _remap(c)
        if r is None:
            flags &= ~BOLD
        else:
            return _BLD.glyphs[r], 7, flags
    if size == TINSIZE:
        return _TIN.glyphs[c - 32], 5, flags
    if size == SMLSIZE:
        return _SML.glyphs[c - 32], 6, flags
    if size == MIDSIZE:
        return _MID.glyphs[c - 32], 12, flags
    return _STD.glyphs[c - 32], 7, flags


class LCD:
    def __init__(self):
        self.buf = [[0] * W for _ in range(H)]
        self.calls = 0

    # ------------------------------------------------------------ primitives
    def _pt(self, x, y, att):
        if 0 <= x < W and 0 <= y < H:
            if att & FORCE:
                self.buf[y][x] = 1
            elif att & ERASE:
                self.buf[y][x] = 0
            else:
                self.buf[y][x] ^= 1

    def clear(self):
        self.calls += 1
        self.buf = [[0] * W for _ in range(H)]

    def drawPoint(self, x, y, flags=0):
        self.calls += 1
        self._pt(x, y, flags)

    def _hline(self, x, y, w, pat, att):
        if y < 0 or y >= H or w == 0:
            return
        if w < 0:
            x, w = x + w + 1, -w
        if x + w <= 0 or x >= W:
            return
        if x < 0:
            w += x
            x = 0
        if x + w > W:
            w = W - x
        for i in range(w):
            if pat & 1:
                self._pt(x + i, y, att)
                pat = (pat >> 1) | 0x80
            else:
                pat >>= 1

    def drawFilledRectangle(self, x, y, w, h, flags=0):
        self.calls += 1
        pat = SOLID
        for i in range(y, y + h):
            self._hline(x, i, w, pat, flags)
            pat = (pat >> 1) + ((pat & 1) << 7)

    def drawRectangle(self, x, y, w, h, flags=0):
        self.calls += 1
        for i in range(w):
            self._pt(x + i, y, flags | FORCE if not flags & ERASE else flags)
            self._pt(x + i, y + h - 1, flags | FORCE if not flags & ERASE else flags)
        for j in range(1, h - 1):
            self._pt(x, y + j, flags | FORCE if not flags & ERASE else flags)
            self._pt(x + w - 1, y + j, flags | FORCE if not flags & ERASE else flags)

    def drawLine(self, x1, y1, x2, y2, pattern=SOLID, flags=0):
        """Only horizontal/vertical lines are used by the script."""
        self.calls += 1
        att = flags  # 0 -> XOR, like lcdMaskPoint
        if y1 == y2:
            pat = pattern
            for x in range(min(x1, x2), max(x1, x2) + 1):
                if pat & 1:
                    self._pt(x, y1, att)
                    pat = (pat >> 1) | 0x80
                else:
                    pat >>= 1
        elif x1 == x2:
            for y in range(min(y1, y2), max(y1, y2) + 1):
                if pattern == SOLID or (y % 2 == 0):
                    self._pt(x1, y, att)
        else:
            raise NotImplementedError

    # ------------------------------------------------------------ text
    def textWidth(self, s, flags=0):
        w = 0
        for ch in s:
            cols, _, _ = _pattern(ord(ch), flags)
            w += len(cols) + 1
        return w

    def _putchar(self, x, y, c, flags):
        cols, height, flags = _pattern(c, flags)
        inv = bool(flags & INVERS)
        sml = (flags & 0xF00) == SMLSIZE
        seq = []
        if inv and x != 0:
            seq.append((x - 1, 0))
        for i, v in enumerate(cols):
            seq.append((x + i, v))
        seq.append((x + len(cols), 0))
        for cx, b in seq:
            if not 0 <= cx < W:
                continue
            for j in range(-1, height + 1):
                if j < 0 or (j == height and not sml):
                    plot = False
                    if height >= 12:
                        continue
                    if j < 0 and not inv:
                        continue
                    if y + j < 0:
                        continue
                else:
                    plot = bool(b & (1 << j))
                if inv:
                    plot = not plot
                self._pt(cx, y + j, FORCE if plot else ERASE)
        return x + len(cols) + 1

    def drawText(self, x, y, s, flags=0):
        self.calls += 1
        if flags & RIGHT:
            x -= self.textWidth(s, flags)
        elif flags & CENTERED:
            x -= self.textWidth(s, flags) // 2
        for ch in s:
            x = self._putchar(x, y, ord(ch), flags)
        return x

    # ------------------------------------------------------------ output
    def image(self, scale=5, on=(236, 244, 255), off=(6, 8, 12), gap=True):
        img = Image.new("RGB", (W * scale, H * scale), off)
        px = img.load()
        g = 1 if (gap and scale >= 4) else 0
        for y in range(H):
            for x in range(W):
                if self.buf[y][x]:
                    for dy in range(scale - g):
                        for dx in range(scale - g):
                            px[x * scale + dx, y * scale + dy] = on
        return img

    def mono(self):
        """1:1 image, lit pixel = white (what the eye sees on the OLED)."""
        img = Image.new("L", (W, H), 0)
        px = img.load()
        for y in range(H):
            for x in range(W):
                if self.buf[y][x]:
                    px[x, y] = 255
        return img
