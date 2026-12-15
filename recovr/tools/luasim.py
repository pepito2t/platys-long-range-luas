"""luasim: a small Lua interpreter in Python, enough to run recovr.lua off the radio.

There is no Lua on this machine, so this runs the *generated* script itself
(not a port of it) with two number models:

  mode "5.2"    EdgeTX 2.9 / 2.10: Lua 5.2, every number a double.
  mode "5.3-32" EdgeTX 2.11+: Lua 5.3 built with LUA_32BITS: integers are
                int32 (wrap around), floats are float32 (every result rounded),
                '/' always gives a float, math.floor gives an integer, and
                integer-only arguments (string.format %d, string.byte indices,
                bit32, lcd coordinates via the test mocks) reject a float that
                has a fraction ("number has no integer representation").

Covered: the whole Lua syntax except goto/labels and metatables; closures and
upvalues with per-iteration loop variables, multiple assignment/returns,
varargs, numeric and generic for, and/or short-circuit, Lua patterns (a port
of lstrlib.c's matcher), string.format, string.byte/find/match/sub/len/rep,
math, bit32, tonumber/tostring/type/pairs/ipairs/select/pcall/error/assert.
Runtime errors carry the same wording as real Lua ("attempt to perform
arithmetic on a nil value (upvalue 'HA')", "attempt to compare nil with
number", "bad argument #2 to 'format' ...") and the script line.

Work counters: vm.ops counts evaluated operations (arithmetic, comparisons,
table reads/writes, calls, loop steps, global reads): a stand-in for VM
instructions, roughly 1:1 to 1:2 with what luac emits. vm.ccalls counts calls
into C functions (library + EdgeTX API) by name.

This is a model of Lua, not Lua: it exists to find script errors, number-type
traps and logic bugs before the script reaches the radio.
"""
import math
import re
import struct

from lualint import tokens as _lex


class LuaError(Exception):
    pass


class Table:
    __slots__ = ("h",)

    def __init__(self, h=None):
        self.h = {} if h is None else h

    def __repr__(self):
        return "table: 0x%08x" % (id(self) & 0xFFFFFFFF)


class Cell:
    __slots__ = ("v",)

    def __init__(self, v=None):
        self.v = v


class Frame:
    __slots__ = ("c", "up", "va")


class Ret:
    __slots__ = ("vals",)

    def __init__(self, vals):
        self.vals = vals


BREAK = object()
_TK, _FK = object(), object()      # table keys for true / false


class Builtin:
    __slots__ = ("fn", "name")

    def __init__(self, name, fn):
        self.fn, self.name = fn, name

    def __repr__(self):
        return "builtin: %s" % self.name


class LFunc:
    __slots__ = ("p", "up", "vm")

    def __init__(self, p, up, vm):
        self.p, self.up, self.vm = p, up, vm

    def __call__(self, *args):
        return self.vm.call(self, list(args))

    def __repr__(self):
        return "function: %s" % self.p.name


def typename(v):
    t = type(v)
    if v is None:
        return "nil"
    if t is bool:
        return "boolean"
    if t is int or t is float:
        return "number"
    if t is str:
        return "string"
    if t is Table:
        return "table"
    return "function"


def truthy(v):
    return v is not None and v is not False


_F32 = struct.Struct("<f")


def f32(x):
    try:
        return _F32.unpack(_F32.pack(x))[0]
    except OverflowError:
        return math.copysign(math.inf, x)


def wrap32(i):
    return ((i + 0x80000000) & 0xFFFFFFFF) - 0x80000000


_INT_RE = re.compile(r"\s*([-+]?)(\d+)\s*$")
_HEX_RE = re.compile(r"\s*([-+]?)0[xX]([0-9a-fA-F]+)\s*$")
_FLT_RE = re.compile(r"\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*$")


# ======================================================================== parser
PRI = {"or": (1, 1), "and": (2, 2), "<": (3, 3), ">": (3, 3), "<=": (3, 3), ">=": (3, 3),
       "~=": (3, 3), "==": (3, 3), "..": (9, 8), "+": (10, 10), "-": (10, 10),
       "*": (11, 11), "/": (11, 11), "%": (11, 11), "^": (14, 13)}
UNARY = 12
_ESC = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v",
        "\\": "\\", '"': '"', "'": "'", "\n": "\n"}


def unquote(tok):
    if tok.startswith("["):
        body = tok[tok.index("[", 1) + 1: tok.rindex("]", 0, len(tok) - 1)]
        return body[1:] if body.startswith("\n") else body
    body, out, i = tok[1:-1], [], 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out.append(c)
            i += 1
            continue
        n = body[i + 1]
        if n.isdigit():
            m = re.match(r"\d{1,3}", body[i + 1:]).group(0)
            out.append(chr(int(m)))
            i += 1 + len(m)
        elif n == "x":
            out.append(chr(int(body[i + 2:i + 4], 16)))
            i += 4
        elif n == "z":
            i += 2
            while i < len(body) and body[i].isspace():
                i += 1
        else:
            out.append(_ESC[n])
            i += 2
    return "".join(out)


class Parser:
    def __init__(self, src, mode):
        self.t = _lex(src)
        self.i = 0
        self.mode = mode

    # -- token helpers
    def peek(self, o=0):
        j = self.i + o
        return self.t[j] if j < len(self.t) else ("eof", "<eof>", self.t[-1][2] if self.t else 0)

    def isv(self, v, o=0):
        k, val, _ = self.peek(o)
        return val == v and k in ("op", "name")

    def nxt(self):
        tok = self.peek()
        self.i += 1
        return tok

    def accept(self, v):
        if self.isv(v):
            self.i += 1
            return True
        return False

    def expect(self, v):
        if not self.accept(v):
            k, val, ln = self.peek()
            raise SyntaxError("line %d: '%s' expected near '%s'" % (ln, v, val))

    def name(self):
        k, v, ln = self.nxt()
        if k != "name":
            raise SyntaxError("line %d: name expected near '%s'" % (ln, v))
        return v

    def number(self, s):
        if self.mode == "5.2":
            return float(int(s, 16)) if s[:2] in ("0x", "0X") else float(s)
        if s[:2] in ("0x", "0X"):
            return wrap32(int(s, 16))
        if re.fullmatch(r"\d+", s):
            v = int(s)
            return v if v < 2 ** 31 else f32(float(s))
        return f32(float(s))

    # -- blocks and statements
    BLOCK_END = ("end", "else", "elseif", "until", "<eof>")

    def block(self):
        out = []
        while True:
            k, v, ln = self.peek()
            if k == "eof" or (k == "name" and v in self.BLOCK_END):
                return out
            if v == "return" and k == "name":
                self.nxt()
                exprs = []
                if not (self.peek()[0] == "eof" or self.peek()[1] in self.BLOCK_END or self.isv(";")):
                    exprs = self.explist()
                self.accept(";")
                out.append(("Return", exprs, ln))
                return out
            st = self.statement()
            if st:
                out.append(st)

    def statement(self):
        k, v, ln = self.peek()
        if self.accept(";"):
            return None
        if k == "name":
            if v == "if":
                self.nxt()
                arms = []
                c = self.expr()
                self.expect("then")
                arms.append((c, self.block()))
                els = None
                while True:
                    if self.accept("elseif"):
                        c = self.expr()
                        self.expect("then")
                        arms.append((c, self.block()))
                    elif self.accept("else"):
                        els = self.block()
                        self.expect("end")
                        break
                    else:
                        self.expect("end")
                        break
                return ("If", arms, els, ln)
            if v == "while":
                self.nxt()
                c = self.expr()
                self.expect("do")
                b = self.block()
                self.expect("end")
                return ("While", c, b, ln)
            if v == "do":
                self.nxt()
                b = self.block()
                self.expect("end")
                return ("Do", b, ln)
            if v == "for":
                self.nxt()
                n1 = self.name()
                if self.accept("="):
                    a = self.expr()
                    self.expect(",")
                    b = self.expr()
                    c = self.expr() if self.accept(",") else None
                    self.expect("do")
                    body = self.block()
                    self.expect("end")
                    return ("NumFor", n1, a, b, c, body, ln)
                names = [n1]
                while self.accept(","):
                    names.append(self.name())
                self.expect("in")
                ex = self.explist()
                self.expect("do")
                body = self.block()
                self.expect("end")
                return ("GenFor", names, ex, body, ln)
            if v == "repeat":
                self.nxt()
                b = self.block()
                self.expect("until")
                return ("Repeat", b, self.expr(), ln)
            if v == "function":
                self.nxt()
                n = ("Name", self.name(), ln)
                full = n[1]
                is_method = False
                while self.isv(".") or self.isv(":"):
                    sep = self.nxt()[1]
                    key = self.name()
                    full += sep + key
                    n = ("Index", n, ("Const", key), ln)
                    if sep == ":":
                        is_method = True
                        break
                f = self.funcbody(ln, full, is_method)
                return ("Assign", [n], [f], ln)
            if v == "local":
                self.nxt()
                if self.accept("function"):
                    nm = self.name()
                    return ("LocalFunc", nm, self.funcbody(ln, nm), ln)
                names = [self.name()]
                while self.accept(","):
                    names.append(self.name())
                ex = self.explist() if self.accept("=") else []
                return ("Local", names, ex, ln)
            if v == "break":
                self.nxt()
                return ("Break", ln)
            if v in ("goto",) or self.isv("::"):
                raise SyntaxError("line %d: goto/labels not supported by luasim" % ln)
        e = self.suffixedexp()
        if self.isv("=") or self.isv(","):
            targets = [e]
            while self.accept(","):
                targets.append(self.suffixedexp())
            self.expect("=")
            for t in targets:
                if t[0] not in ("Name", "Index"):
                    raise SyntaxError("line %d: cannot assign" % ln)
            return ("Assign", targets, self.explist(), ln)
        if e[0] not in ("Call", "Method"):
            raise SyntaxError("line %d: syntax error near '%s'" % (ln, self.peek()[1]))
        return ("CallStat", e, ln)

    def funcbody(self, ln, name, is_method=False):
        self.expect("(")
        params, va = (["self"] if is_method else []), False
        if not self.isv(")"):
            while True:
                if self.accept("..."):
                    va = True
                    break
                params.append(self.name())
                if not self.accept(","):
                    break
        self.expect(")")
        body = self.block()
        self.expect("end")
        return ("Func", params, va, body, name, ln)

    # -- expressions
    def explist(self):
        out = [self.expr()]
        while self.accept(","):
            out.append(self.expr())
        return out

    def expr(self, limit=0):
        k, v, ln = self.peek()
        if k in ("op", "name") and v in ("not", "-", "#"):
            self.nxt()
            e = ("Un", v, self.expr(UNARY), ln)
        else:
            e = self.simpleexp()
        while True:
            k, op, ln = self.peek()
            if k not in ("op", "name") or op not in PRI or PRI[op][0] <= limit:
                return e
            self.nxt()
            rhs = self.expr(PRI[op][1])
            if op == "and":
                e = ("And", e, rhs, ln)
            elif op == "or":
                e = ("Or", e, rhs, ln)
            else:
                e = ("Bin", op, e, rhs, ln)

    def simpleexp(self):
        k, v, ln = self.peek()
        if k == "num":
            self.nxt()
            return ("Const", self.number(v))
        if k in ("str", "lstr"):
            self.nxt()
            return ("Const", unquote(v))
        if k == "name" and v in ("nil", "true", "false"):
            self.nxt()
            return ("Const", {"nil": None, "true": True, "false": False}[v])
        if self.accept("..."):
            return ("Vararg", ln)
        if self.isv("{"):
            return self.table()
        if self.accept("function"):
            return self.funcbody(ln, "anonymous")
        return self.suffixedexp()

    def primaryexp(self):
        k, v, ln = self.peek()
        if k == "name":
            self.nxt()
            return ("Name", v, ln)
        if self.accept("("):
            e = self.expr()
            self.expect(")")
            return ("Paren", e, ln)
        raise SyntaxError("line %d: unexpected symbol near '%s'" % (ln, v))

    def suffixedexp(self):
        e = self.primaryexp()
        while True:
            k, v, ln = self.peek()
            if self.accept("."):
                e = ("Index", e, ("Const", self.name()), ln)
            elif self.accept("["):
                key = self.expr()
                self.expect("]")
                e = ("Index", e, key, ln)
            elif self.accept(":"):
                m = self.name()
                e = ("Method", e, m, self.args(), ln)
            elif self.isv("(") or self.isv("{") or k in ("str", "lstr"):
                e = ("Call", e, self.args(), ln)
            else:
                return e

    def args(self):
        k, v, ln = self.peek()
        if k in ("str", "lstr"):
            self.nxt()
            return [("Const", unquote(v))]
        if self.isv("{"):
            return [self.table()]
        self.expect("(")
        if self.accept(")"):
            return []
        a = self.explist()
        self.expect(")")
        return a

    def table(self):
        ln = self.peek()[2]
        self.expect("{")
        items = []
        while not self.isv("}"):
            if self.accept("["):
                kx = self.expr()
                self.expect("]")
                self.expect("=")
                items.append(("keyed", kx, self.expr()))
            elif self.peek()[0] == "name" and self.isv("=", 1):
                nm = self.name()
                self.nxt()
                items.append(("keyed", ("Const", nm), self.expr()))
            else:
                items.append(("pos", self.expr()))
            if not (self.accept(",") or self.accept(";")):
                break
        self.expect("}")
        return ("Table", items, ln)


# ====================================================================== compiler
class FuncState:
    def __init__(self, parent):
        self.parent = parent
        self.blocks = [{}]
        self.nslots = 0
        self.upkeys = {}
        self.updesc = []

    def declare(self, name):
        s = self.nslots
        self.nslots += 1
        self.blocks[-1][name] = s
        return s

    def find(self, name):
        for b in reversed(self.blocks):
            if name in b:
                return b[name]
        return None


def resolve(fs, name):
    s = fs.find(name)
    if s is not None:
        return ("L", s)
    if fs.parent is None:
        return ("G", name)
    r = resolve(fs.parent, name)
    if r[0] == "G":
        return r
    key = (name, r)
    if key not in fs.upkeys:
        fs.upkeys[key] = len(fs.updesc)
        fs.updesc.append((r[0] == "L", r[1]))
    return ("U", fs.upkeys[key])


class Proto:
    __slots__ = ("name", "nslots", "params", "va", "body", "updesc", "upnames", "line")


class Compiler:
    def __init__(self, vm, chunk):
        self.vm = vm
        self.chunk = chunk
        self.fs = None

    def where(self, ln):
        return "%s:%s: " % (self.chunk, ln)

    def varinfo(self, n):
        if n[0] == "Name":
            r = resolve(self.fs, n[1])
            return " (%s '%s')" % ({"L": "local", "U": "upvalue", "G": "global"}[r[0]], n[1])
        if n[0] == "Index" and n[2][0] == "Const" and type(n[2][1]) is str:
            return " (field '%s')" % n[2][1]
        if n[0] == "Method":
            return " (method '%s')" % n[2]
        return ""

    # -- functions
    def function(self, node):
        _, params, va, body, name, ln = node
        fs = FuncState(self.fs)
        self.fs = fs
        p = Proto()
        p.name, p.va, p.line = "%s:%d %s" % (self.chunk, ln, name), va, ln
        p.params = [fs.declare(n) for n in params]
        p.body = self.block(body, new_scope=False)
        p.nslots = fs.nslots
        p.updesc = list(fs.updesc)
        p.upnames = [None] * len(p.updesc)
        for (nm, _r), j in fs.upkeys.items():
            p.upnames[j] = nm
        self.fs = fs.parent
        vm = self.vm
        desc = p.updesc

        def make(fr):
            return LFunc(p, [fr.c[i] if loc else fr.up[i] for loc, i in desc], vm)
        return make

    def chunk_proto(self, tree):
        fs = FuncState(None)
        self.fs = fs
        p = Proto()
        p.name, p.va, p.line, p.params = self.chunk + " main chunk", True, 0, []
        p.body = self.block(tree, new_scope=False)
        p.nslots, p.updesc, p.upnames = fs.nslots, [], []
        return p

    # -- blocks
    def block(self, stmts, new_scope=True, extra=None):
        if new_scope:
            self.fs.blocks.append({})
        if extra:
            extra()
        fns = [self.stmt(s) for s in stmts]
        if new_scope:
            self.fs.blocks.pop()
        fns = tuple(fns)
        if len(fns) == 1:
            return fns[0]

        def run(fr):
            for f in fns:
                r = f(fr)
                if r is not None:
                    return r
            return None
        return run

    # -- expressions
    def explist(self, exprs):
        """f(fr) -> list, last expression expanded."""
        if not exprs:
            return lambda fr: []
        fs = [self.exp(e) for e in exprs[:-1]]
        last = exprs[-1]
        if last[0] in ("Call", "Method", "Vararg"):
            fl = self.multi(last)
            if not fs:
                return fl

            def f(fr):
                return [g(fr) for g in fs] + fl(fr)
            return f
        fs.append(self.exp(last))
        if len(fs) == 1:
            g = fs[0]
            return lambda fr: [g(fr)]
        return lambda fr: [g(fr) for g in fs]

    def multi(self, n):
        vm = self.vm
        k = n[0]
        if k == "Vararg":
            return lambda fr: list(fr.va)
        if k == "Call":
            ff = self.exp(n[1])
            fa = self.explist(n[2])
            info = (self.where(n[3]), self.varinfo(n[1]))

            def call(fr):
                vm.ops += 1
                fn = ff(fr)
                return vm.callv(fn, fa(fr), info)
            return call
        if k == "Method":
            fo = self.exp(n[1])
            name = n[2]
            fa = self.explist(n[3])
            info = (self.where(n[4]), " (method '%s')" % name)

            def mcall(fr):
                vm.ops += 2
                o = fo(fr)
                fn = vm.index(o, name, info)
                return vm.callv(fn, [o] + fa(fr), info)
            return mcall
        f = self.exp(n)
        return lambda fr: [f(fr)]

    def exp(self, n):
        vm = self.vm
        k = n[0]
        if k == "Const":
            v = n[1]
            return lambda fr: v
        if k == "Name":
            r = resolve(self.fs, n[1])
            s = r[1]
            if r[0] == "L":
                return lambda fr: fr.c[s].v
            if r[0] == "U":
                return lambda fr: fr.up[s].v
            G = vm.G.h

            def gget(fr):
                vm.ops += 1
                return G.get(s)
            return gget
        if k == "Paren":
            e = n[1]
            if e[0] in ("Call", "Method", "Vararg"):
                m = self.multi(e)

                def first(fr):
                    r = m(fr)
                    return r[0] if r else None
                return first
            return self.exp(e)
        if k in ("Call", "Method", "Vararg"):
            m = self.multi(n)

            def first1(fr):
                r = m(fr)
                return r[0] if r else None
            return first1
        if k == "Index":
            fo = self.exp(n[1])
            info = (self.where(n[3]), self.varinfo(n[1]))
            if n[2][0] == "Const":
                key = n[2][1]
                if type(key) is bool:
                    key = _TK if key else _FK

                def cidx(fr):
                    vm.ops += 1
                    o = fo(fr)
                    if type(o) is Table:
                        return o.h.get(key)
                    return vm.index(o, key, info)
                return cidx
            fk = self.exp(n[2])

            def idx(fr):
                vm.ops += 1
                o = fo(fr)
                kk = fk(fr)
                if type(o) is Table:
                    if type(kk) is bool:
                        kk = _TK if kk else _FK
                    return o.h.get(kk)
                return vm.index(o, kk, info)
            return idx
        if k == "And":
            fa, fb = self.exp(n[1]), self.exp(n[2])

            def f_and(fr):
                vm.ops += 1
                a = fa(fr)
                return fb(fr) if (a is not None and a is not False) else a
            return f_and
        if k == "Or":
            fa, fb = self.exp(n[1]), self.exp(n[2])

            def f_or(fr):
                vm.ops += 1
                a = fa(fr)
                return a if (a is not None and a is not False) else fb(fr)
            return f_or
        if k == "Un":
            op, fa = n[1], self.exp(n[2])
            w = (self.where(n[3]), self.varinfo(n[2]))
            if op == "not":
                def f_not(fr):
                    vm.ops += 1
                    a = fa(fr)
                    return a is None or a is False
                return f_not
            if op == "-":
                def f_unm(fr):
                    vm.ops += 1
                    return vm.unm(fa(fr), w)
                return f_unm

            def f_len(fr):
                vm.ops += 1
                return vm.length(fa(fr), w)
            return f_len
        if k == "Bin":
            op, fa, fb = n[1], self.exp(n[2]), self.exp(n[3])
            wa = (self.where(n[4]), self.varinfo(n[2]))
            wb = (self.where(n[4]), self.varinfo(n[3]))
            if op in ("+", "-", "*", "/", "%", "^"):
                ar = vm.arith

                def f_ar(fr):
                    vm.ops += 1
                    return ar(op, fa(fr), fb(fr), wa, wb)
                return f_ar
            if op == "..":
                def f_cat(fr):
                    vm.ops += 1
                    return vm.concat(fa(fr), fb(fr), wa, wb)
                return f_cat
            if op == "==":
                def f_eq(fr):
                    vm.ops += 1
                    return vm.eq(fa(fr), fb(fr))
                return f_eq
            if op == "~=":
                def f_ne(fr):
                    vm.ops += 1
                    return not vm.eq(fa(fr), fb(fr))
                return f_ne
            if op == "<":
                return lambda fr: vm.lt(fa(fr), fb(fr), wa[0])
            if op == ">":
                return lambda fr: vm.lt(fb(fr), fa(fr), wa[0])
            if op == "<=":
                return lambda fr: vm.le(fa(fr), fb(fr), wa[0])
            if op == ">=":
                return lambda fr: vm.le(fb(fr), fa(fr), wa[0])
            raise SyntaxError(op)
        if k == "Func":
            return self.function(n)
        if k == "Table":
            pos, keyed = [], []
            items = n[1]
            for j, it in enumerate(items):
                if it[0] == "pos":
                    if j == len(items) - 1 and it[1][0] in ("Call", "Method", "Vararg"):
                        pos.append(("multi", self.multi(it[1])))
                    else:
                        pos.append(("one", self.exp(it[1])))
                else:
                    keyed.append((self.exp(it[1]), self.exp(it[2])))
            where = self.where(n[2])

            def mk(fr):
                vm.ops += 1
                vm.tables += 1
                t = Table()
                h = t.h
                i = 1
                for kind, f in pos:
                    if kind == "one":
                        v = f(fr)
                        if v is not None:
                            h[i] = v
                        i += 1
                    else:
                        for v in f(fr):
                            if v is not None:
                                h[i] = v
                            i += 1
                for fk, fv in keyed:
                    vm.rawset(t, fk(fr), fv(fr), where)
                return t
            return mk
        raise SyntaxError("cannot compile %r" % (k,))

    # -- statements
    def assign_one(self, target):
        """f(fr, value) for a Name target; for Index: (prep(fr) -> (o, k), store(o, k, v))."""
        vm = self.vm
        if target[0] == "Name":
            r = resolve(self.fs, target[1])
            s = r[1]
            if r[0] == "L":
                def setl(fr, v):
                    fr.c[s].v = v
                return None, setl
            if r[0] == "U":
                def setu(fr, v):
                    fr.up[s].v = v
                return None, setu
            G = vm.G

            def setg(fr, v):
                vm.ops += 1
                vm.rawset(G, s, v, "")
            return None, setg
        fo, fk = self.exp(target[1]), self.exp(target[2])
        info = (self.where(target[3]), self.varinfo(target[1]))

        def prep(fr):
            return fo(fr), fk(fr)

        def store(o, kk, v):
            vm.ops += 1
            if type(o) is not Table:
                raise LuaError(info[0] + "attempt to index a %s value%s" % (typename(o), info[1]))
            vm.rawset(o, kk, v, info[0])
        return prep, store

    def stmt(self, s):
        vm = self.vm
        k = s[0]
        if k == "Local":
            fe = self.explist(s[2])
            single = len(s[1]) == 1 and len(s[2]) == 1 and s[2][0][0] not in ("Call", "Method", "Vararg")
            g = self.exp(s[2][0]) if single else None   # compiled before the names exist
            slots = [self.fs.declare(n) for n in s[1]]
            if single:
                sl = slots[0]

                def local1(fr):
                    fr.c[sl] = Cell(g(fr))
                return local1
            ns = len(slots)

            def local(fr):
                vals = fe(fr)
                nv = len(vals)
                c = fr.c
                for i in range(ns):
                    c[slots[i]] = Cell(vals[i] if i < nv else None)
            return local
        if k == "LocalFunc":
            sl = self.fs.declare(s[1])
            make = self.function(s[2])

            def localfunc(fr):
                cell = Cell()
                fr.c[sl] = cell
                cell.v = make(fr)
            return localfunc
        if k == "Assign":
            targets = [self.assign_one(t) for t in s[1]]
            fe = self.explist(s[2])
            if len(targets) == 1 and len(s[2]) == 1:
                prep, store = targets[0]
                g = self.exp(s[2][0])
                if prep is None:
                    def asg1(fr):
                        store(fr, g(fr))
                    return asg1

                def asgi(fr):
                    o, kk = prep(fr)
                    store(o, kk, g(fr))
                return asgi
            nt = len(targets)

            def asg(fr):
                pre = [p(fr) if p else None for p, _ in targets]
                vals = fe(fr)
                nv = len(vals)
                for i in range(nt):
                    p, st = targets[i]
                    v = vals[i] if i < nv else None
                    if p is None:
                        st(fr, v)
                    else:
                        st(pre[i][0], pre[i][1], v)
            return asg
        if k == "CallStat":
            m = self.multi(s[1])

            def callstat(fr):
                m(fr)
            return callstat
        if k == "Return":
            fe = self.explist(s[1])
            return lambda fr: Ret(fe(fr))
        if k == "Break":
            return lambda fr: BREAK
        if k == "Do":
            return self.block(s[1])
        if k == "If":
            arms = [(self.exp(c), self.block(b)) for c, b in s[1]]
            els = self.block(s[2]) if s[2] is not None else None

            def f_if(fr):
                for c, b in arms:
                    vm.ops += 1
                    v = c(fr)
                    if v is not None and v is not False:
                        return b(fr)
                if els:
                    return els(fr)
                return None
            return f_if
        if k == "While":
            c, b = self.exp(s[1]), self.block(s[2])

            def f_while(fr):
                while True:
                    vm.ops += 1
                    v = c(fr)
                    if v is None or v is False:
                        return None
                    r = b(fr)
                    if r is BREAK:
                        return None
                    if r is not None:
                        return r
            return f_while
        if k == "Repeat":
            self.fs.blocks.append({})
            fns = [self.stmt(x) for x in s[1]]
            c = self.exp(s[2])
            self.fs.blocks.pop()

            def f_rep(fr):
                while True:
                    vm.ops += 1
                    for f in fns:
                        r = f(fr)
                        if r is BREAK:
                            return None
                        if r is not None:
                            return r
                    v = c(fr)
                    if v is not None and v is not False:
                        return None
            return f_rep
        if k == "NumFor":
            _, name, a, b, c, body, ln = s
            fa, fb = self.exp(a), self.exp(b)
            fc = self.exp(c) if c is not None else None
            holder = {}

            def declare():
                holder["s"] = self.fs.declare(name)
            fbody = self.block(body, extra=declare)
            sl = holder["s"]
            where = self.where(ln)

            def f_for(fr):
                i0, lim, st = fa(fr), fb(fr), (fc(fr) if fc else vm.num(1))
                i, lim, st, isint = vm.forprep(i0, lim, st, where)
                c_ = fr.c
                while (i <= lim) if st > 0 else (i >= lim):
                    vm.ops += 1
                    c_[sl] = Cell(i)
                    r = fbody(fr)
                    if r is BREAK:
                        return None
                    if r is not None:
                        return r
                    if isint:
                        i += st
                        if i > 0x7FFFFFFF or i < -0x80000000:
                            break
                    else:
                        i = vm.fadd(i, st)
                return None
            return f_for
        if k == "GenFor":
            _, names, ex, body, ln = s
            fe = self.explist(ex)
            holder = {}

            def declare():
                holder["s"] = [self.fs.declare(nm) for nm in names]
            fbody = self.block(body, extra=declare)
            slots = holder["s"]
            info = (self.where(ln), "")

            def f_gfor(fr):
                vals = fe(fr) + [None, None, None]
                f, st, ctl = vals[0], vals[1], vals[2]
                while True:
                    vm.ops += 1
                    rs = vm.callv(f, [st, ctl], info)
                    v0 = rs[0] if rs else None
                    if v0 is None:
                        return None
                    ctl = v0
                    for j, sl in enumerate(slots):
                        fr.c[sl] = Cell(rs[j] if j < len(rs) else None)
                    r = fbody(fr)
                    if r is BREAK:
                        return None
                    if r is not None:
                        return r
            return f_gfor
        raise SyntaxError("cannot compile statement %r" % (k,))


# ============================================================================ VM
class VM:
    def __init__(self, mode="5.2"):
        assert mode in ("5.2", "5.3-32")
        self.mode = mode
        self.i53 = mode != "5.2"
        self.ops = 0
        self.tables = 0
        self.ccalls = {}
        self.depth = 0
        self.warnings = []
        self.G = Table()
        self._stdlib()

    # ---------------------------------------------------------- numbers
    def num(self, x):
        """Python number -> Lua number of this mode (ints stay ints in 5.3)."""
        if self.i53:
            if type(x) is int:
                return wrap32(x)
            return f32(float(x))
        return float(x)

    def flt(self, x):
        return f32(float(x)) if self.i53 else float(x)

    def tonum(self, v):
        t = type(v)
        if t is int or t is float:
            return v
        if t is str:
            return self.str2num(v)
        return None

    def str2num(self, s):
        m = _HEX_RE.match(s)
        if m:
            v = int(m.group(2), 16) * (-1 if m.group(1) == "-" else 1)
            return wrap32(v) if self.i53 else float(v)
        m = _INT_RE.match(s)
        if m:
            v = int(m.group(1) + m.group(2))
            if self.i53 and -2 ** 31 <= v < 2 ** 31:
                return v
            return self.flt(v)
        if _FLT_RE.match(s):
            return self.flt(float(s))
        return None

    def tostr(self, v):
        t = type(v)
        if t is str:
            return v
        if v is None:
            return "nil"
        if t is bool:
            return "true" if v else "false"
        if t is int:
            return str(v)
        if t is float:
            if self.i53:
                s = "%.7g" % v
                if re.fullmatch(r"-?\d+", s):
                    s += ".0"
            else:
                s = "%.14g" % v
            return s.replace("inf", "inf").replace("nan", "nan")
        if t is Table:
            return repr(v)
        return "function: 0x%08x" % (id(v) & 0xFFFFFFFF)

    def fop(self, op, x, y):
        x, y = float(x), float(y)
        try:
            if op == "+":
                r = x + y
            elif op == "-":
                r = x - y
            elif op == "*":
                r = x * y
            elif op == "/":
                if y == 0:
                    r = math.nan if (x == 0 or x != x) else math.copysign(math.inf, x) * math.copysign(1, y)
                else:
                    r = x / y
            elif op == "%":
                if self.i53:
                    if y == 0:
                        r = math.nan
                    else:
                        r = math.fmod(x, y)
                        if r * y < 0:
                            r += y
                else:
                    r = x - math.floor(x / y) * y if y != 0 else math.nan
            else:
                r = math.pow(x, y)
        except (OverflowError, ValueError):
            r = math.inf if op != "%" else math.nan
        return f32(r) if self.i53 else r

    def fadd(self, a, b):
        return self.fop("+", a, b)

    def arith(self, op, a, b, wa, wb):
        ta, tb = type(a), type(b)
        if not (ta is int or ta is float):
            a2 = self.tonum(a) if ta is str else None
            if a2 is None:
                w = wb if ta is str else wa
                bad = a
                raise LuaError(wa[0] + "attempt to perform arithmetic on a %s value%s" % (typename(bad), wa[1]))
            a, ta = a2, type(a2)
        if not (tb is int or tb is float):
            b2 = self.tonum(b) if tb is str else None
            if b2 is None:
                raise LuaError(wb[0] + "attempt to perform arithmetic on a %s value%s" % (typename(b), wb[1]))
            b, tb = b2, type(b2)
        if self.i53 and ta is int and tb is int and op in "+-*%":
            if op == "+":
                return wrap32(a + b)
            if op == "-":
                return wrap32(a - b)
            if op == "*":
                return wrap32(a * b)
            if b == 0:
                raise LuaError(wa[0] + "attempt to perform 'n%%0'")
            return a % b
        return self.fop(op, a, b)

    def unm(self, a, w):
        t = type(a)
        if t is str:
            a = self.tonum(a)
            t = type(a)
        if t is int:
            return wrap32(-a) if self.i53 else -a
        if t is float:
            return -a
        raise LuaError(w[0] + "attempt to perform arithmetic on a %s value%s" % (typename(a), w[1]))

    def length(self, a, w):
        if type(a) is str:
            return self.num(len(a))
        if type(a) is Table:
            n = 0
            while (n + 1) in a.h:
                n += 1
            return self.num(n)
        raise LuaError(w[0] + "attempt to get length of a %s value%s" % (typename(a), w[1]))

    def concat(self, a, b, wa, wb):
        ta, tb = type(a), type(b)
        if ta not in (str, int, float):
            raise LuaError(wa[0] + "attempt to concatenate a %s value%s" % (typename(a), wa[1]))
        if tb not in (str, int, float):
            raise LuaError(wb[0] + "attempt to concatenate a %s value%s" % (typename(b), wb[1]))
        return (a if ta is str else self.tostr(a)) + (b if tb is str else self.tostr(b))

    @staticmethod
    def eq(a, b):
        ta, tb = type(a), type(b)
        if ta is bool or tb is bool:
            return a is b
        if (ta is int or ta is float) and (tb is int or tb is float):
            return a == b
        if ta is not tb:
            return False
        if ta is str:
            return a == b
        return a is b

    def _cmp(self, a, b, where):
        ta, tb = type(a), type(b)
        if (ta is int or ta is float) and (tb is int or tb is float):
            return True
        if ta is str and tb is str:
            return True
        n1, n2 = typename(a), typename(b)
        if n1 == n2:
            raise LuaError(where + "attempt to compare two %s values" % n1)
        raise LuaError(where + "attempt to compare %s with %s" % (n1, n2))

    def lt(self, a, b, where):
        self.ops += 1
        self._cmp(a, b, where)
        return a < b

    def le(self, a, b, where):
        self.ops += 1
        self._cmp(a, b, where)
        return a <= b

    def forprep(self, i0, lim, st, where):
        for v, what in ((i0, "initial"), (lim, "limit"), (st, "step")):
            if type(v) not in (int, float):
                raise LuaError(where + "'for' %s value must be a number" % what)
        if self.i53:
            if st == 0:
                raise LuaError(where + "'for' step is zero")
            if type(i0) is int and type(st) is int:
                if type(lim) is float:
                    lim = math.floor(lim) if st > 0 else math.ceil(lim)
                return i0, lim, st, True
            return float(i0), float(lim), float(st), False
        return float(i0), float(lim), float(st), False

    # ---------------------------------------------------------- tables / calls
    def rawset(self, t, k, v, where):
        tk = type(k)
        if k is None:
            raise LuaError(where + "table index is nil")
        if tk is bool:
            k = _TK if k else _FK
        elif tk is float:
            if k != k:
                raise LuaError(where + "table index is NaN")
            if self.i53 and k.is_integer() and -2 ** 31 <= k < 2 ** 31:
                k = int(k)
        if v is None:
            t.h.pop(k, None)
        else:
            t.h[k] = v

    def index(self, o, k, info):
        if type(o) is Table:
            if type(k) is bool:
                k = _TK if k else _FK
            return o.h.get(k)
        if type(o) is str:
            return self.strlib.h.get(k)
        raise LuaError(info[0] + "attempt to index a %s value%s" % (typename(o), info[1]))

    def callv(self, fn, args, info):
        t = type(fn)
        if t is LFunc:
            return self.call(fn, args)
        if t is Builtin:
            self.ccalls[fn.name] = self.ccalls.get(fn.name, 0) + 1
            try:
                r = fn.fn(*args)
            except LuaError as e:
                if not getattr(e, "located", False):
                    e = LuaError(info[0] + str(e))
                    e.located = True
                raise e
            if r is None:
                return []
            return list(r) if isinstance(r, (list, tuple)) else [r]
        raise LuaError(info[0] + "attempt to call a %s value%s" % (typename(fn), info[1]))

    def call(self, f, args):
        p = f.p
        self.depth += 1
        if self.depth > 180:
            self.depth = 0
            raise LuaError("stack overflow")
        try:
            fr = Frame()
            fr.c = [None] * p.nslots
            fr.up = f.up
            n = len(args)
            for i, s in enumerate(p.params):
                fr.c[s] = Cell(args[i] if i < n else None)
            fr.va = args[len(p.params):] if p.va else []
            r = p.body(fr)
        finally:
            self.depth -= 1
        if r is None or r is BREAK:
            return []
        return r.vals

    def load(self, src, chunk="chunk"):
        tree = Parser(src, self.mode).block()
        comp = Compiler(self, chunk)
        p = comp.chunk_proto(tree)
        p.name = chunk
        return LFunc(p, [], self)

    def builtin(self, name, fn):
        return Builtin(name, fn)

    # ---------------------------------------------------------- arg checks
    def checkint(self, v, n, fname):
        t = type(v)
        if t is str:
            v2 = self.str2num(v)
            if v2 is not None:
                v, t = v2, type(v2)
        if t is int:
            return v
        if t is float:
            if self.i53:
                if v.is_integer() and -2 ** 31 <= v < 2 ** 31:
                    return int(v)
                raise LuaError("bad argument #%d to '%s' (number has no integer representation)" % (n, fname))
            if not v.is_integer():
                self.warnings.append("5.2: non-integral %r passed to %s arg #%d (truncated)" % (v, fname, n))
            return int(v) if v == v and abs(v) < 2 ** 63 else 0
        raise LuaError("bad argument #%d to '%s' (number expected, got %s)" % (n, fname, typename(v) if v is not None else "no value"))

    def optint(self, v, n, fname, d):
        return d if v is None else self.checkint(v, n, fname)

    def checknum(self, v, n, fname):
        t = type(v)
        if t is int or t is float:
            return v
        if t is str:
            v2 = self.str2num(v)
            if v2 is not None:
                return v2
        raise LuaError("bad argument #%d to '%s' (number expected, got %s)" % (n, fname, typename(v) if v is not None else "no value"))

    def checkstr(self, v, n, fname):
        t = type(v)
        if t is str:
            return v
        if t is int or t is float:
            return self.tostr(v)
        raise LuaError("bad argument #%d to '%s' (string expected, got %s)" % (n, fname, typename(v) if v is not None else "no value"))

    # ---------------------------------------------------------- stdlib
    def _stdlib(self):
        vm = self
        G = self.G
        B = self.builtin

        def reg(tbl, name, fn, prefix=""):
            tbl.h[name] = B(prefix + name, fn)

        # --- base
        def l_type(*a):
            if not a:
                raise LuaError("bad argument #1 to 'type' (value expected)")
            return typename(a[0])

        def l_tonumber(*a):
            if not a:
                raise LuaError("bad argument #1 to 'tonumber' (value expected)")
            v = a[0]
            if len(a) > 1 and a[1] is not None:
                base = vm.checkint(a[1], 2, "tonumber")
                try:
                    return vm.num(int(vm.checkstr(v, 1, "tonumber").strip(), base))
                except ValueError:
                    return None
            return vm.tonum(v) if type(v) in (int, float, str) else None

        def l_tostring(*a):
            if not a:
                raise LuaError("bad argument #1 to 'tostring' (value expected)")
            return vm.tostr(a[0])

        def l_next(t, k=None):
            keys = list(t.h.keys())
            if k is None:
                j = 0
            else:
                kk = (_TK if k else _FK) if type(k) is bool else k
                j = keys.index(kk) + 1
            if j >= len(keys):
                return None
            key = keys[j]
            out = True if key is _TK else False if key is _FK else key
            return [out, t.h[key]]

        nextf = B("next", l_next)

        def l_pairs(t):
            if type(t) is not Table:
                raise LuaError("bad argument #1 to 'pairs' (table expected, got %s)" % typename(t))
            return [nextf, t, None]

        def ipairs_aux(t, i):
            i = int(i) + 1
            v = t.h.get(i)
            return None if v is None else [vm.num(i), v]

        ipf = B("ipairs_aux", ipairs_aux)

        def l_ipairs(t):
            return [ipf, t, vm.num(0)]

        def l_select(n, *a):
            if n == "#":
                return vm.num(len(a))
            n = vm.checkint(n, 1, "select")
            return list(a[n - 1:]) if n > 0 else list(a[n:])

        def l_error(msg=None, level=1):
            e = LuaError(vm.tostr(msg))
            e.located = True
            raise e

        def l_assert(*a):
            if not a or not truthy(a[0]):
                raise LuaError(vm.tostr(a[1]) if len(a) > 1 else "assertion failed!")
            return list(a)

        def l_pcall(f, *a):
            try:
                return [True] + vm.callv(f, list(a), ("", ""))
            except LuaError as e:
                return [False, str(e)]

        for name, fn in (("type", l_type), ("tonumber", l_tonumber), ("tostring", l_tostring),
                         ("pairs", l_pairs), ("ipairs", l_ipairs), ("select", l_select),
                         ("error", l_error), ("assert", l_assert), ("pcall", l_pcall)):
            reg(G, name, fn)
        G.h["next"] = nextf
        G.h["collectgarbage"] = B("collectgarbage", lambda *a: vm.num(0))

        # --- string
        S = Table()

        def s_byte(s, i=None, j=None):
            s = vm.checkstr(s, 1, "byte")
            ls = len(s)
            pi = posrelat(vm.optint(i, 2, "byte", 1), ls)
            pe = posrelat(vm.optint(j, 3, "byte", pi), ls)
            if pi < 1:
                pi = 1
            if pe > ls:
                pe = ls
            if pi > pe:
                return []
            return [vm.num(ord(c)) for c in s[pi - 1:pe]]

        def s_sub(s, i=None, j=None):
            s = vm.checkstr(s, 1, "sub")
            ls = len(s)
            a = posrelat(vm.optint(i, 2, "sub", 1), ls)
            b = posrelat(vm.optint(j, 3, "sub", -1), ls)
            if a < 1:
                a = 1
            if b > ls:
                b = ls
            return s[a - 1:b] if a <= b else ""

        def s_len(s):
            return vm.num(len(vm.checkstr(s, 1, "len")))

        def s_rep(s, n, sep=None):
            return vm.checkstr(s, 1, "rep") * max(0, vm.checkint(n, 2, "rep"))

        def s_char(*a):
            return "".join(chr(vm.checkint(c, i + 1, "char")) for i, c in enumerate(a))

        def s_find(s, p, init=None, plain=None):
            return str_find(vm, s, p, init, plain, True)

        def s_match(s, p, init=None):
            return str_find(vm, s, p, init, None, False)

        def s_format(f, *a):
            return str_format(vm, f, a)

        for name, fn in (("byte", s_byte), ("sub", s_sub), ("len", s_len), ("rep", s_rep),
                         ("char", s_char), ("find", s_find), ("match", s_match),
                         ("format", s_format),
                         ("upper", lambda s: vm.checkstr(s, 1, "upper").upper()),
                         ("lower", lambda s: vm.checkstr(s, 1, "lower").lower())):
            reg(S, name, fn, "string.")
        G.h["string"] = S
        self.strlib = S

        # --- math
        M = Table()

        def m_floor(x):
            x = vm.checknum(x, 1, "floor")
            if type(x) is int:
                return x
            if x != x or x in (math.inf, -math.inf):
                return x
            f = math.floor(x)
            if vm.i53:
                return f if -2 ** 31 <= f < 2 ** 31 else float(f)
            return float(f)

        def m_ceil(x):
            x = vm.checknum(x, 1, "ceil")
            if type(x) is int:
                return x
            if x != x or x in (math.inf, -math.inf):
                return x
            f = math.ceil(x)
            if vm.i53:
                return f if -2 ** 31 <= f < 2 ** 31 else float(f)
            return float(f)

        def m_abs(x):
            x = vm.checknum(x, 1, "abs")
            if type(x) is int:
                return wrap32(abs(x)) if vm.i53 else abs(x)
            return abs(x)

        def fl(fn, name):
            def g(x):
                x = float(vm.checknum(x, 1, name))
                try:
                    return vm.flt(fn(x))
                except ValueError:
                    return math.nan
            return g

        def m_max(*a):
            r = vm.checknum(a[0], 1, "max")
            for i, x in enumerate(a[1:]):
                x = vm.checknum(x, i + 2, "max")
                if x > r:
                    r = x
            return r

        def m_min(*a):
            r = vm.checknum(a[0], 1, "min")
            for i, x in enumerate(a[1:]):
                x = vm.checknum(x, i + 2, "min")
                if x < r:
                    r = x
            return r

        for name, fn in (("floor", m_floor), ("ceil", m_ceil), ("abs", m_abs),
                         ("sqrt", fl(math.sqrt, "sqrt")), ("cos", fl(math.cos, "cos")),
                         ("sin", fl(math.sin, "sin")), ("max", m_max), ("min", m_min)):
            reg(M, name, fn, "math.")
        M.h["huge"] = math.inf
        M.h["pi"] = vm.flt(math.pi)
        G.h["math"] = M

        # --- bit32 (EdgeTX keeps it in 2.11's Lua 5.3)
        BT = Table()

        def bitop(name, f):
            def g(*a):
                acc = None
                for i, x in enumerate(a):
                    v = vm.checkint(x, i + 1, name) & 0xFFFFFFFF
                    acc = v if acc is None else f(acc, v)
                if acc is None:
                    acc = 0 if name != "band" else 0xFFFFFFFF
                return wrap32(acc) if vm.i53 and acc >= 2 ** 31 else vm.num(acc)
            return g

        reg(BT, "bxor", bitop("bxor", lambda a, b: a ^ b), "bit32.")
        reg(BT, "band", bitop("band", lambda a, b: a & b), "bit32.")
        reg(BT, "bor", bitop("bor", lambda a, b: a | b), "bit32.")
        G.h["bit32"] = BT


def upcell(fn, name, seen=None):
    """The Cell of upvalue `name` reachable from closure fn (searching nested closures)."""
    seen = set() if seen is None else seen
    if id(fn) in seen or type(fn) is not LFunc:
        return None
    seen.add(id(fn))
    for nm, c in zip(fn.p.upnames, fn.up):
        if nm == name:
            return c
    for c in fn.up:
        r = upcell(c.v, name, seen)
        if r is not None:
            return r
    return None


def posrelat(pos, ln):
    if pos >= 0:
        return pos
    if -pos > ln:
        return 0
    return ln + pos + 1


# =================================================================== lstrlib port
CAP_UNF, CAP_POS = -1, -2
SPECIALS = set("^$*+?.([%-")


def _class(c, cl):
    o = ord(c)
    lo = cl.lower()
    if lo == "a":
        r = c.isascii() and c.isalpha()
    elif lo == "c":
        r = o < 32 or o == 127
    elif lo == "d":
        r = "0" <= c <= "9"
    elif lo == "g":
        r = 33 <= o <= 126
    elif lo == "l":
        r = "a" <= c <= "z"
    elif lo == "p":
        r = 33 <= o <= 126 and not c.isalnum()
    elif lo == "s":
        r = c in " \t\n\r\f\v"
    elif lo == "u":
        r = "A" <= c <= "Z"
    elif lo == "w":
        r = c.isascii() and c.isalnum()
    elif lo == "x":
        r = c in "0123456789abcdefABCDEF"
    else:
        return cl == c
    return (not r) if cl.isupper() else r


class _MS:
    def __init__(self, src, pat):
        self.src, self.pat, self.cap, self.n = src, pat, [], 0


def _class_end(ms, p):
    pat = ms.pat
    c = pat[p]
    p += 1
    if c == "%":
        if p >= len(pat):
            raise LuaError("malformed pattern (ends with '%')")
        return p + 1
    if c == "[":
        if p < len(pat) and pat[p] == "^":
            p += 1
        while True:
            if p >= len(pat):
                raise LuaError("malformed pattern (missing ']')")
            c = pat[p]
            p += 1
            if c == "%" and p < len(pat):
                p += 1
            if p < len(pat) and pat[p] == "]":
                return p + 1
            if p >= len(pat):
                raise LuaError("malformed pattern (missing ']')")
    return p


def _bracket(ms, c, p, ec):
    pat = ms.pat
    sig = True
    if pat[p + 1] == "^":
        sig = False
        p += 1
    p += 1
    while p < ec:
        if pat[p] == "%":
            p += 1
            if _class(c, pat[p]):
                return sig
        elif p + 2 < ec and pat[p + 1] == "-":
            if pat[p] <= c <= pat[p + 2]:
                return sig
            p += 2
        elif pat[p] == c:
            return sig
        p += 1
    return not sig


def _single(ms, s, p, ep):
    ms.n += 1
    if s >= len(ms.src):
        return False
    c = ms.src[s]
    pc = ms.pat[p]
    if pc == ".":
        return True
    if pc == "%":
        return _class(c, ms.pat[p + 1])
    if pc == "[":
        return _bracket(ms, c, p, ep - 1)
    return pc == c


def _match(ms, s, p):
    pat, plen = ms.pat, len(ms.pat)
    while True:
        if p == plen:
            return s
        c = pat[p]
        if c == "(":
            if p + 1 < plen and pat[p + 1] == ")":
                ms.cap.append([s, CAP_POS])
                r = _match(ms, s, p + 2)
                if r is None:
                    ms.cap.pop()
                return r
            ms.cap.append([s, CAP_UNF])
            r = _match(ms, s, p + 1)
            if r is None:
                ms.cap.pop()
            return r
        if c == ")":
            for l in range(len(ms.cap) - 1, -1, -1):
                if ms.cap[l][1] == CAP_UNF:
                    break
            else:
                raise LuaError("invalid pattern capture")
            ms.cap[l][1] = s - ms.cap[l][0]
            r = _match(ms, s, p + 1)
            if r is None:
                ms.cap[l][1] = CAP_UNF
            return r
        if c == "$" and p + 1 == plen:
            return s if s == len(ms.src) else None
        if c == "%" and p + 1 < plen and pat[p + 1].isdigit():
            l = int(pat[p + 1]) - 1
            if l < 0 or l >= len(ms.cap) or ms.cap[l][1] == CAP_UNF:
                raise LuaError("invalid capture index")
            st, ln = ms.cap[l]
            if ms.src[s:s + ln] != ms.src[st:st + ln] or s + ln > len(ms.src):
                return None
            s += ln
            p += 2
            continue
        if c == "%" and p + 1 < plen and pat[p + 1] in "bf":
            raise LuaError("luasim: %b / %f not implemented")
        ep = _class_end(ms, p)
        epc = pat[ep] if ep < plen else ""
        if epc == "?":
            if _single(ms, s, p, ep):
                r = _match(ms, s + 1, ep + 1)
                if r is not None:
                    return r
            p = ep + 1
            continue
        if epc == "+":
            if not _single(ms, s, p, ep):
                return None
            return _max_expand(ms, s + 1, p, ep)
        if epc == "*":
            return _max_expand(ms, s, p, ep)
        if epc == "-":
            while True:
                r = _match(ms, s, ep + 1)
                if r is not None:
                    return r
                if _single(ms, s, p, ep):
                    s += 1
                else:
                    return None
        if not _single(ms, s, p, ep):
            return None
        s += 1
        p = ep


def _max_expand(ms, s, p, ep):
    i = 0
    while _single(ms, s + i, p, ep):
        i += 1
    while i >= 0:
        r = _match(ms, s + i, ep + 1)
        if r is not None:
            return r
        i -= 1
    return None


def _caps(vm, ms, s, e, whole):
    if not ms.cap:
        return [ms.src[s:e]] if whole else []
    out = []
    for st, ln in ms.cap:
        if ln == CAP_UNF:
            raise LuaError("unfinished capture")
        out.append(vm.num(st + 1) if ln == CAP_POS else ms.src[st:st + ln])
    return out


def str_find(vm, s, p, init, plain, find):
    fname = "find" if find else "match"
    s = vm.checkstr(s, 1, fname)
    p = vm.checkstr(p, 2, fname)
    ls = len(s)
    init = posrelat(vm.optint(init, 3, fname, 1), ls)
    if init < 1:
        init = 1
    elif init > ls + 1:
        return [None]
    if find and (truthy(plain) or not any(c in SPECIALS for c in p)):
        j = s.find(p, init - 1)
        if j < 0:
            return [None]
        return [vm.num(j + 1), vm.num(j + len(p))]
    anchor = p.startswith("^")
    pst = 1 if anchor else 0
    s1 = init - 1
    while True:
        ms = _MS(s, p)
        e = _match(ms, s1, pst)
        vm.ccalls["(pattern steps)"] = vm.ccalls.get("(pattern steps)", 0) + ms.n
        if e is not None:
            if find:
                return [vm.num(s1 + 1), vm.num(e)] + _caps(vm, ms, s1, e, False)
            return _caps(vm, ms, s1, e, True)
        s1 += 1
        if s1 > ls or anchor:
            return [None]


_FMT = re.compile(r"[-+ #0]*(\d{0,2})(\.\d{0,2})?")


def str_format(vm, f, args):
    f = vm.checkstr(f, 1, "format")
    out, i, n = [], 0, 0
    while i < len(f):
        c = f[i]
        if c != "%":
            out.append(c)
            i += 1
            continue
        i += 1
        if i < len(f) and f[i] == "%":
            out.append("%")
            i += 1
            continue
        m = _FMT.match(f, i)
        spec = m.group(0)
        i = m.end()
        if i < len(f) and f[i].isdigit():
            raise LuaError("invalid format (width or precision too long)")
        if i >= len(f):
            raise LuaError("invalid conversion '%%%s' to 'format'" % spec)
        conv = f[i]
        i += 1
        n += 1
        argn = n + 1
        if n > len(args):
            raise LuaError("bad argument #%d to 'format' (no value)" % argn)
        a = args[n - 1]
        if conv == "c":
            out.append(chr(vm.checkint(a, argn, "format") & 255))
        elif conv in "di":
            if vm.i53:
                v = vm.checkint(a, argn, "format")
            else:
                x = float(vm.checknum(a, argn, "format"))
                v = int(x) if x == x and abs(x) < 2 ** 63 else 0
                if not -1 < x - v < 1:
                    raise LuaError("bad argument #%d to 'format' (not a number in proper range)" % argn)
                if x != v:
                    vm.warnings.append("5.2: %%d got non-integral %r (printed %d)" % (x, v))
            out.append(("%" + spec + "d") % v)
        elif conv in "ouxX":
            v = vm.checkint(a, argn, "format")
            if v < 0:
                v &= 0xFFFFFFFF if vm.i53 else 0xFFFFFFFFFFFFFFFF
            out.append(("%" + spec + conv) % v)
        elif conv in "eEfgG":
            out.append(("%" + spec + conv) % float(vm.checknum(a, argn, "format")))
        elif conv == "s":
            out.append(("%" + spec + "s") % vm.tostr(a))
        elif conv == "q":
            out.append('"' + vm.checkstr(a, argn, "format").replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\\n") + '"')
        else:
            raise LuaError("invalid option '%%%s' to 'format'" % conv)
    return "".join(out)
