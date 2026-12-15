"""Interpreter-free sanity check of the generated Lua (no Lua on this machine).

Tokenizes Lua 5.2/5.3 source (strings with escapes, long strings, comments)
and checks: block balance (function/if/do vs end, repeat/until), bracket
balance, every free name is a known EdgeTX/Lua global, no 5.3-only syntax
(// & | ~ << >> as operators, goto/labels ok), string escapes valid and
decimal escapes <= 255, and reports the size of string constants.
"""
import re
import sys

KEYWORDS = set("and break do else elseif end false for function goto if in local nil not or "
               "repeat return then true until while".split())
GLOBALS = set("""getValue getTime getFieldInfo getDateTime string math bit32 lcd io type
 tonumber tostring pairs ipairs select collectgarbage
 TINSIZE SMLSIZE MIDSIZE DBLSIZE INVERS RIGHT BOLD FORCE ERASE DOTTED SOLID""".split())
# exported to Lua on color radios only (api_general.cpp, #if defined(COLORLCD)): nil on B&W
MAYBE_NIL = set("TINSIZE CENTERED VCENTER".split())
TOK = re.compile(r"""
 (?P<ws>\s+) |
 (?P<lcom>--\[(?P<eq1>=*)\[.*?\](?P=eq1)\]) |
 (?P<com>--[^\n]*) |
 (?P<lstr>\[(?P<eq2>=*)\[.*?\](?P=eq2)\]) |
 (?P<str>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*') |
 (?P<num>0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?) |
 (?P<name>[A-Za-z_][A-Za-z0-9_]*) |
 (?P<op>\.\.\.|\.\.|==|~=|<=|>=|//|<<|>>|::|[-+*/%^\#<>=(){}\[\];:,.&|~])
""", re.S | re.X)


def tokens(src):
    pos, out = 0, []
    while pos < len(src):
        m = TOK.match(src, pos)
        if not m:
            raise SyntaxError("bad char at %d: %r" % (pos, src[pos:pos + 20]))
        k = m.lastgroup if m.lastgroup not in ("eq1", "eq2") else None
        for g in ("ws", "lcom", "com", "lstr", "str", "num", "name", "op"):
            if m.group(g) is not None:
                k = g
                break
        line = src.count("\n", 0, pos) + 1
        if k not in ("ws", "com", "lcom"):
            out.append((k, m.group(k), line))
        pos = m.end()
    return out


def check_str(s, line, errs):
    body = s[1:-1]
    i = 0
    raw = 0
    while i < len(body):
        if body[i] == "\\":
            m = re.match(r"\\(\d{1,3}|[abfnrtv\\\"'\n]|x[0-9a-fA-F]{2}|z)", body[i:])
            if not m:
                errs.append("line %d: bad escape %r" % (line, body[i:i + 4]))
                i += 1
                continue
            if m.group(1)[0].isdigit() and int(m.group(1)) > 255:
                errs.append("line %d: escape > 255" % line)
            i += len(m.group(0))
        else:
            i += 1
        raw += 1
    return raw


def lint(path):
    src = open(path, encoding="latin-1").read()
    toks = tokens(src)
    errs, stack, strbytes = [], [], 0
    pairs = {"(": ")", "[": "]", "{": "}"}
    locals_seen = set()
    prev = None
    for i, (k, v, ln) in enumerate(toks):
        if k == "str":
            strbytes += check_str(v, ln, errs)
        if k == "op" and v in ("//", "&", "|", "<<", ">>"):
            errs.append("line %d: Lua 5.3-only operator %s (breaks EdgeTX 2.9/2.10)" % (ln, v))
        if k == "op" and v == "~" and not (i + 1 < len(toks) and toks[i + 1][1] == "="):
            errs.append("line %d: bitwise ~ (5.3 only)" % ln)
        if k == "op" and v in pairs:
            stack.append((pairs[v], ln))
        elif k == "op" and v in (")", "]", "}"):
            if not stack or stack[-1][0] != v:
                errs.append("line %d: unbalanced %s" % (ln, v))
            else:
                stack.pop()
        if k == "name":
            if v in ("function", "if", "do", "repeat"):
                stack.append(({"repeat": "until"}.get(v, "end"), ln))
            elif v in ("end", "until"):
                if not stack or stack[-1][0] != v:
                    errs.append("line %d: unexpected %s (open: %s)" % (ln, v, stack[-1] if stack else None))
                else:
                    stack.pop()
            elif v in ("for", "while"):
                pass  # their 'do' opens the block
            elif v not in KEYWORDS:
                after_dot = prev and prev[0] == "op" and prev[1] in (".", ":")
                is_field = i + 1 < len(toks) and toks[i + 1][1] == "=" and prev and prev[1] in ("{", ",")
                if prev and prev[1] in ("local", "function", "for") or (prev and prev[1] in (",", "(") and _in_decl(toks, i)):
                    locals_seen.add(v)
                elif not after_dot and not is_field and v not in locals_seen and v not in GLOBALS:
                    errs.append("line %d: unknown global %s" % (ln, v))
                if v in MAYBE_NIL and not after_dot and not (i + 1 < len(toks) and toks[i + 1][1] == "or"):
                    errs.append("line %d: %s is nil on B&W EdgeTX: write '%s or <value>'" % (ln, v, v))
        prev = (k, v)
    for want, ln in stack:
        errs.append("unclosed block/bracket from line %d (expects %s)" % (ln, want))
    return errs, len(toks), strbytes


def _in_decl(toks, i):
    """True if toks[i] is a later name in 'local a, b, c' / 'for k, v' / a parameter list."""
    j = i - 1
    while j >= 1 and toks[j][1] == "," and toks[j - 1][0] == "name":
        j -= 2
    return j >= 0 and toks[j][1] in ("local", "for", "(") and (toks[j][1] != "(" or toks[j - 1][1] == "function" or toks[j - 2][1] == "function")


if __name__ == "__main__":
    bad = 0
    for p in sys.argv[1:]:
        try:
            errs, nt, sb = lint(p)
        except SyntaxError as e:
            errs, nt, sb = [str(e)], 0, 0
        print("%s: %d tokens, %d bytes of string constants, %s" % (p, nt, sb, "OK" if not errs else "%d problems" % len(errs)))
        for e in errs:
            print("   ", e)
        bad += len(errs)
    sys.exit(1 if bad else 0)
