# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams that no learner has seen for its clients.
# If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by sending an
# email to info@swedishembedded.com.
"""The program templates of the environment's own Lua 5.1 exam generator (``python -m predict generate-exam``).

A template is a family: a function of a seeded ``random.Random`` that returns a short Lua 5.1 program exercising one behaviour of the
reference manual's string, table and math libraries (sections 5.4-5.6) or of the basic functions and core semantics those programs
use. Literals are drawn per item; the program's output is never written here: the pinned interpreter derives it (``exam.py``).

Every program is deterministic by construction: no clock, no random numbers, no addresses (no table or function is printed without a
``__tostring``), no iteration order of a hash part printed (``pairs`` only feeds order-free aggregates), no input. ``exam.py`` checks it
anyway by running each program twice."""

from __future__ import annotations

import random
import re
from collections.abc import Callable

WORDS = ("apple", "banana", "cherry", "delta", "echo", "fig", "grape", "hotel", "india", "juliet", "kilo", "lemon", "mango", "nectar",
         "olive", "papa", "quartz", "river", "sierra", "tango", "umbra", "violet", "walnut", "xray", "yak", "zulu")
LETTERS = "abcdefghijklmnopqrstuvwxyz"


def fill(template: str, **values) -> str:
    """``template`` with each ``@name@`` replaced by ``str(values[name])`` (``@`` never occurs in the Lua these templates write)."""
    return re.sub(r"@(\w+)@", lambda m: str(values[m.group(1)]), template).strip("\n")


def q(text: str) -> str:
    """A Lua double-quoted string literal of ``text``."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t") + '"'


def words(r: random.Random, n: int) -> list[str]:
    return r.sample(WORDS, n)


def ints(r: random.Random, n: int, low: int = -50, high: int = 99) -> list[int]:
    return [r.randint(low, high) for _ in range(n)]


def decimal(r: random.Random, low: int, high: int, places: int = 2) -> str:
    """A decimal literal with up to ``places`` digits after the point, as Lua source."""
    value = r.randint(low * 10**places, high * 10**places)
    whole, frac = divmod(abs(value), 10**places)
    text = f"{whole}.{frac:0{places}d}".rstrip("0").rstrip(".")
    return ("-" if value < 0 else "") + text


def lua_list(values) -> str:
    return "{" + ", ".join(str(v) for v in values) + "}"


def lua_strings(values) -> str:
    return "{" + ", ".join(q(v) for v in values) + "}"


# -- string library (manual 5.4) ------------------------------------------------------------------------------------------------------

def format_int_width(r):
    n, m = r.randint(-9999, 99999), r.randint(0, 999)
    return fill('print(string.format("[%@f1@@w1@d] [%@f2@@w2@d]", @n@, @m@))', f1=r.choice(["", "-", "0", "+"]), w1=r.randint(2, 8),
                f2=r.choice(["", "-", "0"]), w2=r.randint(2, 6), n=n, m=m)


def format_int_of_float(r):
    a, b = decimal(r, -99, 99, 2), decimal(r, 0, 999, 1)
    return fill('print(string.format("%d %d", @a@, @b@))\nprint(string.format("%d", @a@ * 2))', a=a, b=b)


def format_fixed(r):
    x, p, w = decimal(r, -999, 999, 4), r.randint(0, 4), r.randint(4, 10)
    return fill('local x = @x@\nprint(string.format("%.@p@f|%@w@.@p2@f|%-@w@.1f|", x, x, x))', x=x, p=p, w=w, p2=r.randint(0, 3))


def format_general(r):
    x = r.choice([decimal(r, -99999, 99999, 3), f"{r.randint(1, 9)}e{r.randint(-8, 20)}", str(r.randint(1, 99) * 10 ** r.randint(5, 16))])
    return fill('local x = @x@\nprint(string.format("%g %.@p@g %10.3g", x, x, x))', x=x, p=r.randint(1, 6))


def format_exponent(r):
    x = decimal(r, -9999, 99999, 3)
    return fill('print(string.format("%e", @x@))\nprint(string.format("%.@p@E", @x@ / @d@))', x=x, p=r.randint(0, 5), d=r.randint(2, 999))


def format_hex_octal(r):
    a, b = r.randint(0, 70000), r.randint(0, 4095)
    return fill('print(string.format("%x %X %o", @a@, @a@, @b@))\nprint(string.format("%#x %08X", @b@, @a@))', a=a, b=b)


def format_quoted(r):
    w = r.sample(WORDS, 2)
    text = r.choice([f'{w[0]} "{w[1]}"', f"{w[0]}\n{w[1]}", f"{w[0]}\\{w[1]}", f'"{w[0]}"\t{w[1]}'])
    return fill('local s = @s@\nprint(string.format("%q", s))\nprint(#s)', s=q(text))


def format_strings(r):
    a, b = r.sample(WORDS, 2)
    return fill('print(string.format("[%@w@s][%-@v@s][%.@p@s]", @a@, @b@, @a@))', w=r.randint(3, 10), v=r.randint(3, 10), p=r.randint(1, 5),
                a=q(a), b=q(b))


def format_char_byte(r):
    codes = [r.randint(65, 122) for _ in range(r.randint(3, 5))]
    word = r.choice(WORDS)
    i, j = sorted(r.sample(range(1, len(word) + 1), 2))
    return fill('print(string.char(@codes@))\nprint(string.byte(@w@, @i@, @j@))\nprint(string.byte(@w@, -1))', codes=", ".join(map(str, codes)),
                w=q(word), i=i, j=j)


def byte_ranges(r):
    word = "".join(r.sample(WORDS, 2))
    return fill('local s = @s@\nlocal t = {s:byte(@i@, @j@)}\nprint(#t, t[1], t[#t])\nprint(s:byte(@k@))', s=q(word), i=r.randint(-6, 4),
                j=r.randint(-3, 12), k=r.randint(-4, len(word)))


def sub_indices(r):
    word = "".join(r.sample(WORDS, 2))
    pairs = [(r.randint(-12, 14), r.randint(-12, 14)) for _ in range(3)]
    lines = [f"print(s:sub({i}, {j}))" for i, j in pairs] + [f"print(s:sub({r.randint(-5, 5)}))"]
    return fill('local s = @s@\n', s=q(word)) + "\n" + "\n".join(lines)


def rep_reverse_case(r):
    word = r.choice(WORDS)
    return fill('local s = @s@\nprint(string.rep(s:sub(1, @k@), @n@))\nprint(s:reverse():upper())\nprint(("@m@"):lower():rep(@n2@))',
                s=q(word), k=r.randint(1, 4), n=r.randint(0, 4), m=r.choice(WORDS).capitalize() + "X", n2=r.randint(1, 3))


def length_escapes(r):
    parts = r.sample(['\\n', '\\t', '\\\\', '\\"', '\\065', '\\0', 'ab', 'xyz'], r.randint(2, 4))
    literal = '"' + "".join(parts) + r.choice(WORDS) + '"'
    return fill('local s = @lit@\nprint(#s, string.len(s), #(s .. s))', lit=literal)


def find_plain(r):
    a, b = r.sample(WORDS, 2)
    text = f"{a}.{b}.{a}"
    probe = r.choice([".", a[:2], b[1:3], "%"])
    return fill('local s = @s@\nprint(s:find(@p@, 1, true))\nprint(s:find(@p@, @init@, true))\nprint(s:find("@w@", @init2@))', s=q(text), p=q(probe),
                init=r.randint(-8, 8), w=a[:2], init2=r.randint(1, 10))


def find_pattern(r):
    a, b = r.sample(WORDS, 2)
    n = r.randint(0, 9999)
    text = f"{a} {n} {b}"
    pat = r.choice(["%d+", "(%a+) (%d+)", "%s(%w+)$", "^(%a+)", "(%d)(%d)", "[aeiou]+"])
    return fill('local s = @s@\nprint(string.find(s, @p@))\nprint(string.find(s, @p@, @init@))', s=q(text), p=q(pat), init=r.randint(2, 9))


def match_captures(r):
    a, b = r.sample(WORDS, 2)
    k, v = r.randint(1, 999), decimal(r, 0, 99, 2)
    text = f"{a}={k}; {b}={v}"
    return fill('local s = @s@\nprint(s:match("(%a+)=(%d+)"))\nprint(s:match("(%a+)=([%d%.]+)$"))\nprint(s:match("@x@"))', s=q(text),
                x=r.choice(["%d+%.?%d*$", "^%a", ";%s*(%a+)", "(%a)(%a)=", "=(%d+);"]))


def match_position(r):
    word = "".join(r.sample(WORDS, 2))
    letter = r.choice(word)
    return fill('local s = @s@\nprint(s:match("()@c@()"))\nprint(s:match("()@c@", @init@))\nprint(s:match("^(.-)@c@"))', s=q(word), c=letter,
                init=r.randint(1, len(word)))


def gmatch_words(r):
    ws = [r.choice(WORDS) for _ in range(r.randint(3, 6))]
    seps = [r.choice([" ", ", ", "  ", ";"]) for _ in ws]
    text = "".join(w + s for w, s in zip(ws, seps, strict=True))
    return fill('local n, out = 0, {}\nfor w in string.gmatch(@s@, "@p@") do\n  n = n + 1\n  out[#out + 1] = w:sub(1, 2)\nend\n'
                'print(n, table.concat(out, "-"))', s=q(text), p=r.choice(["%a+", "%a%a%a", "[^;, ]+", "%a+[,;]"]))


def gmatch_pairs(r):
    keys = r.sample(WORDS, r.randint(2, 5))
    text = "&".join(f"{k}={r.randint(0, 99)}" for k in keys)
    return fill('local sum, keys = 0, {}\nfor k, v in @s@:gmatch("(%a+)=(%d+)") do\n  sum = sum + tonumber(v)\n  keys[#keys + 1] = k:upper()\nend\n'
                'print(sum, table.concat(keys, ","))', s="(" + q(text) + ")")


def gsub_string(r):
    ws = r.sample(WORDS, 3)
    text = " ".join(ws) + " " + ws[0]
    pat, repl = r.choice([("(%a+)", "<%1>"), ("(%a)(%a+)", "%2%1"), ("%a+", "%0%0"), ("(%a+) (%a+)", "%2 %1"), ("[aeiou]", "%%"),
                          (ws[0], "#")])
    return fill('print(string.gsub(@s@, @p@, @rp@))', s=q(text), p=q(pat), rp=q(repl))


def gsub_table(r):
    ws = r.sample(WORDS, 4)
    table = ", ".join(f"{w} = {q(str(r.randint(0, 99)))}" for w in ws[:2])
    text = " ".join([ws[0], ws[2], ws[1], ws[3], ws[0]])
    return fill('local t = {@t@, @x@ = false}\nprint((string.gsub(@s@, "%a+", t)))', t=table, x=ws[3], s=q(text))


def gsub_function(r):
    nums = ints(r, r.randint(3, 6), 0, 99)
    text = " ".join(map(str, nums))
    threshold = r.randint(10, 90)
    return fill('local s, n = string.gsub(@s@, "%d+", function(d)\n  local v = tonumber(d)\n  if v > @t@ then return v * 2 end\nend)\nprint(s, n)',
                s=q(text), t=threshold)


def gsub_limit(r):
    ws = [r.choice(WORDS[:6]) for _ in range(r.randint(4, 7))]
    text = " ".join(ws)
    return fill('print(string.gsub(@s@, "@p@", "_", @n@))\nprint((@s@):gsub("^%s*", ">"))', s=q(text), p=r.choice(["%a+", "a", "%s", "[^%s]"]),
                n=r.randint(0, 5))


def gsub_trim(r):
    word = " ".join(r.sample(WORDS, r.randint(1, 3)))
    text = " " * r.randint(0, 4) + word + " " * r.randint(0, 4)
    return fill('local s = @s@\nprint("[" .. s:gsub("^%s+", "") .. "]")\nprint("[" .. (s:gsub("%s+$", "")) .. "]")\n'
                'print("[" .. s:match("^%s*(.-)%s*$") .. "]")', s=q(text))


def pattern_classes(r):
    text = "".join(r.choice(["A", "b", "7", " ", "_", ".", "Z", "q", "3", "!", "-"]) for _ in range(r.randint(8, 14)))
    cls = r.sample(["%a", "%d", "%s", "%w", "%p", "%u", "%l", "%A", "%D", "%W", "[%a_]", "[^%w]", "%x"], 3)
    lines = [f'print((string.gsub(s, "{c}", "")), select(2, string.gsub(s, "{c}", "")))' for c in cls]
    return fill('local s = @s@', s=q(text)) + "\n" + "\n".join(lines)


def pattern_lazy_greedy(r):
    a, b, c = r.sample(WORDS, 3)
    open_, close = r.choice([("<", ">"), ("[", "]"), ("(", ")")])
    text = f"{a}{open_}{b}{close}{c}{open_}{a[:3]}{close}"
    eo, ec = "%" + open_, "%" + close
    return fill('local s = @s@\nprint(s:match("@o@(.*)@c@"))\nprint(s:match("@o@(.-)@c@"))\nprint(s:match("@o@(.+)"))\nprint(s:match("(%a*)@o@?"))',
                s=q(text), o=eo, c=ec)


def pattern_balanced(r):
    a, b, c = r.sample(WORDS, 3)
    text = r.choice([f"f({a}(x), {b}) + g({c})", f"[{a}[{b}]][{c}]", f"{{{a}{{{b}}}}} {{{c}}}"])
    delim = {"(": "()", "[": "[]", "{": "{}"}[next(ch for ch in text if ch in "([{")]
    return fill('local s = @s@\nprint(s:match("%b@d@"))\nprint(select(2, s:gsub("%b@d@", "")))', s=q(text), d=delim)


def pattern_anchors(r):
    ws = r.sample(WORDS, 3)
    text = " ".join(ws)
    return fill('local s = @s@\nprint(s:find("^@a@"), s:find("^@b@"))\nprint(s:find("@c@$"), s:match("^(%a+)%s"))\nprint(("x^y"):find("^", 1, true))',
                s=q(text), a=ws[0][:3], b=ws[1][:3], c=r.choice([ws[2], ws[1]]))


# -- tostring, tonumber and coercions (basic functions, manual 2.2.1 and 5.1) ------------------------------------------------------------

def tostring_floats(r):
    values = r.sample([
        decimal(r, -999, 999, 3), f"{r.randint(1, 9)} / {r.choice([3, 7, 9, 11])}", f"2^{r.randint(40, 60)}", f"{r.randint(1, 9)}e{r.randint(14, 17)}",
        f"0.1 + 0.{r.randint(1, 9)}", f"{r.randint(10, 99)} / 4", f"{r.randint(1, 9)}e-{r.randint(4, 7)}", f"-{r.randint(1, 99)} / 8",
    ], 4)
    return "\n".join(f"print({v})" for v in values)


def tostring_integers(r):
    a, b = r.randint(1, 99999), r.randint(2, 9)
    return fill('print(@a@ / @b@, @a@ * @b@, 10 / 2)\nprint(tostring(@a@ / 1) .. "", 2^@e@, -@a@ % @b@)\nprint(@big@, @big@ + 1)', a=a, b=b,
                e=r.randint(10, 31), big=str(r.randint(1, 9) * 10 ** r.randint(13, 15)))


def tonumber_bases(r):
    hexv, binv = format(r.randint(0, 4095), "x"), format(r.randint(0, 255), "b")
    base = r.randint(2, 36)
    digit = r.choice(LETTERS + "0123456789")
    return fill('print(tonumber("@h@", 16), tonumber("@b@", 2))\nprint(tonumber("@d@", @base@))\nprint(tonumber("@z@", 36), tonumber("@o@", 8))',
                h=hexv, b=binv, d=digit, base=base, z="".join(r.sample(LETTERS, 2)), o=str(r.randint(0, 99)))


def tonumber_strings(r):
    cases = r.sample([f'" {r.randint(0, 99)} "', f'"0x{format(r.randint(0, 255), "X")}"', f'"{r.randint(1, 9)}e{r.randint(0, 3)}"', '""',
                      f'"{r.randint(1, 99)}a"', f'"{decimal(r, -99, 99, 2)}"', f'".{r.randint(1, 99)}"', f'"{r.randint(1, 9)}."',
                      f'"- {r.randint(1, 9)}"'], 4)
    return "\n".join(f"print(tonumber({c}))" for c in cases)


def string_coercion(r):
    a, b = r.randint(1, 99), r.randint(1, 99)
    return fill('print("@a@" + @b@, "@a@" * "@b@", @a@ .. @b@)\nprint("10" == 10, "@a@" + 0 == @a@, #(@a@ .. ""))\nprint("@c@" .. 1.@d@)', a=a, b=b,
                c=r.choice(WORDS), d=r.randint(0, 9) * 10 + r.randint(0, 9))


def string_compare(r):
    pairs = [(r.choice(WORDS)[: r.randint(1, 5)], r.choice(WORDS)[: r.randint(1, 5)]) for _ in range(3)]
    lines = [f'print({q(a)} < {q(b)}, {q(a.upper())} < {q(b)}, {q(a)} <= {q(a + "x")})' for a, b in pairs]
    lines.append(f'print("{r.randint(1, 99)}" < "{r.randint(1, 99)}", {r.randint(1, 99)} < {r.randint(1, 99)})')
    return "\n".join(lines)


def type_and_tostring(r):
    values = r.sample(["nil", "true", "false", str(r.randint(0, 99)), q(r.choice(WORDS)), decimal(r, -9, 9, 2), "print", "{}", "1 == 1"], 4)
    return "\n".join(f"print(type({v}), {v if v not in ('print', '{}') else '0'})" for v in values)


# -- table library (manual 5.5) and the length operator ---------------------------------------------------------------------------------

def concat_ranges(r):
    values = [r.choice([str(r.randint(0, 99)), q(r.choice(WORDS)[:3]), decimal(r, 0, 9, 1)]) for _ in range(r.randint(4, 7))]
    n = len(values)
    i, j = sorted(r.sample(range(1, n + 1), 2))
    return fill('local t = {@v@}\nprint(table.concat(t, @sep@))\nprint(table.concat(t, "", @i@, @j@))\nprint("[" .. table.concat(t, ",", @j@, @i@) .. "]")',
                v=", ".join(values), sep=q(r.choice([", ", "-", "", " | "])), i=i, j=j)


def insert_positions(r):
    t = ints(r, r.randint(2, 5), 0, 99)
    ops = []
    size = len(t)
    for _ in range(r.randint(2, 4)):
        if r.random() < 0.5:
            ops.append(f"table.insert(t, {r.randint(0, 99)})")
        else:
            ops.append(f"table.insert(t, {r.randint(1, size + 1)}, {r.randint(100, 199)})")
        size += 1
    return fill('local t = @t@\n', t=lua_list(t)) + "\n" + "\n".join(ops) + '\nprint(#t, table.concat(t, " "))'


def remove_positions(r):
    t = ints(r, r.randint(4, 7), 0, 99)
    lines, size = [], len(t)
    for _ in range(r.randint(2, 3)):
        if r.random() < 0.4:
            lines.append("print(table.remove(t))")
        else:
            lines.append(f"print(table.remove(t, {r.randint(1, size)}))")
        size -= 1
    return fill('local t = @t@', t=lua_list(t)) + "\n" + "\n".join(lines) + '\nprint(#t, table.concat(t, ","))'


def sort_numbers(r):
    t = ints(r, r.randint(5, 9), -99, 99)
    return fill('local t = @t@\ntable.sort(t)\nprint(table.concat(t, " "))\nprint(t[1] + t[#t])', t=lua_list(t))


def sort_comparator(r):
    t = ints(r, r.randint(5, 9), -50, 50)
    cmp = r.choice(["a > b", "math.abs(a) < math.abs(b) or (math.abs(a) == math.abs(b) and a < b)", "a % 10 < b % 10 or (a % 10 == b % 10 and a < b)",
                    "(a % 2) < (b % 2) or ((a % 2) == (b % 2) and a > b)"])
    return fill('local t = @t@\ntable.sort(t, function(a, b) return @c@ end)\nprint(table.concat(t, ","))', t=lua_list(sorted(set(t), key=t.index)), c=cmp)


def sort_strings(r):
    ws = r.sample(WORDS, r.randint(4, 7))
    ws = [w.capitalize() if r.random() < 0.3 else w for w in ws]
    cmp = r.choice(["", ", function(a, b) return #a < #b or (#a == #b and a < b) end", ", function(a, b) return a:lower() > b:lower() end",
                    ", function(a, b) return a:sub(-1) < b:sub(-1) or (a:sub(-1) == b:sub(-1) and a < b) end"])
    return fill('local t = @t@\ntable.sort(t@c@)\nprint(table.concat(t, " "))', t=lua_strings(ws), c=cmp)


def sort_records(r):
    names = r.sample(WORDS, r.randint(4, 6))
    rows = ", ".join(f"{{name = {q(n)}, score = {r.randint(1, 9)}}}" for n in names)
    return fill('local t = {@rows@}\ntable.sort(t, function(a, b)\n  if a.score ~= b.score then return a.score @op@ b.score end\n  return a.name < b.name\nend)\n'
                'local out = {}\nfor i, row in ipairs(t) do out[i] = row.name .. ":" .. row.score end\nprint(table.concat(out, " "))', rows=rows,
                op=r.choice(["<", ">"]))


def length_border(r):
    n = r.randint(3, 7)
    t = ints(r, n, 0, 9)
    ops = r.choice([f"t[{n + 1}] = 1", f"t[#t] = nil", f"t[#t + 1] = {r.randint(1, 9)}; t[#t + 1] = 2", f"t[{n + 2}] = 5"])
    return fill('local t = @t@\nprint(#t)\n@ops@\nprint(#t, table.maxn(t))', t=lua_list(t), ops=ops)


def maxn_sparse(r):
    keys = sorted(r.sample(range(1, 40), r.randint(2, 5)))
    body = ", ".join(f"[{k}] = {r.randint(0, 9)}" for k in keys)
    return fill('local t = {@b@}\nprint(table.maxn(t))\nt[@x@] = true\nprint(table.maxn(t), t[@k@])', b=body, x=r.randint(1, 60),
                k=r.choice(keys))


def unpack_ranges(r):
    t = ints(r, r.randint(3, 6), 0, 99)
    i, j = r.randint(1, len(t)), r.randint(1, len(t) + 2)
    return fill('local t = @t@\nprint(unpack(t))\nprint(unpack(t, @i@, @j@))\nprint(select("#", unpack(t, @i@, @j@)))', t=lua_list(t), i=i, j=j)


def ipairs_stops(r):
    t = [str(v) for v in ints(r, r.randint(4, 7), 0, 9)]
    hole = r.randint(2, len(t) - 1)
    t[hole - 1] = "nil"
    return fill('local t = {@t@}\nlocal s, n = 0, 0\nfor i, v in ipairs(t) do s = s + v; n = i end\nprint(n, s)', t=", ".join(t))


def pairs_aggregate(r):
    keys = r.sample(WORDS, r.randint(3, 6))
    body = ", ".join(f"{k} = {r.randint(1, 50)}" for k in keys)
    return fill('local t = {@b@, @v@}\nlocal count, sum = 0, 0\nfor k, v in pairs(t) do count = count + 1; sum = sum + v end\nprint(count, sum, #t)', b=body,
                v=", ".join(str(r.randint(1, 9)) for _ in range(r.randint(0, 3))) or "nil")


# -- math library (manual 5.6) and arithmetic -----------------------------------------------------------------------------------------

def floor_ceil(r):
    xs = [decimal(r, -99, 99, 2) for _ in range(3)]
    return "\n".join(f"print(math.floor({x}), math.ceil({x}), math.floor(-({x})))" for x in xs)


def fmod_versus_modulo(r):
    a, b = r.randint(-50, 50), r.choice([n for n in range(-9, 10) if n])
    x, y = decimal(r, -20, 20, 1), r.choice(["3", "-3", "2.5", "-0.5"])
    return fill('print(math.fmod(@a@, @b@), @a@ % @b@)\nprint(math.fmod(@x@, @y@), @x@ % @y@)', a=a, b=b, x=x, y=y)


def modf_parts(r):
    xs = [decimal(r, -999, 999, 3) for _ in range(2)] + [str(r.randint(-9, 9))]
    return "\n".join(f"print(math.modf({x}))" for x in xs)


def frexp_parts(r):
    xs = [r.choice([decimal(r, -999, 999, 2), str(2 ** r.randint(0, 20)), f"1/{2 ** r.randint(1, 8)}", "0"]) for _ in range(3)]
    return "\n".join(f"print(math.frexp({x}))" for x in xs)


def ldexp_values(r):
    pairs = [(r.choice([decimal(r, -9, 9, 3), "0.5", "0.75"]), r.randint(-6, 12)) for _ in range(3)]
    return "\n".join(f"print(math.ldexp({m}, {e}))" for m, e in pairs)


def huge_values(r):
    a = r.randint(1, 999)
    return fill('print(math.huge, -math.huge)\nprint(math.huge > @a@, -math.huge < -@a@, @a@ / 0 == math.huge)\nprint(math.max(@a@, math.huge), math.min(-math.huge, @a@))\n'
                'print(math.floor(@x@ / 0), math.huge - @a@ == math.huge)', a=a, x=r.choice(["1", "-1"]))


def max_min(r):
    xs = [r.choice([str(r.randint(-99, 99)), decimal(r, -9, 9, 2)]) for _ in range(r.randint(3, 6))]
    return fill('print(math.max(@x@), math.min(@x@))\nprint(math.max(@y@), math.min(@y@, @z@))', x=", ".join(xs), y=xs[0], z=r.randint(-99, 99))


def abs_sqrt_pow(r):
    a, b = r.randint(-99, 99), r.choice([4, 9, 16, 25, 2, 10, 49, 3])
    return fill('print(math.abs(@a@), math.sqrt(@b@), math.pow(@c@, @d@))\nprint(@c@ ^ @d@, @b@ ^ 0.5, (-@c@) ^ 2, -@c@ ^ 2)', a=a, b=b,
                c=r.randint(2, 9), d=r.randint(0, 6))


def modulo_floats(r):
    pairs = [(r.choice([str(r.randint(-30, 30)), decimal(r, -20, 20, 1)]), r.choice(["3", "-3", "0.5", "2.5", "-4", "7"])) for _ in range(3)]
    return "\n".join(f"print({a} % {b}, {a} - math.floor({a} / {b}) * {b})" for a, b in pairs)


def integer_division(r):
    a, b = r.randint(-99, 99), r.choice([n for n in range(-9, 10) if n])
    return fill('local a, b = @a@, @b@\nprint(math.floor(a / b), a / b, a % b)\nprint(math.floor(a / b) * b + a % b == a)', a=a, b=b)


def arithmetic_precedence(r):
    a, b, c = r.randint(1, 9), r.randint(1, 9), r.randint(1, 4)
    exprs = r.sample([f"{a} + {b} * {c}", f"-{a} ^ {c}", f"{a} ^ {c} ^ 2", f"({a} + {b}) % {c + 1}", f"{a} - -{b}", f"{a} .. {b} + {c}",
                      f"2 ^ -{c}", f"{a} / {b} * {b}", f"not {a} == {b}"], 4)
    return "\n".join(f"print({e})" for e in exprs)


def number_formatting_mix(r):
    x = decimal(r, -9999, 9999, 3)
    return fill('local x = @x@\nprint(x, string.format("%.2f", x), string.format("%5.0f", x), math.floor(x + 0.5))\nprint(string.format("%d%%", @p@), tostring(x * 1000))',
                x=x, p=r.randint(0, 100))


# -- core semantics: varargs, closures, scope, metatables, control flow -------------------------------------------------------------

def select_varargs(r):
    args = [r.choice([str(r.randint(0, 99)), "nil", q(r.choice(WORDS)[:3])]) for _ in range(r.randint(2, 5))]
    k = r.randint(1, len(args))
    return fill('local function f(...)\n  return select("#", ...), (select(@k@, ...))\nend\nprint(f(@a@))\nprint(select(-1, @a@))', a=", ".join(args), k=k)


def vararg_table(r):
    args = [r.choice([str(r.randint(0, 99)), q(r.choice(WORDS)[:3])]) for _ in range(r.randint(2, 5))]
    return fill('local function pack(...)\n  local t = {...}\n  return #t, t[1], t[#t]\nend\nprint(pack(@a@))\nprint(pack())\nprint((pack(@a@)))', a=", ".join(args))


def multiple_returns(r):
    a, b, c = ints(r, 3, 0, 99)
    return fill('local function f() return @a@, @b@, @c@ end\nlocal x, y = f()\nprint(x, y)\nprint(f(), "end")\nprint((f()))\nlocal t = {f(), f()}\nprint(#t)',
                a=a, b=b, c=c)


def closure_counter(r):
    start, step, n = r.randint(0, 20), r.randint(1, 5), r.randint(2, 5)
    return fill('local function counter(s)\n  local n = s\n  return function() n = n + @step@; return n end\nend\nlocal a, b = counter(@start@), counter(@other@)\n'
                'for i = 1, @n@ do a() end\nprint(a(), b(), a())', step=step, start=start, other=r.randint(0, 50), n=n)


def closure_loop(r):
    n = r.randint(3, 6)
    k = r.randint(1, n)
    return fill('local fs = {}\nfor i = 1, @n@ do\n  local j = i * @m@\n  fs[i] = function() return i + j end\nend\nprint(fs[1](), fs[@k@](), #fs)', n=n,
                m=r.randint(2, 9), k=k)


def shared_upvalue(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill('local function make()\n  local v = @a@\n  local function get() return v end\n  local function add(d) v = v + d end\n  return get, add\nend\n'
                'local get, add = make()\nadd(@b@)\nadd(@c@)\nprint(get())', a=a, b=b, c=r.randint(-9, 9))


def metatable_index(r):
    w = r.sample(WORDS, 3)
    default = r.randint(0, 9)
    return fill('local t = setmetatable({@a@ = 1}, {__index = function(t, k) return #k + @d@ end})\nprint(t.@a@, t.@b@, rawget(t, "@b@"))\n'
                'local base = {@c@ = "x"}\nlocal obj = setmetatable({}, {__index = base})\nprint(obj.@c@, obj.@a@)', a=w[0], b=w[1], c=w[2], d=default)


def metatable_arithmetic(r):
    a, b = r.randint(1, 20), r.randint(1, 20)
    return fill('local mt = {}\nmt.__add = function(x, y) return setmetatable({v = x.v + y.v}, mt) end\nmt.__eq = function(x, y) return x.v == y.v end\n'
                'mt.__lt = function(x, y) return x.v < y.v end\nmt.__tostring = function(x) return "V(" .. x.v .. ")" end\n'
                'local p, q = setmetatable({v = @a@}, mt), setmetatable({v = @b@}, mt)\nprint(tostring(p + q), p == q, p < q, q <= p)', a=a, b=b)


def metatable_call_concat(r):
    w = r.choice(WORDS)
    return fill('local obj = setmetatable({name = "@w@"}, {\n  __call = function(self, x) return self.name .. x end,\n'
                '  __concat = function(a, b) return "cat" end,\n})\nprint(obj(@n@), obj .. "x", "x" .. obj)', w=w, n=r.randint(0, 99))


def metatable_newindex(r):
    ws = r.sample(WORDS, 3)
    return fill('local log = {}\nlocal t = setmetatable({}, {__newindex = function(t, k, v) log[#log + 1] = k; rawset(t, k, v * 2) end})\n'
                't.@a@ = @x@\nt.@b@ = @y@\nt.@a@ = 1\nprint(t.@a@, t.@b@, table.concat(log, ","))', a=ws[0], b=ws[1], x=r.randint(1, 9), y=r.randint(1, 9))


def length_ignores_len(r):
    n = r.randint(1, 6)
    return fill('local t = setmetatable(@t@, {__len = function() return 99 end})\nprint(#t, #"@w@")', t=lua_list(ints(r, n, 0, 9)), w=r.choice(WORDS))


def and_or_values(r):
    vals = ["nil", "false", "0", '""', str(r.randint(1, 9)), q(r.choice(WORDS)[:3])]
    lines = []
    for _ in range(3):
        a, b, c = r.choice(vals), r.choice(vals), r.choice(vals)
        lines.append(f"print({a} and {b} or {c}, {a} or {b}, not {a})")
    return "\n".join(lines)


def numeric_for(r):
    start, stop = r.randint(-5, 10), r.randint(-5, 10)
    step = r.choice(["1", "-1", "2", "-2", "0.5", "-1.5", "3"])
    return fill('local out = {}\nfor i = @a@, @b@, @s@ do out[#out + 1] = i end\nprint(#out, table.concat(out, " "))', a=start, b=stop, s=step)


def loop_control(r):
    n, k = r.randint(5, 15), r.randint(2, 5)
    return fill('local i, s = 0, 0\nwhile true do\n  i = i + 1\n  if i > @n@ then break end\n  if i % @k@ ~= 0 then s = s + i end\nend\n'
                'local j = @k@\nrepeat local d = j * 2; j = j + 1 until d > @n@\nprint(i, s, j)', n=n, k=k)


def recursion(r):
    n = r.randint(5, 18)
    which = r.choice([
        'local function f(n) if n < 2 then return n end return f(n - 1) + f(n - 2) end',
        'local function f(n) if n == 0 then return 1 end return n * f(n - 1) end',
        'local function f(n) if n == 0 then return 0 end return n % 10 + f(math.floor(n / 10)) end',
        'local function f(n) if n == 1 then return 0 end if n % 2 == 0 then return 1 + f(n / 2) end return 1 + f(3 * n + 1) end',
    ])
    return fill('@f@\nprint(f(@n@), f(@m@))', f=which, n=n, m=r.randint(1, 9))


def pcall_errors(r):
    w = r.choice(WORDS)
    which = r.choice([f'error("{w}", 0)', f'error({{code = {r.randint(1, 99)}}})', f'local x = nil; return x.{w}', f'return 1 + "{w}"',
                      f'return error("{w}", 0) .. "never"', 'return #nil'])
    shown = 'print(ok, type(err) == "table" and err.code or err)' if "code" in which else 'print(ok, type(err))'
    if "error(\"" in which and "{" not in which:
        shown = 'print(ok, err)'
    return fill('local ok, err = pcall(function() @w@ end)\n@s@\nprint(pcall(function() return @a@, @b@ end))', w=which, s=shown,
                a=r.randint(0, 9), b=q(w[:3]))


def multiple_assignment(r):
    a, b, c = ints(r, 3, 0, 99)
    return fill('local a, b, c = @a@, @b@\nprint(a, b, c)\na, b = b, a\nprint(a, b)\nlocal t = {}\nlocal i = 1\ni, t[i] = i + 1, @c@\nprint(i, t[1], t[2])',
                a=a, b=b, c=c)


def scope_shadowing(r):
    a, b = r.randint(1, 9), r.randint(10, 99)
    return fill('local x = @a@\ndo\n  local x = x + @b@\n  print(x)\nend\nprint(x)\nfor x = 1, 2 do end\nprint(x)\nlocal function f() x = x * 2 end\nf()\nprint(x)', a=a, b=b)


def string_methods_chain(r):
    w = r.sample(WORDS, 2)
    return fill('local s = ("@a@-@b@"):upper():gsub("%-", " ")\nprint(s, #s)\nprint(("@a@"):rep(2, "x"):len(), ("%d"):format(@n@))', a=w[0], b=w[1],
                n=r.randint(0, 999))


TEMPLATES: dict[str, Callable[[random.Random], str]] = {
    "string.format.int-width": format_int_width,
    "string.format.int-of-float": format_int_of_float,
    "string.format.fixed": format_fixed,
    "string.format.general": format_general,
    "string.format.exponent": format_exponent,
    "string.format.hex-octal": format_hex_octal,
    "string.format.quoted": format_quoted,
    "string.format.strings": format_strings,
    "string.char-byte": format_char_byte,
    "string.byte.ranges": byte_ranges,
    "string.sub.indices": sub_indices,
    "string.rep-reverse-case": rep_reverse_case,
    "string.len.escapes": length_escapes,
    "string.find.plain": find_plain,
    "string.find.pattern": find_pattern,
    "string.match.captures": match_captures,
    "string.match.position": match_position,
    "string.gmatch.words": gmatch_words,
    "string.gmatch.pairs": gmatch_pairs,
    "string.gsub.string": gsub_string,
    "string.gsub.table": gsub_table,
    "string.gsub.function": gsub_function,
    "string.gsub.limit": gsub_limit,
    "string.gsub.trim": gsub_trim,
    "pattern.classes": pattern_classes,
    "pattern.lazy-greedy": pattern_lazy_greedy,
    "pattern.balanced": pattern_balanced,
    "pattern.anchors": pattern_anchors,
    "tostring.floats": tostring_floats,
    "tostring.integers": tostring_integers,
    "tonumber.bases": tonumber_bases,
    "tonumber.strings": tonumber_strings,
    "coercion.string-number": string_coercion,
    "compare.strings": string_compare,
    "basic.type": type_and_tostring,
    "table.concat": concat_ranges,
    "table.insert": insert_positions,
    "table.remove": remove_positions,
    "table.sort.numbers": sort_numbers,
    "table.sort.comparator": sort_comparator,
    "table.sort.strings": sort_strings,
    "table.sort.records": sort_records,
    "table.length-border": length_border,
    "table.maxn": maxn_sparse,
    "basic.unpack": unpack_ranges,
    "basic.ipairs": ipairs_stops,
    "basic.pairs-aggregate": pairs_aggregate,
    "math.floor-ceil": floor_ceil,
    "math.fmod-modulo": fmod_versus_modulo,
    "math.modf": modf_parts,
    "math.frexp": frexp_parts,
    "math.ldexp": ldexp_values,
    "math.huge": huge_values,
    "math.max-min": max_min,
    "math.abs-sqrt-pow": abs_sqrt_pow,
    "arith.modulo-floats": modulo_floats,
    "arith.integer-division": integer_division,
    "arith.precedence": arithmetic_precedence,
    "format.number-mix": number_formatting_mix,
    "varargs.select": select_varargs,
    "varargs.table": vararg_table,
    "core.multiple-returns": multiple_returns,
    "closure.counter": closure_counter,
    "closure.loop": closure_loop,
    "closure.shared-upvalue": shared_upvalue,
    "metatable.index": metatable_index,
    "metatable.arithmetic": metatable_arithmetic,
    "metatable.call-concat": metatable_call_concat,
    "metatable.newindex": metatable_newindex,
    "metatable.len-ignored": length_ignores_len,
    "core.and-or": and_or_values,
    "core.numeric-for": numeric_for,
    "core.loop-control": loop_control,
    "core.recursion": recursion,
    "basic.pcall-error": pcall_errors,
    "core.multiple-assignment": multiple_assignment,
    "core.scope": scope_shadowing,
    "string.method-chain": string_methods_chain,
}
