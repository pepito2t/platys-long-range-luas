"""Reference QR encoder: version 3 (29x29), ECC level M, byte mode, one fixed mask.

This is the dev-time half of recovr.lua. Everything that does not depend on
the payload (function patterns, format bits, mask, data-module order) is
computed here and baked into the Lua script as constants, so the radio only
does: bytes -> codewords -> Reed-Solomon -> place -> run-length rectangles.
"""

N = 29                # modules per side (version 3)
DATA_CW = 44          # data codewords, V3-M
ECC_CW = 26           # error-correction codewords, V3-M (single block): repairs 13
TOTAL_CW = DATA_CW + ECC_CW
MAX_BYTES = 42        # byte-mode capacity of V3-M
ECL_BITS = 0b00       # format-info code for level M (L = 01, M = 00, Q = 11, H = 10)

# ---------------------------------------------------------------- GF(256)
EXP = [0] * 512
LOG = [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return EXP[LOG[a] + LOG[b]]


def generator(n):
    g = [1]
    for i in range(n):
        ng = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            ng[j] ^= c
            ng[j + 1] ^= gf_mul(c, EXP[i])
        g = ng
    return g  # g[0] == 1 (x^n), g[1..n] lower terms


GEN = generator(ECC_CW)
GEN_LOG = [LOG[c] for c in GEN[1:]]  # ECC_CW log coefficients used by the LFSR


def rs_ecc(data):
    e = [0] * ECC_CW
    for b in data:
        f = b ^ e[0]
        e = e[1:] + [0]
        if f:
            lf = LOG[f]
            for j in range(ECC_CW):
                e[j] ^= EXP[(lf + GEN_LOG[j]) % 255]
    return e


# ---------------------------------------------------------------- matrix layout
def function_modules():
    """Return (is_function[r][c], value[r][c]) without format bits yet."""
    fn = [[False] * N for _ in range(N)]
    val = [[0] * N for _ in range(N)]

    def setf(r, c, v):
        fn[r][c] = True
        val[r][c] = v

    def finder(r0, c0):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < N and 0 <= c < N:
                    inside = 0 <= dr <= 6 and 0 <= dc <= 6
                    v = 0
                    if inside:
                        ring = max(abs(dr - 3), abs(dc - 3))
                        v = 1 if ring != 2 else 0
                    setf(r, c, v)

    finder(0, 0)
    finder(0, N - 7)
    finder(N - 7, 0)
    for i in range(8, N - 8):           # timing patterns
        setf(6, i, 1 if i % 2 == 0 else 0)
        setf(i, 6, 1 if i % 2 == 0 else 0)
    for dr in range(-2, 3):             # alignment pattern centre (22,22)
        for dc in range(-2, 3):
            ring = max(abs(dr), abs(dc))
            setf(22 + dr, 22 + dc, 1 if ring != 1 else 0)
    setf(N - 8, 8, 1)                   # dark module (4*V+9, 8)
    # reserve format areas (values filled per mask)
    for i in range(9):
        if not fn[8][i]:
            setf(8, i, 0)
        if not fn[i][8]:
            setf(i, 8, 0)
    for i in range(8):
        setf(8, N - 1 - i, 0)
        setf(N - 1 - i, 8, 0)
    setf(N - 8, 8, 1)
    return fn, val


def format_bits(mask, ecl_bits=ECL_BITS):
    data = (ecl_bits << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def apply_format(val, mask):
    bits = format_bits(mask)
    get = lambda i: (bits >> i) & 1
    # around top-left finder
    for i in range(0, 6):
        val[i][8] = get(i)
    val[7][8] = get(6)
    val[8][8] = get(7)
    val[8][7] = get(8)
    for i in range(9, 15):
        val[8][14 - i] = get(i)
    # split copy
    for i in range(0, 8):
        val[8][N - 1 - i] = get(i)
    for i in range(8, 15):
        val[N - 15 + i][8] = get(i)
    val[N - 8][8] = 1


MASKS = [
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
]


def data_order(fn):
    """Zig-zag order of data modules: list of (r, c), 567 entries for V3."""
    order = []
    upward = True
    c = N - 1
    while c > 0:
        if c == 6:
            c -= 1
        rows = range(N - 1, -1, -1) if upward else range(N)
        for r in rows:
            for cc in (c, c - 1):
                if not fn[r][cc]:
                    order.append((r, cc))
        upward = not upward
        c -= 2
    return order


FN, BASE = function_modules()
ORDER = data_order(FN)
assert len(ORDER) == TOTAL_CW * 8 + 7, len(ORDER)


def codewords(payload: bytes):
    n = len(payload)
    assert n <= MAX_BYTES
    bits = []

    def put(v, k):
        for i in range(k - 1, -1, -1):
            bits.append((v >> i) & 1)

    put(0b0100, 4)
    put(n, 8)
    for b in payload:
        put(b, 8)
    put(0, min(4, DATA_CW * 8 - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    i = 0
    while len(data) < DATA_CW:
        data.append(pad[i % 2])
        i += 1
    return data + rs_ecc(data)


def matrix(payload: bytes, mask: int):
    cw = codewords(payload)
    val = [row[:] for row in BASE]
    apply_format(val, mask)
    bits = []
    for b in cw:
        for i in range(7, -1, -1):
            bits.append((b >> i) & 1)
    bits += [0] * 7
    m = MASKS[mask]
    for (r, c), bit in zip(ORDER, bits):
        val[r][c] = bit ^ (1 if m(r, c) else 0)
    return val


def penalty(mat):
    """ISO 18004 mask penalty (N1..N4)."""
    p = 0
    for lines in (mat, [list(col) for col in zip(*mat)]):
        for line in lines:
            run = 1
            for i in range(1, N):
                if line[i] == line[i - 1]:
                    run += 1
                else:
                    if run >= 5:
                        p += run - 2
                    run = 1
            if run >= 5:
                p += run - 2
            s = "".join(map(str, line))
            for pat in ("10111010000", "00001011101"):
                p += 40 * sum(1 for i in range(N - 10) if s[i:i + 11] == pat)
    for r in range(N - 1):
        for c in range(N - 1):
            v = mat[r][c]
            if v == mat[r][c + 1] == mat[r + 1][c] == mat[r + 1][c + 1]:
                p += 3
    dark = sum(map(sum, mat))
    k = abs(dark * 20 - N * N * 10) // (N * N)
    p += 10 * k
    return p


# ---------------------------------------------------------------- Lua constants
def lua_constants(mask):
    """TEMPLATE rows (function modules incl. format bits) and MASKD rows (mask
    restricted to data modules) as 29-bit integers, bit c = column c."""
    val = [row[:] for row in BASE]
    apply_format(val, mask)
    tpl, mskd = [], []
    m = MASKS[mask]
    for r in range(N):
        t = 0
        k = 0
        for c in range(N):
            if FN[r][c] and val[r][c]:
                t |= 1 << c
            if not FN[r][c] and m(r, c):
                k |= 1 << c
        tpl.append(t)
        mskd.append(k)
    return tpl, mskd
