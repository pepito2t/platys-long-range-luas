"""Self-test of luasim against known Lua 5.2 / 5.3 (LUA_32BITS) behaviour.

Each case is a Lua snippet whose print() output is compared with what the
reference Lua prints (values from the Lua 5.2 / 5.3 manuals and lstrlib/lvm
semantics). "both" = same output in both modes.
"""
import sys

import luasim

CASES = [
    # name, code, expected 5.2, expected 5.3-32 (None = same as 5.2)
    ("arith", "print(7/2, 7%3, -7%3, 7%-3, 2^10, 10/2)",
     "3.5\t1\t2\t-2\t1024\t5", "3.5\t1\t2\t-2\t1024.0\t5.0"),
    ("int/float concat", "print(1 .. '', 1.0 .. '', 3/1 .. '', math.floor(3.7) .. '')",
     "1\t1\t3\t3", "1\t1.0\t3.0\t3"),
    ("float32 precision", "print(16777217 + 0.0, 0.1 + 0.2 == 0.3, 45.12345 * 1)",
     "16777217\tfalse\t45.12345", "1.677722e+07\ttrue\t45.12345"),
    ("int32 wrap", "print(2147483647 + 1, math.abs(-5), 2147483647 * 2)", "2147483648\t5\t4294967294", "-2147483648\t5\t-2"),
    ("format %d", "print(string.format('%d %02d %05d|%s', 3, 7, -42, 2.5))",
     "3 07 -0042|2.5", "3 07 -0042|2.5"),
    ("format %d float ok", "print(string.format('%d', 6/2))", "3", "3"),
    ("format %d fraction", "print(pcall(string.format, '%d', 2.5))",
     "true\t2", "false\tbad argument #2 to 'format' (number has no integer representation)"),
    ("tonumber", "print(tonumber('12'), tonumber('-3.5'), tonumber('x'), tonumber(nil), tonumber(' 7 '))",
     "12\t-3.5\tnil\tnil\t7", "12\t-3.5\tnil\tnil\t7"),
    ("string.byte", "print(string.byte('ABC', 1, 3)) print(string.byte('ABC', -1)) print(#'hello')",
     "65\t66\t67\n67\n5", None),
    ("find", "print(string.find('0011101', '1+', 1)) print(string.find('0011101', '1+', 6)) print(string.find('000', '1+'))",
     "3\t5\n7\t7\nnil", None),
    ("match", "print(string.match('1.5 -2.25 0 0 12 14:32', '(%S+) (%S+) (%S+) (%S+) (%S+) (%S+)'))",
     "1.5\t-2.25\t0\t0\t12\t14:32", None),
    ("match fail", "print(string.match('1 2 3', '(%S+) (%S+) (%S+) (%S+)'))", "nil", None),
    ("patterns", "print(string.match('key = val', '(%w+)%s*=%s*(%w+)'), string.find('a.b', '.', 1, true), string.match('[x]', '%[(.-)%]'), string.match('abc', '()b()'))",
     "key\t2\tx\t2\t3", None),   # non-last calls are cut to one value
    ("closures", """
local fs = {}
for i = 1, 3 do fs[i] = function() return i end end
local a = 0
local function inc() a = a + 1 return a end
inc() inc()
print(fs[1](), fs[2](), fs[3](), a)""", "1\t2\t3\t2", None),
    ("multi assign", """
local a, b, c = 1
local x, y = 1, 2
x, y = y, x
local function f() return 1, 2, 3 end
local p, q, r, s = f()
local t = {f(), f()}
print(a, b, c, x, y, p, q, r, s, #t, (f()))""", "1\tnil\tnil\t2\t1\t1\t2\t3\tnil\t4\t1", None),
    ("varargs", "local function f(...) local a, b = ... return select('#', ...), a, b end print(f(9, 8, 7))",
     "3\t9\t8", None),
    ("and/or", "print(nil and 1, false or 'x', 1 and 2, nil or false, 0 and 'zero is true')",
     "nil\tx\t2\tfalse\tzero is true", None),
    ("while/repeat/break", """
local i, n = 0, 0
while true do i = i + 1 if i > 4 then break end n = n + i end
repeat local k = n n = n - 1 until k < 8
print(i, n)""", "5\t6", None),
    ("for float step", "local s = '' for i = 1, 2, 0.5 do s = s .. i .. ' ' end print(s)",
     "1 1.5 2 ", "1.0 1.5 2.0 "),
    ("table keys", "local t = {} t[1] = 'a' t[2.0] = 'b' t[6/3] = 'c' print(t[1], t[2], #t)",
     "a\tc\t2", None),
    ("ipairs/pairs", "local t = {10, 20, 30} local s = 0 for i, v in ipairs(t) do s = s + i * v end local n = 0 for k in pairs({a=1, b=2}) do n = n + 1 end print(s, n)",
     "140\t2", None),
    ("bit32", "print(bit32.bxor(5, 3), bit32.bxor(255, 255), bit32.bxor(6/2, 1))", "6\t0\t2", None),
    ("bit32 fraction", "print(pcall(bit32.bxor, 2.5, 1))",
     "true\t3", "false\tbad argument #1 to 'bxor' (number has no integer representation)"),
    ("floor types", "print(math.floor(-2.5), math.floor(7), math.type and 1 or 0, math.floor(2^40) > 0)",
     "-3\t7\t0\ttrue", "-3\t7\t0\ttrue"),
    ("cmp error", "print(pcall(function() return nil < 1 end))",
     "false\tchunk:1: attempt to compare nil with number", None),
    ("arith error", "local HA print(pcall(function() return 1 - HA end))",
     "false\tchunk:1: attempt to perform arithmetic on a nil value (upvalue 'HA')", None),
    ("concat error", "print(pcall(function() return 'a' .. nil end))",
     "false\tchunk:1: attempt to concatenate a nil value", None),
    ("call error", "print(pcall(function() undefinedfn() end))",
     "false\tchunk:1: attempt to call a nil value (global 'undefinedfn')", None),
    ("index error", "local g = 0 print(pcall(function() return g.lat end))",
     "false\tchunk:1: attempt to index a number value (upvalue 'g')", None),
    ("string methods", "local s = 'abc' print(s:byte(2), ('x'):rep(3), s:sub(2), s:len())", "98\txxx\tbc\t3", None),
    ("modulo float", "print(5.5 % 2, -5.5 % 2, 2^53 % 2)", "1.5\t0.5\t0", "1.5\t0.5\t0.0"),
    ("number literals", "print(0x10, 1e2, .5, 3.)", "16\t100\t0.5\t3", "16\t100.0\t0.5\t3.0"),
    ("escapes", r"print(#'\200\009\0', ('\65\066'):byte(1, 2))", "3\t65\t66", None),
    ("nested upvalues", """
local x = 1
local function outer() local function inner() x = x + 1 return x end return inner end
local f = outer() f() f()
print(x)""", "3", None),
    ("shadowing", "local a = 1 do local a = 2 end local b = a local a = a + 10 print(a, b)", "11\t1", None),
]


def run(code, mode):
    vm = luasim.VM(mode)
    out = []
    vm.G.h["print"] = luasim.Builtin("print", lambda *a: out.append("\t".join(vm.tostr(x) for x in a)))
    vm.call(vm.load(code, "chunk"), [])
    return "\n".join(out)


def main():
    bad = 0
    for name, code, e52, e53 in CASES:
        for mode, exp in (("5.2", e52), ("5.3-32", e53 if e53 is not None else e52)):
            try:
                got = run(code, mode)
            except Exception as e:  # noqa: BLE001
                got = "EXCEPTION %s: %s" % (type(e).__name__, e)
            if exp is None:
                print("   %-20s %-7s %s" % (name, mode, got.replace("\n", " | ")))
                continue
            if got != exp:
                bad += 1
                print("FAIL %-20s %-7s got %r want %r" % (name, mode, got, exp))
    print("luasim self-test: %d cases x 2 modes, %s" % (len(CASES), "OK" if not bad else "%d FAILED" % bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
