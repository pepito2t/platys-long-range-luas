"""Runs the generated SCRIPTS/TELEMETRY/recovr.lua through simulated sessions.

The script itself is executed (by luasim, both EdgeTX number models), against
a mocked EdgeTX: getTime ticks, getFieldInfo/getValue with ELRS + Betaflight
sensors (GPS table, GAlt or Alt, Sats, FM), the 1 s telemetry timeout after the
last packet, and the lcd API drawn by the
pixel-exact edgetx_lcd emulator (integer arguments enforced like EdgeTX's
luaL_checkinteger on Lua 5.3).

Every screen the script draws is checked: no text overlaps another text, the
QR or the screen edge; at check points the strings shown (status, age, lat,
lon, distance + bearing, altitude, sats) are compared with ground truth from
the simulated world, the QR on the screen is decoded with OpenCV and must be
"maps.google.com/?q=<lat>,<lon>" of the shown coordinates. Work per run() call is counted for the CPU report.

    python test_scenarios.py            # all scenarios, both modes
    python test_scenarios.py -k flap    # scenarios whose name contains "flap"
"""
import math
import os
import random
import re
import sys
import time

import edgetx_lcd as E
import luasim
from luasim import Builtin, LuaError, Table
import mirror
from test_encoder import screen_decode

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "SCRIPTS", "TELEMETRY", "recovr.lua")
URL = "maps.google.com/?q="
M_PER_DEG = 111195.0
IDS = {"GPS": 21, "GAlt": 22, "Alt": 23, "Sats": 24, "FM": 25, "RQly": 26}
SAVE = "/SCRIPTS/TELEMETRY/recovr.dat"


class Fail(Exception):
    pass


# ======================================================================= world
class World:
    """What the quad is doing right now (ground truth)."""

    def __init__(self):
        self.link = False          # quad powered and in range
        self.sensors = ("GPS", "GAlt", "Sats", "FM", "RQly")
        self.lat = 0.0             # degrees; CRSF sends deg*1e7, EdgeTX keeps micro-degrees
        self.lon = 0.0
        self.galt = 0              # GPS altitude, whole metres (CRSF GPS frame)
        self.baro = 0.0            # baro altitude, prec 1
        self.sats = 0
        self.fm = "ACRO*"
        self.lq = 100              # ELRS uplink quality (RQly), %
        self.fix = False           # False: the GPS frame carries 0,0

    def raw(self):
        if not self.fix:
            return 0, 0
        return int(round(self.lat * 1e6)), int(round(self.lon * 1e6))


# ======================================================================= radio
class ScreenLCD(E.LCD):
    def __init__(self):
        super().__init__()
        self.rec = None

    def _pt(self, x, y, att):
        if self.rec is not None:
            self.rec.add((x, y))
        super()._pt(x, y, att)


class Radio:
    """One radio power-on: loads the script, calls init, then run/background."""

    def __init__(self, mode, world, sd, t0=0, pattern="both", seed=1, src=None):
        self.mode, self.world, self.sd, self.t = mode, world, sd, t0
        self.pattern = pattern
        self.rnd = random.Random(seed)
        self.lqrnd = random.Random(seed + 1000)   # LQ wobble, apart from the timing draws
        self.vm = vm = luasim.VM(mode)
        self.discovered = set()
        self.pkt = None            # last packet received: dict of sensor values
        self.t_pkt = -10 ** 9
        self.t_fix = None          # last time getValue(GPS) gave a usable fix
        self.seen = {}             # last value getValue returned per sensor
        self.seen_at_fix = {}      # sensor values at the last usable fix sample
        self.frames = 0
        self.frame = None
        self.files = {}
        self.writes = []           # times the save file was rewritten
        self.cpu = {}
        self.errors = []
        self._mock()
        src = src if src is not None else open(SCRIPT, encoding="latin-1").read()
        chunk = vm.load(src, "recovr.lua")
        ret = vm.call(chunk, [])[0]
        self.init, self.run, self.bg = (ret.h.get("init"), ret.h["run"], ret.h["background"])
        if self.init is not None:
            self._call(self.init, [], "init")

    # ------------------------------------------------------------- mocks
    def _mock(self):
        vm, G = self.vm, self.vm.G.h
        num = vm.num

        def B(name, fn):
            return Builtin(name, fn)

        def getTime():
            return num(self.t)

        def getFieldInfo(name):
            if name in self.discovered:
                return Table({"id": num(IDS[name]), "name": name, "desc": name})
            return None

        def getValue(src):
            sid = vm.checkint(src, 1, "getValue")
            name = {v: k for k, v in IDS.items()}.get(sid)
            streaming = self.t - self.t_pkt < 100           # TELEMETRY_TIMEOUT10ms
            if name is None or not streaming or name not in self.pkt:
                v = num(0)
            else:
                v = self.pkt[name]
                if name == "GPS":
                    la, lo = v
                    tb = Table({"lat": vm.flt(la * 0.000001), "lon": vm.flt(lo * 0.000001),
                                "pilot-lat": vm.flt(0), "pilot-lon": vm.flt(0)})
                    if (la, lo) != (0, 0):
                        self.t_fix = self.t
                        self.seen_at_fix = dict(self.pkt)
                    v = tb
                elif name in ("GAlt", "Sats", "RQly"):
                    v = num(int(v))
                elif name == "Alt":
                    v = vm.flt(v)
            self.seen[name] = v
            if name == "RQly" and self.frame is not None:   # the LQ this frame got
                self.frame["lq"] = self.pkt["RQly"] if streaming and "RQly" in self.pkt else 0
            return v

        def getDateTime():
            s = 14 * 3600 + 32 * 60 + self.t // 100
            return Table({"year": num(2026), "mon": num(12), "day": num(14),
                          "hour": num(s // 3600 % 24), "min": num(s // 60 % 60), "sec": num(s % 60)})

        for name, fn in (("getTime", getTime), ("getFieldInfo", getFieldInfo),
                         ("getValue", getValue), ("getDateTime", getDateTime)):
            G[name] = B(name, fn)

        for k in ("SMLSIZE", "MIDSIZE", "DBLSIZE", "INVERS", "RIGHT", "BOLD",
                  "FORCE", "ERASE", "DOTTED", "SOLID", "BLINK"):   # as B&W EdgeTX exports: no TINSIZE, no CENTERED
            G[k] = num(getattr(E, k))

        # lcd: arguments go through luaL_checkinteger like EdgeTX's lcd functions
        def ints(name, args, n):
            out = []
            for i in range(n):
                a = args[i] if i < len(args) else None
                out.append(0 if a is None else vm.checkint(a, i + 1, name))
            return out

        def l_clear(*a):
            self.lcd = ScreenLCD()
            self.frame = {"t": self.t, "texts": [], "shapes": [], "lcd": self.lcd,
                          "t_fix": self.t_fix, "at_fix": dict(self.seen_at_fix)}
            self.frames += 1

        def l_text(*a):
            x, y = ints("drawText", a, 2)
            s = vm.checkstr(a[2], 3, "drawText")
            fl = ints("drawText", a[3:], 1)[0] if len(a) > 3 else 0
            self.lcd.rec = set()
            self.lcd.drawText(x, y, s, fl)
            self.frame["texts"].append((x, y, s, fl, self.lcd.rec))
            self.lcd.rec = None

        def l_fill(*a):
            x, y, w, h = ints("drawFilledRectangle", a, 4)
            fl = ints("drawFilledRectangle", a[4:], 1)[0] if len(a) > 4 else 0
            self.lcd.drawFilledRectangle(x, y, w, h, fl)
            self.frame["shapes"].append(("fill", x, y, w, h))

        def l_line(*a):
            x1, y1, x2, y2, pat, fl = ints("drawLine", a, 6)
            self.lcd.rec = set()
            self.lcd.drawLine(x1, y1, x2, y2, pat, fl)
            self.frame["shapes"].append(("line", self.lcd.rec))
            self.lcd.rec = None

        L = Table()
        for name, fn in (("clear", l_clear), ("drawText", l_text),
                         ("drawFilledRectangle", l_fill), ("drawLine", l_line)):
            L.h[name] = B("lcd." + name, fn)
        G["lcd"] = L

        # io on the fake SD card (EdgeTX io: open/read/write/close, file is arg 1)
        IO = Table()
        handles = {}

        def io_open(path, mode="r"):
            path = vm.checkstr(path, 1, "open")
            mode = vm.checkstr(mode, 2, "open")
            if mode.startswith("r"):
                if path not in self.sd:
                    return None
                buf = [self.sd[path], 0]
            elif mode.startswith("w"):
                self.sd[path] = ""
                self.writes.append(self.t)
                buf = [None, 0]
            else:
                self.sd[path] = self.sd.get(path, "")
                buf = [None, 0]
            h = Table({"__file": path})
            handles[id(h)] = (path, mode, buf)
            return h

        def io_read(f, n=None):
            path, mode, buf = handles[id(f)]
            n = vm.checkint(n, 2, "read") if n is not None else 1
            data = buf[0][buf[1]:buf[1] + n]
            buf[1] += len(data)
            return data                                   # EdgeTX returns "" at EOF

        def io_write(f, *a):
            path, mode, buf = handles[id(f)]
            if mode.startswith("r"):
                return None
            self.sd[path] += "".join(vm.checkstr(x, i + 2, "write") for i, x in enumerate(a))
            return f

        def io_close(f):
            handles.pop(id(f), None)

        for name, fn in (("open", io_open), ("read", io_read), ("write", io_write), ("close", io_close)):
            IO.h[name] = B("io." + name, fn)
        G["io"] = IO

    # ------------------------------------------------------------- time
    def _call(self, fn, args, kind):
        vm = self.vm
        o0, c0 = vm.ops, sum(v for k, v in vm.ccalls.items() if not k.startswith("("))
        f0 = self.frames
        ph = self.peek("ph") if kind == "run" else None
        try:
            fn(*args)
        except LuaError as e:
            raise Fail("Lua error in %s() at t=%d: %s" % (kind, self.t, e))
        ops = vm.ops - o0
        cc = sum(v for k, v in vm.ccalls.items() if not k.startswith("(")) - c0
        tag = kind
        if kind == "run":
            tag = {1: "run+encA+R1", 2: "run+encR2", 3: "run+encB", 4: "run+encC1", 5: "run+encC2"}.get(ph, "run")
            if self.frames != f0:
                tag += "+draw"
        best = self.cpu.get(tag, (0, 0, 0))
        self.cpu[tag] = (max(best[0], ops), max(best[1], cc), best[2] + 1)

    def peek(self, name):
        c = luasim.upcell(self.run, name) or luasim.upcell(self.bg, name) or luasim.upcell(self.init, name)
        return None if c is None else c.v

    def tick(self, visible=True):
        """One Lua task cycle: telemetry arrives, then background and/or run."""
        w = self.world
        if w.link:
            for s in w.sensors:
                self.discovered.add(s)
            pk = {"GPS": w.raw(), "Sats": w.sats}
            if "GAlt" in w.sensors:
                pk["GAlt"] = w.galt
            if "Alt" in w.sensors:
                pk["Alt"] = round(w.baro, 1)
            if "FM" in w.sensors:
                pk["FM"] = w.fm
            if self.lqrnd.random() < 0.05:
                w.lq = self.lqrnd.choice((100, 100, 99, 87, 64, 31, 0))
            if "RQly" in w.sensors:
                pk["RQly"] = w.lq
            self.pkt = pk
            self.t_pkt = self.t
        if self.pattern == "both" or not visible:
            self._call(self.bg, [], "background")
        if visible:
            self._call(self.run, [self.vm.num(0)], "run")
        self.t += self.rnd.choice((2, 2, 3, 3, 5)) if self.rnd.random() > 0.01 else 30

    def hold(self, seconds, visible=True):
        end = self.t + int(seconds * 100)
        while self.t < end:
            self.tick(visible)

    def fly(self, seconds, lat=None, lon=None, galt=None, baro=None, visible=True):
        w = self.world
        a = (w.lat, w.lon, w.galt, w.baro)
        b = (a[0] if lat is None else lat, a[1] if lon is None else lon,
             a[2] if galt is None else galt, a[3] if baro is None else baro)
        t0, end = self.t, self.t + int(seconds * 100)
        while self.t < end:
            k = (self.t - t0) / (end - t0)
            w.lat = a[0] + (b[0] - a[0]) * k
            w.lon = a[1] + (b[1] - a[1]) * k
            w.galt = int(round(a[2] + (b[2] - a[2]) * k))
            w.baro = a[3] + (b[3] - a[3]) * k
            self.tick(visible)
        w.lat, w.lon, w.galt, w.baro = b
        self.tick(visible)                      # one packet exactly at the destination

    def jump(self, seconds):
        """Time passes with the script not called at all (radio busy / screen off)."""
        self.t += int(seconds * 100)


# ====================================================================== checks
def frame_layout(r):
    """Every text inside the screen, clear of the QR, the line and other texts."""
    fr = r.frame
    if fr is None:
        raise Fail("no frame drawn")
    texts = fr["texts"]
    lit_qr = any(s[0] == "fill" and s[3] == 64 for s in fr["shapes"])
    occupied = []
    for sh in fr["shapes"]:
        if sh[0] == "line":
            occupied.append(("dotted line", sh[1]))
    for x, y, s, fl, px in texts:
        for (px_, py_) in px:
            if not (0 <= px_ < 128 and 0 <= py_ < 64):
                raise Fail("text %r at (%d,%d) runs off the screen" % (s, x, y))
        if lit_qr and max(p[0] for p in px) >= 64:
            raise Fail("text %r overlaps the QR" % s)
        for name, other in occupied:
            hit = px & other
            if hit:
                raise Fail("text %r overlaps %s at %s" % (s, name, sorted(hit)[:3]))
        occupied.append(("text %r" % s, px))


def shown(r):
    """The strings on the last frame, by their place in the layout."""
    out = {"age": ""}
    for x, y, s, fl, px in r.frame["texts"]:
        key = {(0, 1): "st", (1, 1): "flag", (61, 1): "age", (61, 11): "lat", (61, 20): "lon",
               (61, 34): "dist", (61, 44): "alt", (61, 54): "sats"}.get((x, y))
        if key == "flag":                       # inverted: "LOST 2m05s", "SAVED 14:32", "NO DATA"
            out["st"], out["age"] = (s, "") if s == "NO DATA" else s.rsplit(" ", 1)
            out["inv"] = bool(fl & E.INVERS)
        elif key:
            out[key] = s
            if key == "st":
                out["inv"] = bool(fl & E.INVERS)
    return out


def _ulp32(v):
    return 2.0 ** (math.frexp(abs(v) or 1e-30)[1] - 24)


def coord_ok(s, true, mode):
    """Shown 5-decimal coordinate vs true degrees: correct rounding, +- the float32 grid."""
    if not re.fullmatch(r"-?\d{1,3}\.\d{5}", s):
        return False
    tol = 0.5e-5 + 1e-9 + (2 * _ulp32(true) if mode != "5.2" else 1e-9)
    return abs(float(s) - true) <= tol


def parse_dist(s):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(m|km)(?: (N|S|E|W|NE|NW|SE|SW))?", s)
    if not m:
        raise Fail("distance %r malformed" % s)
    v = float(m.group(1)) * (1000 if m.group(2) == "km" else 1)
    unit = 1 if m.group(2) == "m" else (10 if "." in m.group(1) and len(m.group(1).split(".")[1]) == 2
                                        else 100 if "." in m.group(1) else 1000)
    return v, unit, m.group(3) or ""


def octant(dx, dy):
    ax, ay = abs(dx), abs(dy)
    ns, ew = ("N" if dy >= 0 else "S"), ("E" if dx >= 0 else "W")
    return ns if ax < 0.4142 * ay else (ew if ay < 0.4142 * ax else ns + ew)


def near_octant_edge(dx, dy):
    ang = math.degrees(math.atan2(dy, dx)) % 45
    return min(abs(ang - 22.5), abs(ang - 22.5 - 45), abs(ang + 22.5)) < 1.5


def check(r, status, home=None, alt=None, sats=None, lat=None, lon=None,
          dist=None, qr=True, note="", fix=None, age=None):
    """Compare the last frame with what the pilot must see.

    status: LIVE (a quad is linked, with or without a fix), LOST (link gone, last
    fix kept), SAVED (radio rebooted, fix read from the SD card), NO DATA.
    fix: False for LIVE without a position yet (QR area says NO FIX).
    home: (lat, lon) of the take-off point, or None when no distance can be known.
    alt: expected altitude above home in metres (None: "--").
    lat/lon: expected position (defaults: the last fix the radio received).
    age: expected age text (SAVED: the "hh:mm" of the save).
    """
    where = " [%s t=%.1fs]" % (note, r.t / 100)
    if r.frame is None or r.t - r.frame["t"] > 140:
        raise Fail("screen not redrawn for >1.4 s" + where)
    frame_layout(r)
    v = shown(r)
    mode = r.mode
    want_st = "LQ %d" % r.frame.get("lq", 0) if status == "LIVE" else status   # LIVE shows the LQ
    if v.get("st") != want_st:
        raise Fail("status %r, expected %r%s" % (v.get("st"), want_st, where))
    if v["inv"] != (status != "LIVE"):
        raise Fail("status %s inverted=%s%s" % (status, v["inv"], where))
    if status == "SAVED" and lat is None:
        raise Fail("test bug: SAVED needs lat/lon" + where)
    fix = status in ("LOST", "SAVED") or (status == "LIVE" and fix is not False)
    if not fix:
        words = [s for x, y, s, fl, px in r.frame["texts"] if x >= 64]
        want = ["NO", "FIX" if status == "LIVE" else "GPS"]
        if words != want:
            raise Fail("QR area shows %r, expected %r%s" % (words, want, where))
        for k in ("lat", "lon", "dist", "alt"):
            if v[k] != "--":
                raise Fail("%s shows %r without a fix%s" % (k, v[k], where))
        if v["age"] != "":
            raise Fail("age %r without a fix%s" % (v["age"], where))
    else:
        if lat is None:
            la, lo = r.frame["at_fix"]["GPS"]
            lat, lon = la * 1e-6, lo * 1e-6
        if not coord_ok(v["lat"], lat, mode) or not coord_ok(v["lon"], lon, mode):
            raise Fail("position %s,%s expected %.6f,%.6f%s" % (v["lat"], v["lon"], lat, lon, where))
        want = age
        if not want:
            secs = (r.frame["t"] - r.frame["t_fix"]) // 100
            want = "" if status == "LIVE" and secs == 0 else mirror.fage(secs)
        if v["age"] != want:
            raise Fail("age %r expected %r%s" % (v["age"], want, where))
        if home is None:
            if v["dist"] != "--":
                raise Fail("dist %r but no home expected%s" % (v["dist"], where))
        else:
            dy = (lat - home[0]) * M_PER_DEG
            dl = lon - home[1]
            dl = dl - 360 if dl > 180 else dl + 360 if dl < -180 else dl
            dx = dl * M_PER_DEG * math.cos(math.radians(home[0]))
            d = math.hypot(dx, dy)
            got, unit, brg = parse_dist(v["dist"])
            if abs(got - d) > unit / 2 + 1.5:
                raise Fail("dist %r, true %.1f m%s" % (v["dist"], d, where))
            if d >= 11 and not near_octant_edge(dx, dy) and brg != octant(dx, dy):
                raise Fail("bearing %r expected %r%s" % (brg, octant(dx, dy), where))
            if d < 9 and brg:
                raise Fail("bearing %r shown under 10 m%s" % (brg, where))
    if alt is None:
        if v["alt"] != "--":
            raise Fail("alt %r expected --%s" % (v["alt"], where))
    else:
        m = re.fullmatch(r"([+-]?)(\d+)m", v["alt"])
        if not m:
            raise Fail("alt %r malformed (expected ~%+d m)%s" % (v["alt"], alt, where))
        got = int(m.group(2)) * (-1 if m.group(1) == "-" else 1)
        if abs(got - alt) > 1 or (got > 0) != (m.group(1) == "+"):
            raise Fail("alt %r expected %+d m%s" % (v["alt"], alt, where))
    if sats is not None and v["sats"] != sats:
        raise Fail("sats %r expected %r%s" % (v["sats"], sats, where))
    if fix and qr:
        data = screen_decode(r.frame["lcd"])
        exact = data == URL + v["lat"] + "," + v["lon"]
        if not exact:
            # LIVE: the QR is only rebuilt once the quad moved > REENC_M (3 m); LOST: exact
            m = re.fullmatch(re.escape(URL) + r"(-?\d+\.\d{5}),(-?\d+\.\d{5})", data or "")
            if status != "LIVE" or not m:
                raise Fail("QR decodes to %r, screen shows %s,%s%s" % (data, v["lat"], v["lon"], where))
            dy = (float(m.group(1)) - float(v["lat"])) * M_PER_DEG
            dx = (float(m.group(2)) - float(v["lon"])) * M_PER_DEG * math.cos(math.radians(float(v["lat"])))
            if abs(dx) > 3 + 1.2 or abs(dy) > 3 + 1.2:
                raise Fail("live QR %r is %.1f m from the shown position%s" % (data, math.hypot(dx, dy), where))
    return v


# =================================================================== scenarios
HOME = (45.501234, -73.567891)          # a field near Montreal
GALT0 = 52


def boot(mode, sd, world=None, **kw):
    return Radio(mode, world or World(), sd, **kw)


def at(lat, lon, dn, de):
    """Point dn metres north and de metres east of lat, lon."""
    return (lat + dn / M_PER_DEG, lon + de / (M_PER_DEG * math.cos(math.radians(lat))))


def take_off_field(r, pos=HOME, galt=GALT0, sats=10):
    w = r.world
    w.link, w.fix, w.sats, w.fm = True, True, sats, "ACRO*"
    w.lat, w.lon, w.galt, w.baro = pos[0], pos[1], galt, 0.0


def save_file(r):
    """The save file as (lat, lon, home or None, alt, "hh:mm"), or None."""
    txt = r.sd.get(SAVE)
    if txt is None:
        return None
    f = txt.split(" ")
    if len(f) != 6 or not re.fullmatch(r"\d\d:\d\d", f[5]):
        raise Fail("save file malformed: %r" % txt)
    home = (float(f[2]), float(f[3]))
    return float(f[0]), float(f[1]), (None if home == (0.0, 0.0) else home), int(f[4]), f[5]


def hhmm(t):
    s = 14 * 3600 + 32 * 60 + t // 100          # the getDateTime mock
    return "%02d:%02d" % (s // 3600 % 24, s // 60 % 60)


def check_saved(r, lat, lon, home, alt, note):
    f = save_file(r)
    if f is None:
        raise Fail("no save file [%s]" % note)
    if abs(f[0] - lat) > 6e-6 or abs(f[1] - lon) > 6e-6:
        raise Fail("save file holds %.5f,%.5f, expected %.5f,%.5f [%s]" % (f[0], f[1], lat, lon, note))
    if (home is None) != (f[2] is None) or (home and (abs(f[2][0] - home[0]) > 6e-6
                                                       or abs(f[2][1] - home[1]) > 6e-6)):
        raise Fail("save file home %r, expected %r [%s]" % (f[2], home, note))
    if alt is not None and abs(f[3] - alt) > 1:
        raise Fail("save file alt %d, expected %d [%s]" % (f[3], alt, note))
    return f


def sc_first_flight_crash_new_quad(mode, pattern):
    """The whole story: bench, no fix, fix, arm, fly, crash, battery out, new quad."""
    w = World()
    sd = {}
    r = boot(mode, sd, w, pattern=pattern)
    r.hold(2)
    check(r, "NO DATA", sats="0", note="radio on, no quad, no save file")
    w.link, w.fix, w.sats = True, False, 0
    r.hold(3)
    check(r, "LIVE", fix=False, sats="0", note="quad on, GPS cold")
    w.sats = 3
    r.hold(1)
    check(r, "LIVE", fix=False, sats="3", note="cold, satellites coming in")
    if SAVE in sd:
        raise Fail("save file written without a fix")
    w.fix, w.sats, w.lat, w.lon, w.galt = True, 4, HOME[0], HOME[1], GALT0
    r.hold(6.5)
    check(r, "LIVE", sats="4", note="first fix, 4 sats: not a home yet")
    check_saved(r, HOME[0], HOME[1], None, 0, "first fix saved")
    w.sats = 11
    r.hold(6)
    check(r, "LIVE", sats="11", note="11 sats, disarmed: no home until armed")
    w.fm = "ACRO"
    r.hold(1)
    check(r, "LIVE", home=HOME, alt=0, sats="11", note="armed: home set")
    tgt = at(HOME[0], HOME[1], 560, 580)
    n0 = len(r.writes)
    t0 = r.t
    r.fly(45, tgt[0], tgt[1], GALT0 + 120)
    nw = len(r.writes) - n0
    if not 45 / 5 - 1 <= nw <= 45 / 5 + 1:
        raise Fail("%d saves in a 45 s flight (one per 5 s expected)" % nw)
    if min(b - a for a, b in zip(r.writes[n0:], r.writes[n0 + 1:])) < 500:
        raise Fail("saves closer than 5 s")
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=120, sats="11", note="hovering 800 m NE")
    crash = at(HOME[0], HOME[1], 610, 655)
    r.fly(4, crash[0], crash[1], GALT0 - 24)
    r.hold(1)                                    # on the ground, still armed for a moment
    w.fm = "ACRO*"
    r.hold(0.5)
    check_saved(r, crash[0], crash[1], HOME, -24, "saved at disarm")
    r.hold(7)
    check(r, "LIVE", home=HOME, alt=-24, sats="11", note="crashed and disarmed")
    w.link = False
    r.hold(65)
    v = check(r, "LOST", home=HOME, alt=-24, sats="11", lat=crash[0], lon=crash[1], note="battery out 65 s")
    if not re.fullmatch(r"1m0\ds", v["age"]):
        raise Fail("age after 65 s is %r" % v["age"])
    # another quad (or the same one, repaired) plugged in at the field: GPS still cold
    new = at(HOME[0], HOME[1], 40, -30)
    take_off_field(r, pos=new)
    w.fix, w.sats = False, 2
    r.hold(4)
    check(r, "LIVE", fix=False, sats="2", note="new quad linked, no fix: the crash is wiped")
    check_saved(r, crash[0], crash[1], HOME, -24, "file kept until the new quad has a fix")
    w.fix, w.sats = True, 10
    r.hold(6.5)
    check(r, "LIVE", sats="10", note="new quad's first fix: no home until armed")
    check_saved(r, new[0], new[1], None, 0, "file replaced at the first fix")
    w.fm = "ACRO"
    r.hold(1)
    check(r, "LIVE", sats="10", home=new, alt=0, note="new quad armed: new home")
    return r


def crash_far(r, w, crash_alt=-24):
    """Arm at HOME, fly 900 m out, crash, disarm. Returns the crash spot."""
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    crash = at(HOME[0], HOME[1], 610, 655)
    r.fly(40, *at(HOME[0], HOME[1], 560, 580), galt=GALT0 + 100)
    r.fly(5, crash[0], crash[1], GALT0 + crash_alt)
    r.hold(1)
    w.fm = "ACRO*"
    r.hold(3)
    return crash


def sc_radio_off_between_flights(mode, pattern):
    """Crash, battery out, radio switched off. Radio on: SAVED. Any quad linked: LIVE, wiped."""
    w = World()
    sd = {}
    r = boot(mode, sd, w, pattern=pattern)
    crash = crash_far(r, w)
    w.link = False
    r.hold(3)
    t_save = r.writes[-1]
    r.jump(1800)                                 # radio off for half an hour
    r2 = boot(mode, sd, w, t0=r.t, pattern=pattern)
    r2.hold(2)
    check(r2, "SAVED", home=HOME, alt=-24, sats="--", lat=crash[0], lon=crash[1], age=hhmm(t_save),
          note="radio back on, no quad")
    # the radio is off again and back on: same file, same screen
    r3 = boot(mode, sd, w, t0=r2.t + 500, pattern=pattern)
    r3.hold(2)
    check(r3, "SAVED", home=HOME, alt=-24, sats="--", lat=crash[0], lon=crash[1], age=hhmm(t_save),
          note="second reboot")
    # a different quad, GPS cold
    spot = at(HOME[0], HOME[1], -20, 80)
    take_off_field(r3, pos=spot, galt=GALT0 + 1)
    w.fix, w.sats = False, 0
    r3.hold(0.6)
    check(r3, "LIVE", fix=False, sats="0", note="quad plugged, cold: SAVED gone at once")
    r3.hold(30)
    check(r3, "LIVE", fix=False, sats="0", note="still cold 30 s later")
    check_saved(r3, crash[0], crash[1], HOME, -24, "file untouched while no fix")
    w.fix, w.sats = True, 8
    r3.hold(6)
    check(r3, "LIVE", sats="8", note="fix: no home until armed, old home is gone")
    check_saved(r3, spot[0], spot[1], None, 0, "file replaced")
    w.fm = "ACRO"
    r3.hold(1)
    r3.fly(10, *at(spot[0], spot[1], 0, 150), galt=GALT0 + 21)
    r3.hold(6)
    check(r3, "LIVE", home=spot, alt=20, note="flight 2: home where it armed")
    return r, r2, r3


def sc_radio_off_crash_hunt(mode, pattern):
    """Radio rebooted after a crash; the crashed quad (still powered) links again on the hike."""
    w = World()
    sd = {}
    r = boot(mode, sd, w, pattern=pattern)
    crash = crash_far(r, w, crash_alt=-30)
    w.link = False                               # out of range behind the hill
    r.hold(2)
    r2 = boot(mode, sd, w, t0=r.t + 300, pattern=pattern)
    r2.hold(3)
    check(r2, "SAVED", home=HOME, alt=-30, sats="--", lat=crash[0], lon=crash[1], age=hhmm(r.writes[-1]),
          note="radio rebooted on the hike")
    w.link = True                                # walked closer: same quad, same fix
    r2.hold(3)
    check(r2, "LIVE", sats="10", note="the crashed quad links: live position, home unknown")
    return r, r2


def sc_radio_off_in_flight(mode, pattern):
    """Radio switched off (or rebooted) with the quad in the air."""
    w = World()
    sd = {}
    r = boot(mode, sd, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(30, *at(HOME[0], HOME[1], 300, -200), galt=GALT0 + 50)
    last = r.writes[-1]
    pos = (w.lat, w.lon)
    w.link = False                               # radio off: no packet reaches it any more
    r2 = boot(mode, sd, World(), t0=r.t + 200, pattern=pattern)
    r2.hold(2)
    f = save_file(r2)
    if abs(f[0] - pos[0]) * M_PER_DEG > 5 * 20 or r.t - last > 520:
        raise Fail("save file %.1f s old at power off" % ((r.t - last) / 100))
    check(r2, "SAVED", home=HOME, sats="--", lat=f[0], lon=f[1], alt=f[3], age=f[4],
          note="rebooted, quad still flying")
    # it is back on in 2 s: the quad never disarmed. First FM seen is armed: no home
    w.link = True
    r2.world = w
    r2.fly(10, *at(HOME[0], HOME[1], 350, -250), galt=GALT0 + 60)
    r2.hold(6)
    check(r2, "LIVE", note="armed at first sight after a reboot: no home, no altitude")
    w.fm = "ACRO*"
    r2.hold(3)
    w.fm = "ACRO"
    r2.hold(1)
    check(r2, "LIVE", home=at(HOME[0], HOME[1], 350, -250), alt=0, note="disarm + arm: new home")
    return r, r2


def sc_radio_kept_on_between_flights(mode, pattern):
    """Land, disarm, unplug, plug a fresh pack 200 m away (cold GPS): wiped, new home at arm."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(20, *at(HOME[0], HOME[1], 300, 0), galt=GALT0 + 40)
    r.fly(20, HOME[0], HOME[1], GALT0)
    r.hold(1)
    w.fm = "ACRO*"
    r.hold(2)
    w.link = False
    r.hold(20)
    check(r, "LOST", home=HOME, alt=0, note="landed, battery out")
    spot = at(HOME[0], HOME[1], 0, 200)
    take_off_field(r, pos=spot, galt=GALT0 + 3)
    w.fix, w.sats = False, 1
    r.hold(3)
    check(r, "LIVE", fix=False, sats="1", note="fresh pack, GPS cold")
    w.fix, w.sats = True, 9
    r.hold(6)
    check(r, "LIVE", sats="9", note="fresh pack, fix, disarmed: no home")
    w.fm = "ACRO"
    r.hold(1)
    r.fly(10, *at(spot[0], spot[1], 100, 0), galt=GALT0 + 3 + 30)
    r.hold(6)
    check(r, "LIVE", home=spot, alt=30, note="flight 2 from the new spot")
    return r


def sc_bad_save_files(mode, pattern):
    """Corrupt, truncated or hostile save files: no error, sane screen."""
    cases = [
        ("", None), ("garbage", None), ("1 2 3", None), ("\0\0\0\0\0\0", None),
        ("nan nan 0 0 0 12:00", None), ("inf -inf 0 0 0 12:00", None),
        ("91 0 0 0 0 12:00", None), ("0 181 0 0 0 12:00", None), ("0 0 0 0 0 12:00", None),
        ("1e999 0 0 0 0 12:00", None), ("0x10 0x10 0 0 0 12:00", (16.0, 16.0)),
        ("45.5 -73.5 0 0 12 12:00", (45.5, -73.5)),
        ("45.5 -73.5 45.49 -73.5 nan zz:zz", (45.5, -73.5)),
        ("45.5 -73.5 99 -73.5 1e9 1:2", (45.5, -73.5)),
        ("45.5 -73.5 45.4 -73.4 -7 12:00" + "x" * 400, (45.5, -73.5)),
        ("-45.12345 170.00001 -45.12 170 3000000000 23:59", (-45.12345, 170.00001)),
    ]
    rs = []
    for txt, want in cases:
        sd = {SAVE: txt}
        r = boot(mode, sd, World(), pattern=pattern)
        r.hold(2)
        note = "file %r" % txt[:40]
        if want is None:
            check(r, "NO DATA", sats="0", note=note)
        else:
            v = shown(r)
            if v["st"] != "SAVED" or not coord_ok(v["lat"], want[0], mode) or not coord_ok(v["lon"], want[1], mode):
                raise Fail("%s: shows %r" % (note, v))
            frame_layout(r)
        rs.append(r)
    return rs


def fc_story(mode, pattern, bench, armed, fs, crashed, turtle, ready):
    """Bench (disarmed strings), arm, fly with mode changes and a failsafe, crash and
    disarm, turtle re-arm: home only at arm, altitude frozen while disarmed."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r, sats=12)
    for fm in bench:
        w.fm = fm
        w.galt = GALT0 + 2                       # altitude drifts on the bench: ignored
        r.hold(3)
        check(r, "LIVE", sats="12", note="bench %r: disarmed, no home" % fm)
    w.galt = GALT0
    w.fm = armed[0]
    r.hold(1)
    check(r, "LIVE", home=HOME, alt=0, note="armed %r: home" % armed[0])
    far = at(HOME[0], HOME[1], 400, -300)
    r.fly(20, far[0], far[1], GALT0 + 70)
    for fm in armed[1:] + [fs]:
        w.fm = fm
        r.fly(3, galt=w.galt + 5)
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=70 + 5 * len(armed), note="still armed after %r" % fs)
    w.fm = armed[0]
    crash = at(HOME[0], HOME[1], 450, -320)
    r.fly(4, crash[0], crash[1], GALT0 + 9)
    r.hold(1)
    w.fm = crashed
    r.hold(2)
    w.galt = GALT0 + 40                          # disarmed: whatever the FC sends now
    r.hold(4)
    check(r, "LIVE", home=HOME, alt=9, note="crashed, disarmed %r" % crashed)
    w.fm, w.galt = turtle, 0                     # turtle re-arm: FC re-zeroes altitude
    r.hold(2)
    w.galt = 1
    r.hold(2)
    w.fm = ready
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=10, note="after turtle %r" % turtle)
    w.link = False
    r.hold(5)
    check(r, "LOST", home=HOME, alt=10, note="battery out")
    return r


def sc_betaflight_new_suffixes(mode, pattern):
    """Betaflight 4.5+: '!' arming disabled, '?' rescue not ready, '*' ready; "!FS!" both."""
    return fc_story(mode, pattern, bench=["ACRO!", "!FS!", "ANGL?", "ACRO*"],
                    armed=["ACRO", "ANGL", "POSH", "ALTH"], fs="!FS!", crashed="ANGL!",
                    turtle="ACRO", ready="ACRO*")


def sc_inav_flight_modes(mode, pattern):
    """INAV: disarmed is "WAIT", "!ERR" or "OK" with no suffix; armed modes are plain."""
    return fc_story(mode, pattern, bench=["WAIT", "!ERR", "OK"],
                    armed=["ACRO", "ANGL", "HOLD", "RTH", "CRUZ"], fs="!FS!", crashed="OK",
                    turtle="TURT", ready="OK")


def sc_turtle_after_crash(mode, pattern):
    """Crash far away, disarm, turtle re-arm: home and altitude must not move."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    far = at(HOME[0], HOME[1], -900, 300)
    r.fly(40, far[0], far[1], GALT0 + 80)
    r.fly(3, galt=GALT0 + 12)
    r.hold(1)
    w.fm = "ACRO*"
    r.hold(3)
    check(r, "LIVE", home=HOME, alt=12, note="crashed on a hill")
    w.fm, w.galt = "ACRO", 0                     # turtle: BF re-zeroes altitude at arm
    r.hold(2)
    w.galt = 1
    r.hold(2)
    w.fm = "ACRO*"
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=13, note="after turtle")
    return r


def sc_flapping_link_then_crash(mode, pattern):
    """Link drops in the air, comes back still armed, then crash + turtle: home must stay."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    far = at(HOME[0], HOME[1], 700, -700)
    r.fly(30, far[0], far[1], GALT0 + 90)
    w.link = False
    r.fly(4, *at(HOME[0], HOME[1], 760, -760))   # out of range for 4 s
    check(r, "LOST", home=HOME, alt=90, note="link lost mid-air", qr=False)
    w.link = True
    crash = at(HOME[0], HOME[1], 800, -790)
    r.fly(5, crash[0], crash[1], GALT0 + 5)
    r.hold(1)
    w.fm = "ACRO*"
    r.hold(3)
    check(r, "LIVE", home=HOME, alt=5, note="crash after link came back", qr=False)
    w.fm, w.galt = "ACRO", 0
    r.hold(2)
    w.fm = "ACRO*"
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=5, note="turtle after a link flap")
    return r


def sc_disarm_during_outage(mode, pattern):
    """Link lost armed, quad crashes and disarms out of range, user walks closer, turtles."""
    w = World()
    sd = {}
    r = boot(mode, sd, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(40, *at(HOME[0], HOME[1], 1500, 200), galt=GALT0 + 60)
    w.link = False
    crash = at(HOME[0], HOME[1], 1560, 230)
    r.fly(5, crash[0], crash[1], GALT0 + 2)
    w.fm = "ACRO*"
    r.hold(60)
    v = check(r, "LOST", home=HOME, alt=60, note="lost in the air", qr=True)
    # the radio reboots now: the file must hold the very last packet, not one 5 s older
    rb = boot(mode, sd, World(), t0=r.t, pattern=pattern)
    rb.hold(2)
    la, lo = r.frame["at_fix"]["GPS"]
    check(rb, "SAVED", home=HOME, alt=60, sats="--", lat=la * 1e-6, lon=lo * 1e-6,
          age=hhmm(r.writes[-1]), note="radio rebooted while the quad is lost")
    w.link = True
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=60, note="walked closer: link back, disarmed")
    w.fm, w.galt = "ACRO", 0
    r.hold(2)
    w.fm = "ACRO*"
    r.hold(6)
    check(r, "LIVE", home=HOME, note="turtle", alt=60)
    return r


def sc_lost_in_air_new_pack_at_field(mode, pattern):
    """Lost in the air, never came back; pilot fetches it, plugs a fresh pack at the field."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(30, *at(HOME[0], HOME[1], 1200, 900), galt=GALT0 + 80)
    w.link = False
    r.jump(1800)
    r.hold(2)
    take_off_field(r, pos=at(HOME[0], HOME[1], 5, 5), galt=0)   # newer BF: altitude 0 on the bench
    r.hold(6)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(10, galt=25)
    r.hold(6)
    check(r, "LIVE", home=at(HOME[0], HOME[1], 5, 5), alt=25, note="flight with the fresh pack")
    return r


def sc_no_fm_sensor(mode, pattern):
    """No FM sensor: the first fix with 6+ sats is home."""
    w = World()
    w.sensors = ("GPS", "GAlt", "Sats")
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r, sats=5)
    r.hold(3)
    check(r, "LIVE", sats="5", note="5 sats")
    w.sats = 7
    r.hold(3)
    check(r, "LIVE", home=HOME, alt=0, sats="7", note="7 sats: home")
    r.fly(20, *at(HOME[0], HOME[1], -250, -250), galt=GALT0 + 33)
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=33, sats="7", note="flying SW")
    return r


def sc_baro_alt_only(mode, pattern):
    """Only the baro 'Alt' sensor (float, prec 1)."""
    w = World()
    w.sensors = ("GPS", "Alt", "Sats", "FM")
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    w.baro = 0.3
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(15, *at(HOME[0], HOME[1], 150, 0), baro=47.6)
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=47, note="baro altitude")
    r.fly(5, baro=-3.4)
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=-4, note="below take-off")
    return r


def sc_gps_glitch(mode, pattern):
    """A 0,0 frame mid-flight and a GPS that loses the fix: the last good fix stays."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(10, *at(HOME[0], HOME[1], 0, 120))
    w.fix = False
    r.hold(3)
    check(r, "LIVE", home=HOME, alt=0, note="fix lost, link alive")
    w.fix = True
    r.hold(6)
    check(r, "LIVE", home=HOME, alt=0, note="fix back")
    return r


WORLD_SPOTS = [
    ("Sydney", (-33.856784, 151.215297), (-400, -900)),
    ("Ushuaia", (-54.801912, -68.302951), (2500, 2500)),
    ("Reykjavik", (64.146582, -21.942635), (30000, -12000)),
    ("Greenwich", (51.477928, -0.001545), (0, 200)),          # crosses 0 longitude
    ("Equator", (0.000500, 32.000000), (-120, 0)),            # crosses 0 latitude
    ("Fiji east", (-16.5, 179.99950), (0, 150)),              # crosses the antimeridian
    ("Fiji west", (-16.5, -179.99950), (0, -150)),
    ("North pole", (89.99000, 10.0), (500, 0)),
]


def sc_world(mode, pattern):
    """Southern, western, both hemispheres, 0/0 crossings, antimeridian, near the pole."""
    rs = []
    for name, home, (dn, de) in WORLD_SPOTS:
        w = World()
        r = boot(mode, {}, w, pattern=pattern)
        take_off_field(r, pos=home)
        r.hold(3)
        w.fm = "ACRO"
        r.hold(1)
        dest = at(home[0], home[1], dn, de)
        dest = (min(dest[0], 89.99999), (dest[1] + 180) % 360 - 180)
        r.fly(20, dest[0], dest[1], GALT0 + 10)
        r.hold(6)
        check(r, "LIVE", home=home, alt=10, note=name)
        w.link = False
        r.hold(3)
        check(r, "LOST", home=home, alt=10, note=name + " lost", qr=False)
        rs.append(r)
    return rs


def sc_long_wait(mode, pattern):
    """Screen off for hours, then shown: age formats and layout."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    r.hold(3)
    w.fm = "ACRO"
    r.hold(1)
    r.fly(10, *at(HOME[0], HOME[1], 50, 50), galt=GALT0 + 5)
    w.link = False
    for secs, want in ((50, r"\d+s"), (60, r"\dm\d\ds"), (3400, r"5\dm"), (200, r"1h0\dm"),
                       (30000, r"9h\d\dm"), (400000, r"12\dh")):
        r.hold(1, visible=False)
        r.jump(secs)
        r.hold(1.2, visible=True)
        v = check(r, "LOST", home=HOME, alt=5, note="after %d s" % secs, qr=False)
        if not re.fullmatch(want, v["age"]):
            raise Fail("age %r after %d s" % (v["age"], secs))
    return r


def sc_screen_hidden_in_flight(mode, pattern):
    """Whole flight with the screen on another page; page opened after the crash."""
    w = World()
    r = boot(mode, {}, w, pattern=pattern)
    take_off_field(r)
    r.hold(3, visible=False)
    w.fm = "ACRO"
    r.hold(1, visible=False)
    crash = at(HOME[0], HOME[1], -300, 1300)
    r.fly(40, crash[0], crash[1], GALT0 - 8, visible=False)
    w.fm = "ACRO*"
    r.hold(2, visible=False)
    w.link = False
    r.hold(30, visible=False)
    r.hold(1.5)
    check(r, "LOST", home=HOME, alt=-8, lat=crash[0], lon=crash[1], note="page opened after the crash")
    return r


def sc_fuzz(mode, pattern, steps=1500, seed=7):
    """Random links, fixes, arming, odd FM strings and positions: no error, sane layout."""
    rnd = random.Random(seed)
    w = World()
    sd = {}
    r = boot(mode, sd, w, pattern=pattern, seed=seed)
    fms = ["ACRO", "ACRO*", "ANGL", "STAB*", "!FS!", "!ERR*", "", "*", "WAIT", "AIR", "RTH", "HOR*",
           "ACRO!", "ANGL?", "POSH", "ALTH", "OK", "!ERR", "HOLD", "TURT", "WAIT*"]
    for i in range(steps):
        k = rnd.random()
        if k < 0.05:
            w.link = not w.link
        elif k < 0.08:
            w.fix = not w.fix
        elif k < 0.16:
            w.fm = rnd.choice(fms)
        elif k < 0.20:
            w.sats = rnd.randint(0, 30)
        elif k < 0.25:
            w.lat, w.lon = rnd.uniform(-90, 90), rnd.uniform(-180, 180)
        elif k < 0.30:
            w.galt = rnd.randint(-500, 9000)
        elif k < 0.31:
            r = Radio(mode, w, sd, t0=r.t, pattern=pattern, seed=i)     # reboot
        elif k < 0.32:
            r.jump(rnd.choice((5, 70, 4000)))
        elif k < 0.33:
            w.sensors = rnd.choice((("GPS", "GAlt", "Sats", "FM", "RQly"), ("GPS", "Alt", "Sats"), ("GPS",)))
        else:
            w.lat = max(-90, min(90, w.lat + rnd.uniform(-1e-4, 1e-4)))
            w.lon = (w.lon + rnd.uniform(-1e-4, 1e-4) + 180) % 360 - 180
        r.hold(rnd.choice((0.05, 0.3, 1.2)), visible=rnd.random() > 0.2)
        if r.frame is not None:
            frame_layout(r)
    return r


SCENARIOS = [
    ("first_flight_crash_new_quad", sc_first_flight_crash_new_quad),
    ("betaflight_new_suffixes", sc_betaflight_new_suffixes),
    ("inav_flight_modes", sc_inav_flight_modes),
    ("turtle_after_crash", sc_turtle_after_crash),
    ("flapping_link_then_crash", sc_flapping_link_then_crash),
    ("disarm_during_outage", sc_disarm_during_outage),
    ("radio_kept_on_between_flights", sc_radio_kept_on_between_flights),
    ("radio_off_between_flights", sc_radio_off_between_flights),
    ("radio_off_crash_hunt", sc_radio_off_crash_hunt),
    ("radio_off_in_flight", sc_radio_off_in_flight),
    ("bad_save_files", sc_bad_save_files),
    ("lost_in_air_new_pack_at_field", sc_lost_in_air_new_pack_at_field),
    ("no_fm_sensor", sc_no_fm_sensor),
    ("baro_alt_only", sc_baro_alt_only),
    ("gps_glitch", sc_gps_glitch),
    ("world", sc_world),
    ("long_wait", sc_long_wait),
    ("screen_hidden_in_flight", sc_screen_hidden_in_flight),
    ("fuzz", sc_fuzz),
]


def merge_cpu(acc, radios):
    if radios is None:
        return
    for r in radios if isinstance(radios, (list, tuple)) else [radios]:
        for k, (o, c, n) in r.cpu.items():
            a = acc.get(k, (0, 0, 0))
            acc[k] = (max(a[0], o), max(a[1], c), a[2] + n)


def main():
    flt = None
    if "-k" in sys.argv:
        flt = sys.argv[sys.argv.index("-k") + 1]
    fails = 0
    cpu = {}
    for mode in ("5.2", "5.3-32"):
        for pattern in ("both", "split"):
            for name, fn in SCENARIOS:
                if flt and flt not in name:
                    continue
                t0 = time.time()
                try:
                    radios = fn(mode, pattern)
                    merge_cpu(cpu, radios)
                    res = "ok"
                except Fail as e:
                    fails += 1
                    res = "FAIL " + str(e)
                print("%-7s %-5s %-32s %5.1fs  %s" % (mode, pattern, name, time.time() - t0, res), flush=True)
    print()
    print("work per call, worst case over every scenario (VM ops ~ Lua VM instructions):")
    for k in sorted(cpu):
        o, c, n = cpu[k]
        print("  %-22s ops %5d   C calls %4d   (%d calls)" % (k, o, c, n))
    print()
    print("scenarios: %s" % ("all OK" if not fails else "%d FAILED" % fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
