"""Generate SCRIPTS/TELEMETRY/recovr.lua from
recovr.tpl.lua: bakes the QR constants and turns the layout description into
straight-line lcd calls. The same description drives the Python preview
renderer (mirror.py), so the PNGs show exactly what the Lua draws.

    python build.py            # -> SCRIPTS/TELEMETRY/recovr.lua
"""
import os
import sys

import qrv3

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MASK = 2  # lowest mean ISO penalty over 600 random coordinates (see README)

# ------------------------------------------------------------------ constants


def nib_index(r, c):
    return r * 8 + c // 4 + 1


URL = b"maps.google.com/?q="
# No "https://": phones still open it in Google Maps (checked on the user's phone), and
# the payload (15..20 coordinate chars -> 34..39 bytes) then fits V3 at ECC level M,
# which repairs 13 damaged codewords instead of 7 (OLED rolling bands, see banding.py).
# Codeword 0 (mode + high length nibble, always 2) and codewords 2..P (the
# nibble-shifted URL) are identical for every fix: they are pre-placed in BASE, and
# the Reed-Solomon register after codeword P is precomputed for the six possible
# lengths (RS0). At run time only NV codewords are placed (V[1] = codeword 1,
# V[2..ND] = the coordinate data codewords, V[ND+1..NV] = ECC).
M_MIN, M_MAX = 15, 20
P = len(URL)                              # 19
D, E = qrv3.DATA_CW, qrv3.ECC_CW          # 44 data, 26 ECC codewords
ND = D - P                                # 25 variable data codewords
NV = ND + E                               # 51 codewords placed at run time
FIXED = [0] + list(range(2, P + 1))       # 0-based codeword indexes baked in BASE
VAR = [1] + list(range(P + 1, qrv3.TOTAL_CW))  # 0-based codeword indexes placed at run time
assert len(VAR) == NV and (P + M_MAX) <= qrv3.MAX_BYTES
assert URL[0] >> 4 == 6 and URL[-1] % 16 == 13   # constants in encA


def lfsr(cws, e=None):
    """The radio's RS loop (register e[0..E-1]), for precomputation and checks."""
    e = list(e or [0] * E)
    for cw in cws:
        f = cw ^ e[0]
        if f == 0:
            e = e[1:] + [0]
        else:
            l = qrv3.LOG[f]
            e = [e[j + 1] ^ qrv3.EXP[l + GEN_LOG[j]] for j in range(E - 1)] + [qrv3.EXP[l + GEN_LOG[E - 1]]]
    return e


def payload(coords):
    return URL + coords


def build_tables():
    m = qrv3.MASKS[MASK]
    tpl, mskd = qrv3.lua_constants(MASK)
    base = []
    for r in range(qrv3.N):
        row = tpl[r] | mskd[r]
        for g in range(8):
            base.append((row >> (4 * g)) & 15)
    order = []
    for i in range(qrv3.TOTAL_CW * 8):
        r, c = qrv3.ORDER[i]
        v = 1 << (c % 4)
        if m(r, c):
            v = -v  # dark in BASE already: a 1 bit clears it (XOR folded in)
        order.append((nib_index(r, c), v))
    # the fixed codewords, identical for every payload length the radio can make
    samples = [qrv3.codewords(payload(b"0" * k + b"," + b"1" * (m_ - k - 1)))
               for m_ in range(M_MIN, M_MAX + 1) for k in (7, m_ - 8)]
    fixed = {}
    for ci in FIXED:
        vals = {cw[ci] for cw in samples}
        assert len(vals) == 1, ("codeword not constant", ci, vals)
        fixed[ci] = vals.pop()
    for ci, val in fixed.items():
        for b in range(8):
            if val >> (7 - b) & 1:
                k, v = order[ci * 8 + b]
                base[k - 1] += v
                assert 0 <= base[k - 1] <= 15
    ordv = []
    for ci in VAR:
        for b in range(8):
            k, v = order[ci * 8 + b]
            ordv += [k, v + 8]
    # RS register after codewords 0..P for each length; codeword 1 = (n%16)*16 + 6
    rs0 = []
    for m_ in range(M_MIN, M_MAX + 1):
        n = len(URL) + m_
        cw = samples[2 * (m_ - M_MIN)]
        assert cw[1] == (n % 16) * 16 + (URL[0] >> 4) and cw[0] == 64 + (n >> 4)
        rs0 += lfsr(cw[:P + 1])
        assert lfsr(cw[P + 1:D], rs0[-E:]) == cw[D:]  # split RS == reference ECC
    exps = bytes(qrv3.EXP[:510])
    logs = bytes(qrv3.LOG[1:256])
    return bytes(ordv), bytes(base), exps, logs, bytes(rs0)


GEN_LOG = qrv3.GEN_LOG
ORD, BASE, EXPS, LOGS, RS0 = build_tables()


def lua_str(b):
    out = []
    for x in b:
        ch = chr(x)
        if 32 <= x < 127 and ch not in '"\\':
            out.append(ch)
        else:
            out.append("\\%03d" % x)
    return '"' + "".join(out) + '"'


def rs_init():
    # register after the URL -> V[ND+1 ..], 13 at a time (keeps the Lua stack small)
    L = ["  local o = (m - %d) * %d                 -- precomputed register after the URL" % (M_MIN, E)]
    for j in range(0, E, 13):
        n = min(13, E - j)
        L.append("  " + ",".join("V[%d]" % (ND + 1 + j + k) for k in range(n))
                 + " = byte(RS0, o + %d, o + %d)" % (j + 1, j + n))
    return "\n".join(L)


def rs_code():
    e = ["e%d" % j for j in range(1, E + 1)]
    L = []
    L.append("  local " + ",".join(e) + " = " + ",".join("V[%d]" % (ND + 1 + j) for j in range(E)))
    L.append("  for i = i0, i1 do")
    L.append("    local f = bxor(V[i], e1)")
    L.append("    if f == 0 then")
    L.append("      " + ",".join(e) + " = " + ",".join(e[1:] + ["0"]))
    L.append("    else")
    L.append("      local l = byte(LOGS, f) + 1")
    for j in range(E):
        g = GEN_LOG[j]
        if j < E - 1:
            L.append("      e%d = bxor(e%d, byte(EXPS, l + %d))" % (j + 1, j + 2, g))
        else:
            L.append("      e%d = byte(EXPS, l + %d)" % (E, g))
    L.append("    end")
    L.append("  end")
    L.append("  " + ",".join("V[%d]" % (ND + 1 + j) for j in range(E)) + " = " + ",".join(e))
    return "\n".join(L)


# ------------------------------------------------------------------ layout
# ops:
#   ("qr", x0, y0, [ops when no QR])    QR whose top-left module is at x0,y0
#   ("t", x, y, [parts], flags)          text; parts = variable names or 'literals'
#   ("f", x, y, w, h, flags)             filled rectangle
#   ("l", x1, y1, x2, y2, pattern, flags)
#   ("if", cond, [then ops], [else ops]) cond: live, lost, fix, qr, aged (age not empty)
# variables: lat lon dist brg distb (dist + bearing) alt age st sats
# flag names: TIN SML MID DBL INV RGT BLD FRC ERS, joined with "+"; "0" = none

# no QR yet: "NO FIX" while a quad is linked, "NO GPS" otherwise (blank while it is built)
NOFIX_L = [("if", "fix", [], [("t", 84, 25, ["'NO'"], "SML"),
                              ("if", "live", [("t", 85, 33, ["'FIX'"], "SML")],
                               [("t", 83, 33, ["'GPS'"], "SML")])])]

# QR on the right (x 64..127), so the flag sits where preflt has it: "LQ 100" plain at (0,1) when live,
# inverted at (1,1) otherwise, the age inside it ("LOST 2m05s", "SAVED 14:32", "NO DATA").
# One "LABEL value" line per field on the left, values right-aligned at x 61.
LAYOUT = [
    ("qr", 67, 3, NOFIX_L),
    ("if", "live", [("t", 0, 1, ["st"], "SML"), ("if", "aged", [("t", 61, 1, ["age"], "SML+RGT")], [])],
     [("if", "fix", [("t", 1, 1, ["st", "' '", "age"], "SML+INV")],
       [("t", 1, 1, ["st"], "SML+INV")])]),
    ("t", 0, 12, ["'LAT'"], "TIN"),
    ("t", 61, 11, ["lat"], "SML+RGT"),
    ("t", 0, 21, ["'LON'"], "TIN"),
    ("t", 61, 20, ["lon"], "SML+RGT"),
    ("l", 0, 30, 61, 30, "DOT", "FRC"),
    ("t", 0, 35, ["'DIST'"], "TIN"),
    ("t", 61, 34, ["distb"], "SML+RGT"),
    ("t", 0, 45, ["'ALT'"], "TIN"),
    ("t", 61, 44, ["alt"], "SML+RGT"),
    ("t", 0, 55, ["'SATS'"], "TIN"),
    ("t", 61, 54, ["sats"], "SML+RGT"),
]


def _lua_parts(parts):
    out = []
    for p in parts:
        out.append('"%s"' % p[1:-1] if p.startswith("'") else p)
    return "..".join(out)


def layout_lua(ops, ind="  "):
    L = []
    for op in ops:
        k = op[0]
        if k == "qr":
            L.append("%sif qr then drawQR(%d, %d) else" % (ind, op[1], op[2]))
            L += layout_lua(op[3], ind + "  ").split("\n") if op[3] else []
            L.append("%send" % ind)
        elif k == "t":
            L.append("%stext(%d, %d, %s, %s)" % (ind, op[1], op[2], _lua_parts(op[3]), op[4]))
        elif k == "f":
            L.append("%sfill(%d, %d, %d, %d, %s)" % (ind, *op[1:5], op[5]))
        elif k == "l":
            L.append("%sline(%d, %d, %d, %d, %s, %s)" % (ind, *op[1:5], op[5], op[6]))
        elif k == "if" and not op[2]:
            L.append("%sif not %s then" % (ind, op[1]))
            L.append(layout_lua(op[3], ind + "  "))
            L.append("%send" % ind)
        elif k == "if":
            L.append("%sif %s then" % (ind, op[1]))
            L.append(layout_lua(op[2], ind + "  "))
            if op[3]:
                L.append("%selse" % ind)
                L.append(layout_lua(op[3], ind + "  "))
            L.append("%send" % ind)
    return "\n".join(L)


def render_lua():
    src = open(os.path.join(HERE, "recovr.tpl.lua")).read()
    rep = {
        "{{ORD}}": lua_str(ORD),
        "{{BASE}}": lua_str(BASE),
        "{{EXPS}}": lua_str(EXPS),
        "{{LOGS}}": lua_str(LOGS),
        "{{RS0}}": lua_str(RS0),
        "{{RS}}": rs_code(),
        "{{URL}}": URL.decode(),
        "{{P}}": str(P),
        "{{P16}}": str(P % 16),
        "{{ND}}": str(ND),
        "{{RSINIT}}": rs_init(),
        "{{NV}}": str(NV),
        "{{E}}": str(E),
        "{{NBITS}}": str(NV * 8),
        "{{LAYOUT_CODE}}": layout_lua(LAYOUT),
    }
    for k, v in rep.items():
        src = src.replace(k, v)
    assert "{{" not in src
    return src


def main():
    tel = os.path.join(ROOT, "SCRIPTS", "TELEMETRY")
    os.makedirs(tel, exist_ok=True)
    with open(os.path.join(tel, "recovr.lua"), "w") as f:
        f.write(render_lua())
    print("wrote SCRIPTS/TELEMETRY/recovr.lua")


if __name__ == "__main__":
    main()
