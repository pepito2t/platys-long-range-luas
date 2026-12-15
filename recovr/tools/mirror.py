"""Line-by-line Python port of the runtime in recovr.tpl.lua.

Used to (1) prove the Lua algorithm produces a correct QR for any coordinate
(compared to the reference encoder and decoded by OpenCV), (2) count the work
each phase does, and (3) render the layout for the PNG previews. Statements
keep the Lua order so a reviewer can diff them side by side.
"""
import math

import build
import edgetx_lcd as E

ORD, BASE, EXPS, LOGS, RS0, GEN_LOG = build.ORD, build.BASE, build.EXPS, build.LOGS, build.RS0, build.GEN_LOG
NS = ["0000", "1000", "0100", "1100", "0010", "1010", "0110", "1110",
      "0001", "1001", "0101", "1101", "0011", "1011", "0111", "1111"]
URL = build.URL.decode()
P, ND, NV, NE = build.P, build.ND, build.NV, build.E


def byte(s, i):  # Lua string.byte(s, i), 1-based
    return s[i - 1]


class Counter:
    """Counts the C calls each phase makes (the expensive part on the radio)."""

    def __init__(self):
        self.c = {}

    def __call__(self, name, n=1):
        self.c[name] = self.c.get(name, 0) + n


class QR:
    def __init__(self):
        self.V = [0] * (NV + 1)
        self.B = None
        self.Q = {}
        self.nQ = 0
        self.SS, self.SE, self.SI = {}, {}, {}
        self.gen = 0
        self.cnt = Counter()

    def encA(self, c):
        V, cnt = self.V, self.cnt
        m = len(c)
        V[1] = (m + P % 16) % 16 * 16 + 6
        prev = 13
        for i in range(1, m + 1):
            b = ord(c[i - 1]); cnt("byte")
            lo = b % 16
            V[i + 1] = prev * 16 + (b - lo) // 16
            prev = lo
        V[m + 2] = prev * 16
        pad = 236
        for i in range(m + 3, ND + 1):
            V[i] = pad
            pad = 253 - pad
        o = (m - 15) * NE
        e = [0] + list(RS0[o:o + NE]); cnt("byte")
        for i in range(2, ND + 1):
            f = V[i] ^ e[1]; cnt("bxor")
            if f == 0:
                e = [0] + e[2:NE + 1] + [0]
            else:
                l = byte(LOGS, f) + 1; cnt("byte")
                for j in range(1, NE):
                    e[j] = e[j + 1] ^ byte(EXPS, l + GEN_LOG[j - 1]); cnt("bxor"); cnt("byte")
                e[NE] = byte(EXPS, l + GEN_LOG[NE - 1]); cnt("byte")
        for j in range(NE):
            V[ND + 1 + j] = e[1 + j]

    def encB(self):
        V, cnt = self.V, self.cnt
        B = [None] + list(BASE); cnt("byte", 29)
        p = 1
        for i in range(1, NV + 1):
            b = V[i]
            kv = ORD[p - 1:p + 15]; cnt("byte")
            p += 16
            for bit, th in enumerate((128, 64, 32, 16, 8, 4, 2, 1)):
                if b >= th:
                    k, v = kv[2 * bit], kv[2 * bit + 1]
                    B[k] = B[k] + v - 8
                    b -= th
        self.B = B

    def encC(self):
        B, Q, SS, SE, SI, cnt = self.B, self.Q, self.SS, self.SE, self.SI, self.cnt
        self.gen += 1
        n, st = 0, self.gen * 32
        for o in range(0, 225, 8):
            s = "".join(NS[B[o + k]] for k in range(1, 9))
            i, y = 1, o * 16
            while True:
                j0 = s.find("1", i - 1); cnt("find")
                if j0 < 0:
                    break
                p = j0 + 1
                q = p
                while q < len(s) and s[q] == "1":
                    q += 1
                if SS.get(p) == st - 1 and SE.get(p) == q:
                    j = SI[p]
                    Q[j] += 524288
                else:
                    n += 1
                    Q[n] = 2 * p - 2 + y + 8192 * (q - p + 1) + 524288
                    SI[p], SE[p] = n, q
                SS[p] = st
                i = q + 2
            st += 1
        self.nQ = n
        self.B = None

    def encode(self, payload):
        assert payload.startswith(URL)
        self.encA(payload[len(URL):])
        self.encB()
        self.encC()

    def rects(self):
        out = []
        for i in range(1, self.nQ + 1):
            v = self.Q[i]
            x = v % 64; v = (v - x) // 64
            y = v % 64; v = (v - y) // 64
            w = v % 64
            out.append((x, y, w, (v - w) // 64))
        return out

    def matrix(self):
        """Module matrix from the rectangles (what ends up on screen)."""
        m = [[0] * 29 for _ in range(29)]
        for x, y, w, h in self.rects():
            for r in range(y // 2, (y + h) // 2):
                for c in range(x // 2, (x + w) // 2):
                    assert m[r][c] == 0, "overlapping rectangles"
                    m[r][c] = 1
        return m


def fcoord(v):
    s = ""
    if v < 0:
        s, v = "-", -v
    d = math.floor(v)
    f = math.floor((v - d) * 100000 + 0.5)
    if f > 99999:
        d, f = d + 1, 0
    return "%s%d.%05d" % (s, d, f)


def fdist(d):
    if d < 999.5:
        return "%dm" % math.floor(d + 0.5)
    if d < 9995:
        k = math.floor(d / 10 + 0.5)
        return "%d.%02dkm" % (k // 100, k % 100)
    if d < 99950:
        k = math.floor(d / 100 + 0.5)
        return "%d.%dkm" % (k // 10, k % 10)
    return "%dkm" % math.floor(d / 1000 + 0.5)


def fage(s):
    if s < 60:
        return "%ds" % s
    if s < 600:
        return "%dm%02ds" % (s // 60, s % 60)
    if s < 3600:
        return "%dm" % (s // 60)
    if s < 36000:
        return "%dh%02dm" % (s // 3600, (s // 60) % 60)
    return "%dh" % min(s // 3600, 9999)


def draw_vars(S, t):
    """Port of the top half of draw(): the strings the layout shows."""
    LA, LO, live = S.get("LA"), S.get("LO"), S.get("live", False)
    fix = LA is not None
    lost = fix and not live
    saved = S.get("saved")
    V = dict(lat="--", lon="--", dist="--", brg="", alt="--", age="",
             st=("LQ %d" % S.get("lq", 100)) if live else ("SAVED" if saved else ("LOST" if fix else "NO DATA")))
    if fix:
        V["lat"], V["lon"] = fcoord(LA), fcoord(LO)
        s = math.floor((t - S["tFix"]) / 100)
        V["age"] = saved or ("" if live and s == 0 else fage(s))
    if fix and S.get("HLA") is not None:
        dy = (LA - S["HLA"]) * 111195
        dl = LO - S["HLO"]
        if dl > 180:
            dl -= 360
        elif dl < -180:
            dl += 360
        dx = dl * 111195 * math.cos(S["HLA"] * 0.01745329)
        d = math.sqrt(dx * dx + dy * dy)
        V["dist"] = fdist(d)
        if 10 <= d < 1000000:          # no bearing past 1000 km: it would not fit
            ax, ay = abs(dx), abs(dy)
            ns, ew = ("N" if dy >= 0 else "S"), ("E" if dx >= 0 else "W")
            V["brg"] = ns if ax < 0.4142 * ay else (ew if ay < 0.4142 * ax else ns + ew)
    if S.get("DALT") is not None:
        h = math.floor(S["DALT"] + 0.5)
        sg = "+" if h > 0 else ("-" if h < 0 else "")
        h = abs(h)
        if h < 1000:
            V["alt"] = "%s%dm" % (sg, h)
        else:
            h = math.floor(h / 100 + 0.5)
            V["alt"] = "%s%d.%dk" % (sg, h // 10, h % 10)
    V["sats"] = "--" if saved else "%d" % S.get("SATS", 0)
    V["distb"] = V["dist"] if V["brg"] == "" else V["dist"] + " " + V["brg"]
    V.update(fix=fix, lost=lost, live=live, qr=S.get("qr", fix), aged=V["age"] != "")
    return V


FLAGS = dict(TIN=E.TINSIZE, SML=E.SMLSIZE, MID=E.MIDSIZE, DBL=E.DBLSIZE, INV=E.INVERS,
             RGT=E.RIGHT, BLD=E.BOLD, FRC=E.FORCE, ERS=E.ERASE)
PATS = dict(DOT=E.DOTTED, SOL=E.SOLID)


def _flags(expr):
    return 0 if expr == "0" else sum(FLAGS[k] for k in expr.split("+"))


def _parts(parts, V):
    return "".join(p[1:-1] if p.startswith("'") else V[p] for p in parts)


def run_ops(lcd, ops, V, qr, oled=True):
    qbg, qfg = (E.FORCE, E.ERASE) if oled else (E.ERASE, E.FORCE)
    for op in ops:
        k = op[0]
        if k == "qr":
            if V["qr"]:
                x0, y0 = op[1], op[2]
                lcd.drawFilledRectangle(x0 - 3, y0 - 3, 64, 64, qbg)
                for x, y, w, h in qr.rects():
                    lcd.drawFilledRectangle(x0 + x, y0 + y, w, h, qfg)
            else:
                run_ops(lcd, op[3], V, qr, oled)
        elif k == "t":
            lcd.drawText(op[1], op[2], _parts(op[3], V), _flags(op[4]))
        elif k == "f":
            lcd.drawFilledRectangle(*op[1:5], _flags(op[5]))
        elif k == "l":
            lcd.drawLine(*op[1:5], PATS[op[5]], _flags(op[6]))
        elif k == "if":
            run_ops(lcd, op[2] if V[op[1]] else op[3], V, qr, oled)


def render(S, t, qr=None, oled=True):
    lcd = E.LCD()
    V = draw_vars(S, t)
    if qr is None:
        qr = QR()
        if V["fix"]:
            qr.encode(URL + fcoord(S["LA"]) + "," + fcoord(S["LO"]))
    run_ops(lcd, build.LAYOUT, V, qr, oled)
    return lcd, V, qr
