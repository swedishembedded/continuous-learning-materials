# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams that no learner has seen for its clients.
# If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by sending an
# email to info@swedishembedded.com.
"""The program templates of a counterfactual Lua 5.1 dialect's exam family (``python -m predict generate-exam --language lua51-dialect-a=PATH``).

A dialect is Lua 5.1.5 with a few documented rule changes (``DIALECT.md`` beside its interpreter), run by its own interpreter. An exam of a
dialect draws two kinds of family, the first of which is what keeps unchanged behaviour in the examination:

* ordinary families: the Lua 5.1 families of ``programs.py`` and ``programs_v2.py`` whose programs do not touch the dialect's changed rules
  (``ordinary``: a family qualifies when none of ``PROBES`` seeded draws matches the rule's ``TOUCHES`` pattern), so the dialect's
  interpreter and stock Lua print the same for them. They show whether ordinary behaviour survives while the changed rules are learned;
* rule families: ``RULES[<documented dialect>]``, written from that dialect's ``DIALECT.md``, each exercising one changed rule in
  ordinary-looking code (``plus-concat``: ``+`` joins two strings and ``..`` does not exist; ``zero-index``: string positions start at 0).

The documented dialect is read from the interpreter's own banner (``Lua 5.1.5-plus-concat``), not from the exam's label, so the label an
examiner gives (``lua51-dialect-a``) says nothing about the rules. An interpreter whose banner names no documented dialect gets the ordinary
families only. Family names carry the label (``<label>.<family>``), so every label draws its own programs from its own streams. The rules of
``programs.py`` hold for every template: deterministic, address-free, bounded output; the dialect's interpreter derives the reference."""

from __future__ import annotations

import random
import re
from collections.abc import Callable
from pathlib import Path

from . import programs, programs_v2
from .programs import WORDS, fill, ints, q, words

Template = Callable[[random.Random], str]
PROBES = 8

# What a program must not contain to be unaffected by a dialect's rules (a pattern over the program text; false positives only drop a family).
TOUCHES = {
    "plus-concat": re.compile(r"(?<!\.)\.\.(?!\.)|[\"'\]]\s*\+|\+\s*[\"'\[]"),  # `..`, or `+` beside a string literal
    "zero-index": re.compile(r"\b(sub|byte|find|match)\b|#|[\"'][^\"'\n]*\(\)"),
}


def _word(r: random.Random) -> str:
    return r.choice(WORDS)


# -- plus-concat: `+` joins two strings, `..` is a syntax error -------------------------------------------------------------------------

def pc_pair(r):
    a, b = words(r, 2)
    return fill('local a, b = @a@, @b@\nprint(a + b, b + a, a + "-" + b, #(a + b), (a + b):upper())', a=q(a), b=q(b))


def pc_chain_with_empty(r):
    ws = words(r, 4)
    return fill('local parts = {@ws@}\nlocal s = ""\nfor i = 1, #parts do\n  s = s + parts[i]\n  print(i, s, #s)\nend\nprint(s + "" + "", "" + "" == "")',
                ws=", ".join(q(w) for w in ws))


def pc_digits_join_not_add(r):
    a, b, c = r.randint(1, 99), r.randint(1, 99), r.randint(1, 9)
    return fill('print("@a@" + "@b@", "@a@" + @b@, @a@ + "@b@", ("@a@" + "@b@") * @c@)\nprint(tonumber("@a@" + "@b@") - @a@, type("@a@" + "@b@"), type("@a@" + @b@))',
                a=a, b=b, c=c)


def pc_number_to_string_join(r):
    n, m = r.randint(0, 999), r.randint(1, 50)
    unit = r.choice(["px", "kg", "ms", "%"])
    return fill('local function label(n, unit) return tostring(n) + unit end\nprint(label(@n@, "@u@"), label(@m@ * 2, "@u@"), label(@n@ / @m@, "@u@"))\nprint(label(@n@, "") + label(@m@, "!"))',
                n=n, m=m, u=unit)


def pc_error_on_mixed(r):
    w, n = _word(r), r.randint(1, 50)
    return fill('local function try(f, ...)\n  local ok, err = pcall(f, ...)\n  return ok, (tostring(err):gsub("^[^:]*:%d+: ", ""))\nend\n'
                'print(try(function() return @w@ + @n@ end))\nprint(try(function() return @n@ + @w@ end))\nprint(try(function() return @w@ + @w@ end))\n'
                'print(try(function() return "@n@" + @n@ end))\nprint(try(function() return {} + @w@ end))', w=q(w), n=n)


def pc_precedence_is_additive(r):
    a, b, c = r.randint(1, 9), r.randint(1, 9), r.randint(1, 9)
    w1, w2 = words(r, 2)
    return fill('print(@a@ + @b@ + @c@, @a@ + @b@ * @c@, @a@ - @b@ + @c@, -@a@ + @b@, 2 ^ 2 + @c@)\nprint((pcall(function() return @w1@ + @w2@ - @a@ end)))\n'
                'print((@w1@ + @w2@):len(), select("#", @w1@ + @w2@, @w2@ + @w1@), @w1@ + @w2@ == @w2@ + @w1@, @w1@ + "" == @w1@)',
                a=a, b=b, c=c, w1=q(w1), w2=q(w2))


def pc_concat_metamethod_never_runs(r):
    w, n = _word(r), r.randint(1, 9)
    return fill('local calls = {}\nlocal mt = {\n  __concat = function(a, b) calls[#calls + 1] = "concat"; return "C" end,\n  __add = function(a, b) calls[#calls + 1] = "add"; return "A@n@" end,\n}\n'
                'local t = setmetatable({}, mt)\nprint(t + @w@, @w@ + t, t + t, #calls, calls[1], calls[2])\nprint(rawequal(getmetatable(t), mt), select("#", t + 1))',
                w=q(w), n=n)


def pc_string_metatable_cannot_change_it(r):
    a, b = words(r, 2)
    return fill('getmetatable("").__add = function(x, y) return "meta" end\nprint(@a@ + @b@, "x" + "y", pcall(function() return @a@ + 1 end))\nprint(pcall(function() return 1 + @a@ end))',
                a=q(a), b=q(b))


def pc_loop_builds_strings(r):
    n, w = r.randint(3, 7), _word(r)
    sep = r.choice(["-", ",", ";", "|"])
    return fill('local function join(list, sep)\n  local out = ""\n  for i, v in ipairs(list) do\n    out = (i == 1) and v or (out + sep + v)\n  end\n  return out\nend\nlocal xs = {}\n'
                'for i = 1, @n@ do xs[i] = (@w@):sub(1, i) end\nprint(join(xs, @sep@))\nprint(join({}, @sep@) == "", join({@w@}, @sep@), #join(xs, @sep@))',
                n=n, w=q(w), sep=q(sep))


def pc_table_keys_and_format(r):
    w = _word(r)
    n = r.randint(2, 5)
    return fill('local t = {}\nfor i = 1, @n@ do t[@w@ + tostring(i)] = i * i end\nlocal keys = {}\nfor k in pairs(t) do keys[#keys + 1] = k end\ntable.sort(keys)\n'
                'print(table.concat(keys, " "), t[@w@ + "2"], t[@w@ + tostring(@n@)], t[@w@])', w=q(w), n=n)


def pc_method_chain(r):
    a, b = words(r, 2)
    n = r.randint(2, 4)
    return fill('local s = (@a@):upper() + (@b@):lower()\nprint(s, (s + s):len(), (s + s):sub(@n@, @n@ + 2), s:rep(2) + "!", (@a@ + @b@):reverse())\nprint(string.format("%s|%5s", @a@ + @b@, "x" + "y"))',
                a=q(a), b=q(b), n=n)


def pc_embedded_zero_and_long_strings(r):
    a, b = words(r, 2)
    return fill('local z = "@a@\\0@b@"\nlocal j = z + "!" + z\nprint(#z, #j, j:byte(@k@), j:find("\\0", 1, true))\nprint([[a..b]] + "c", "x..y" + [==[]]..]==], #("..." + ".."))',
                a=a, b=b, k=len(a) + 1)


def pc_sort_built_keys(r):
    ws = words(r, 5)
    return fill('local items = {}\nfor i, w in ipairs({@ws@}) do items[i] = w:sub(1, 2) + w:sub(-2) end\ntable.sort(items)\nprint(table.concat(items, ","))\ntable.sort(items, function(x, y) return x + "z" > y + "z" end)\nprint(table.concat(items, ","))',
                ws=", ".join(q(w) for w in ws))


def pc_varargs_join(r):
    ws = words(r, 4)
    return fill('local function cat(...)\n  local s = ""\n  for i = 1, select("#", ...) do s = s + tostring((select(i, ...))) end\n  return s\nend\nprint(cat(@ws@))\nprint(cat(), cat(1, 2, 3), cat(nil, true), cat(@a@ + @a@))',
                ws=", ".join(q(w) for w in ws), a=q(ws[0]))


def pc_tostring_and_coercion_in_library(r):
    n = r.randint(10, 99)
    w = _word(r)
    return fill('print(("@w@"):rep(2) + "|", string.rep("ab", 3) + tostring(@n@), table.concat({@n@, "x", @n@}, "+"))\n'
                'print(tostring(@n@) + tostring(@n@) == "@n@@n@", pcall(function() return @n@ + 0 + "" end))', w=w, n=n)


# -- zero-index: string positions start at 0 and `#s` is string.len(s) - 1 -------------------------------------------------------------

def zi_sub_basic(r):
    w = _word(r) + _word(r)
    i, j = r.randint(0, 3), r.randint(2, 8)
    return fill('local s = @w@\nprint(s:sub(@i@, @j@), s:sub(@i@), s:sub(0, 0), s:sub(0, 1), s:sub(@j@, @i@), s:sub(#s, #s))', w=q(w), i=i, j=j)


def zi_sub_negative_and_clamp(r):
    w = _word(r) + _word(r)
    a, b = r.randint(1, 5), r.randint(10, 30)
    return fill('local s = @w@\nprint(s:sub(-@a@), s:sub(0, -@a@), s:sub(-@a@, -1), s:sub(-@b@, 2), s:sub(@b@), s:sub(0, @b@) == s, s:sub(-100, 100) == s)', w=q(w), a=a, b=b)


def zi_byte_defaults(r):
    w = _word(r)
    i, j = r.randint(0, 2), r.randint(2, 4)
    return fill('local s = @w@\nprint(s:byte(), s:byte(@i@), s:byte(@i@, @j@))\nprint(select("#", s:byte(5, 4)), select("#", s:byte(@j@, @i@)), select("#", s:byte(0, -1)), s:byte(-1))',
                w=q(w), i=i, j=j)


def zi_find_zero_based(r):
    w = _word(r) + _word(r)
    ch = r.choice(w)
    return fill('local s = @w@\nprint(s:find(@c@), s:find(@c@, 1, true), s:find(@c@ .. "+"), s:find(@c@, #s), s:find("zzz"))\nprint(s:find(""), s:find("", #s), s:find("", 100), string.find(s, s:sub(2, 4)))',
                w=q(w), c=q(ch))


def zi_find_init(r):
    w = _word(r) * 2
    ch = r.choice(w)
    n = r.randint(0, 5)
    return fill('local s = @w@\nlocal init, hits = 0, {}\nwhile true do\n  local a, b = s:find(@c@, init, true)\n  if not a then break end\n  hits[#hits + 1] = a .. ":" .. b\n  init = b + 1\nend\nprint(table.concat(hits, " "), s:find(@c@, @n@), s:find(@c@, -1))',
                w=q(w), c=q(ch), n=n)


def zi_find_captures(r):
    a, b = words(r, 2)
    return fill('local s = @a@ .. "=" .. @b@\nprint(s:find("(%a+)=(%a+)"))\nprint(s:find("(%a+)=(%a+)", 1))\nprint(s:find("=", 0, true), s:find("()=()"))\nprint(s:match("^(%a)(%a*)"))', a=q(a), b=q(b))


def zi_match_position_captures(r):
    ws = words(r, 3)
    return fill('local s = @s@\nprint(s:match("()%a+()"))\nprint(s:match("()%s()", 2))\nprint(s:match("%a+()", 0), s:match("()$"), s:match("^()"), #s)\nprint(string.match(s, "(%a+) ()(%a+)"))',
                s=q(" ".join(ws)))


def zi_gmatch_gsub_positions(r):
    ws = words(r, 3)
    return fill('local s = @s@\nlocal at = {}\nfor p, w in s:gmatch("()(%a+)") do at[#at + 1] = w .. "@" .. p end\nprint(table.concat(at, " "))\nprint((s:gsub("()(%a)", function(p, c) return p % 2 == 0 and c:upper() or c end)))\nprint((s:gsub("%a+()", "<%1>")))',
                s=q(" ".join(ws)))


def zi_length_operator(r):
    ws = ["", _word(r), _word(r) + _word(r)]
    return fill('local ws = {@ws@}\nfor i, w in ipairs(ws) do print(i, #w, w:len(), #w == w:len() - 1, #(w .. w)) end\nprint(#"", #"a", #"ab", #{}, #{1, 2, 3}, string.len(""))\nlocal t = {"x", "y"}\nprint(#t, #t[1], #t[2], #table.concat(t, "-"))',
                ws=", ".join(q(w) for w in ws))


def zi_char_loop_idioms(r):
    w = _word(r) + r.choice(["", "x", "yz", "-", "_1", "7"])
    return fill('local s = @w@\nlocal out = {}\nfor i = 0, #s do out[#out + 1] = s:sub(i, i):upper() end\nprint(table.concat(out, "."))\nlocal rev = ""\nfor i = #s, 0, -1 do rev = rev .. s:sub(i, i) end\nprint(rev, rev == s:reverse())\nlocal codes = {}\nfor i = 0, #s do codes[#codes + 1] = s:byte(i) end\nprint(table.concat(codes, " "))',
                w=q(w))


def zi_split_and_pad_helpers(r):
    a, b = words(r, 2)
    sep = r.choice([",", ";", ":"])
    return fill('local function split(s, sep)\n  local out, from = {}, 0\n  while true do\n    local i = s:find(sep, from, true)\n    if not i then out[#out + 1] = s:sub(from); break end\n    out[#out + 1] = s:sub(from, i - 1)\n    from = i + 1\n  end\n  return out\nend\n'
                'local parts = split(@a@ .. @sep@ .. @b@ .. @sep@ .. "z", @sep@)\nprint(#parts, table.concat(parts, "|"))\nprint(table.concat(split("", @sep@), "|") == "", #split(@sep@, @sep@))',
                a=q(a), b=q(b), sep=q(sep))


def zi_tokenizer(r):
    xs = ints(r, 3, 1, 99)
    ops = [r.choice("+-*") for _ in range(2)]
    text = f"{xs[0]} {ops[0]} {xs[1]}{ops[1]}{xs[2]}"
    return fill('local src = @t@\nlocal pos, tokens = 0, {}\nwhile pos < #src + 1 do\n  local a, b = src:find("^%s+", pos)\n  if a then pos = b + 1 end\n  a, b = src:find("^%d+", pos)\n  if a then tokens[#tokens + 1] = "N" .. src:sub(a, b); pos = b + 1\n  else\n    local c = src:sub(pos, pos)\n    if c == "" then break end\n    tokens[#tokens + 1] = "O" .. c\n    pos = pos + 1\n  end\nend\nprint(table.concat(tokens, " "), #tokens, pos, #src)',
                t=q(text))


def zi_unchanged_controls(r):
    w = _word(r)
    xs = ints(r, 4, 1, 40)
    return fill('local t = {@xs@}\ntable.insert(t, 1, 0)\nprint(#t, t[1], t[#t], select("#", unpack(t)), table.concat(t, ","), (@w@):len(), (@w@):upper(), (@w@):rep(2, "-"), (@w@):reverse())\n'
                'print(string.format("%5.1f|%-4s|%d", 2.25, "ab", 7), ("%s"):format(#t), math.floor(2.5), tostring(nil))', xs=", ".join(map(str, xs)), w=q(w))


def zi_pattern_anchors_and_replace(r):
    w = _word(r) + _word(r)
    return fill('local s = @w@\nprint((s:gsub(@c@, "#")), (s:gsub("^" .. s:sub(0, 1), "^")), s:find("^" .. s:sub(0, 2)), s:find(s:sub(-2) .. "$"))\nprint(s:sub(s:find(@c@)) , s:sub(0, (s:find(@c@))))',
                w=q(w), c=q(r.choice(w)))


RULES: dict[str, dict[str, Template]] = {
    "plus-concat": {
        name.removeprefix("pc_").replace("_", "-"): fn for name, fn in sorted(globals().items(), key=lambda kv: getattr(kv[1], "__code__", None) and kv[1].__code__.co_firstlineno or 0)
        if name.startswith("pc_") and callable(fn)
    },
    "zero-index": {
        name.removeprefix("zi_").replace("_", "-"): fn for name, fn in sorted(globals().items(), key=lambda kv: getattr(kv[1], "__code__", None) and kv[1].__code__.co_firstlineno or 0)
        if name.startswith("zi_") and callable(fn)
    },
}


def documented_dialect(banner: str) -> str | None:
    """The documented dialect an interpreter's version banner names (``Lua 5.1.5-plus-concat  Copyright ...``), None when it names none."""
    return next((name for name in RULES if f"-{name}" in banner), None)


def ordinary(dialect: str | None) -> dict[str, Template]:
    """The Lua 5.1 families (``programs`` then ``programs_v2``) none of whose probe draws touches ``dialect``'s changed rules; every family
    when the dialect is unknown."""
    pool = {**programs.TEMPLATES, **programs_v2.TEMPLATES}
    touches = TOUCHES.get(dialect or "")
    if touches is None:
        return pool
    return {family: template for family, template in pool.items()
            if not any(touches.search(template(random.Random(f"probe/{dialect}/{family}/{i}"))) for i in range(PROBES))}


def templates(label: str, banner: str = "") -> dict[str, Template]:
    """The families of the exam labelled ``label`` whose interpreter prints ``banner``: ordinary families, then the rule families."""
    dialect = documented_dialect(banner)
    base = {f"{label}.{family}": template for family, template in ordinary(dialect).items()}
    rules = {f"{label}.rule.{family}": template for family, template in RULES.get(dialect or "", {}).items()}
    return {**base, **rules}


def sources() -> list[Path]:
    """The files whose bytes freeze a dialect's template set."""
    return [Path(programs.__file__), Path(programs_v2.__file__), Path(__file__)]
