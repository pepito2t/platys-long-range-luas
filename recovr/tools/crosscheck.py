"""Replay a fuzz.lua trace through luasim.py and compare every lcd/io call with real Lua.

    lua5.2    fuzz.lua ../SCRIPTS/TELEMETRY/recovr.lua 4 20000 t52.txt
    python crosscheck.py 5.2 t52.txt
    lua5.3-32 fuzz.lua ../SCRIPTS/TELEMETRY/recovr.lua 4 20000 t53.txt
    python crosscheck.py 5.3-32 t53.txt

The trace holds the inputs real Lua saw (time, sensors, events, SD file at boot) and the
calls the script made. The same inputs go through luasim; the calls must match exactly.
That ties the 19 scenarios of test_scenarios.py (run on luasim) to the real interpreter.
"""
import os
import sys

import luasim
from luasim import Builtin, LuaError, Table

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "SCRIPTS", "TELEMETRY", "recovr.lua")
SAVE = "/SCRIPTS/TELEMETRY/recovr.dat"
NAMES = ["GPS", "GAlt", "Sats", "FM", "RQly"]
CONST = {"SMLSIZE": 0x200, "MIDSIZE": 0x300, "DBLSIZE": 0x400, "INVERS": 2,
         "RIGHT": 4, "BOLD": 0x40, "FORCE": 2, "ERASE": 4, "DOTTED": 0x55, "SOLID": 0xFF}


def main(mode, path):
    vm_box = {}
    st = {"T": 0, "sens": {}, "present": "11111", "files": {}}
    got = []

    def dec(s):
        vm = vm_box["vm"]
        k, r = s[0], s[1:]
        if k == "n":
            return None
        if k == "s":
            return bytes.fromhex(r).decode("latin-1")
        if k == "i":
            return vm.num(int(r))
        if k == "f":
            return vm.flt(float(r))
        if k == "g":
            if not r:
                return Table({})
            a, b = r.split(",")
            return Table({"lat": dec(a), "lon": dec(b)})
        raise ValueError(s)

    def fmtn(v):
        if isinstance(v, float) and not v.is_integer():
            return "%.17g" % v
        return "%d" % int(v)

    def out(*p):
        got.append("O " + " ".join([p[0]] + [fmtn(x) if isinstance(x, (int, float))
                                             else x.encode("latin-1").hex() for x in p[1:]]))

    def boot(content):
        vm = luasim.VM(mode)
        vm_box["vm"] = vm
        G = vm.G.h
        n = vm.num
        if content is None:
            st["files"].pop(SAVE, None)
        else:
            st["files"][SAVE] = content

        def getValue(i):
            name = NAMES[int(i) - 1]
            v = st["sens"].get(name)
            return n(0) if v is None else v

        def getFieldInfo(name):
            if name in NAMES and st["present"][NAMES.index(name)] == "1":
                return Table({"id": n(NAMES.index(name) + 1), "name": name})
            return None

        def getDateTime():
            T = st["T"]
            return Table({"year": n(2026), "mon": n(12), "day": n(14),
                          "hour": n(T // 360000 % 24), "min": n(T // 6000 % 60), "sec": n(0)})

        for name, fn in (("getTime", lambda: n(st["T"])), ("getValue", getValue),
                         ("getFieldInfo", getFieldInfo), ("getDateTime", getDateTime)):
            G[name] = Builtin(name, fn)
        for k, v in CONST.items():
            G[k] = n(v)

        def ci(a, i, f):
            return vm.checkint(a, i, f)

        L = Table({
            "clear": Builtin("lcd.clear", lambda *a: out("clear")),
            "drawText": Builtin("lcd.drawText", lambda x, y, s, f=None: out(
                "text", ci(x, 1, "drawText"), ci(y, 2, "drawText"), vm.checkstr(s, 3, "drawText"),
                0 if f is None else ci(f, 4, "drawText"))),
            "drawLine": Builtin("lcd.drawLine", lambda x1, y1, x2, y2, p=None, f=None: out(
                "line", ci(x1, 1, "drawLine"), ci(y1, 2, "drawLine"), ci(x2, 3, "drawLine"),
                ci(y2, 4, "drawLine"), 0 if p is None else ci(p, 5, "drawLine"),
                0 if f is None else ci(f, 6, "drawLine"))),
            "drawFilledRectangle": Builtin("lcd.drawFilledRectangle", lambda x, y, w, h, f=None: out(
                "rect", ci(x, 1, "rect"), ci(y, 2, "rect"), ci(w, 3, "rect"), ci(h, 4, "rect"),
                0 if f is None else ci(f, 5, "rect"))),
        })
        G["lcd"] = L
        handles = {}

        def io_open(p, m="r"):
            h = Table({})
            if m.startswith("r"):
                if p not in st["files"]:
                    return None
                handles[id(h)] = (p, st["files"][p])
            else:
                st["files"][p] = ""
                handles[id(h)] = (p, None)
            return h

        def io_read(h, k):
            return handles[id(h)][1][:int(k)]

        def io_write(h, s):
            p = handles[id(h)][0]
            s = vm.checkstr(s, 2, "write")
            st["files"][p] += s
            out("write", s)

        G["io"] = Table({"open": Builtin("io.open", io_open), "read": Builtin("io.read", io_read),
                         "write": Builtin("io.write", io_write),
                         "close": Builtin("io.close", lambda h: None)})
        ret = vm.call(vm.load(open(SCRIPT, encoding="latin-1").read(), "recovr.lua"), [])[0]
        if "init" in ret.h:
            ret.h["init"]()
        return ret

    want, S, steps, bad = [], None, 0, 0
    with open(path) as f:
        lines = [ln.rstrip("\n") for ln in f]
    for ln in lines:
        if ln.startswith("O "):
            want.append(ln)
            continue
        if ln.startswith("B "):
            if steps:                       # a new seed starts with an empty SD card
                pass
            c = ln[2:]
            S = boot(None if c == "n" else dec(c))
            continue
        if ln == "E":
            print("real Lua raised an error at step", steps)
            bad += 1
            continue
        if ln.startswith("S "):
            if got != want:
                bad += 1
                if bad <= 5:
                    print("MISMATCH before step %d (t=%d)\n  real: %s\n  sim : %s"
                          % (steps, st["T"], want[:6], got[:6]))
            got.clear()
            want.clear()
            _, T, kind, ev, pr, g, alt, sats, fm, lq = ln.split(" ")
            st["T"], st["present"] = int(T), pr
            st["sens"] = {"GPS": dec(g), "GAlt": dec(alt), "Sats": dec(sats), "FM": dec(fm), "RQly": dec(lq)}
            steps += 1
            try:
                if kind == "r":
                    S.h["run"](vm_box["vm"].num(int(ev)))
                else:
                    S.h["background"]()
            except LuaError as e:
                got.append("E " + str(e))
    if got != want:
        bad += 1
    print("%s: %d steps replayed, %d mismatches" % (mode, steps, bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
