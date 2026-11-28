# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams that no learner has seen for its clients.
# If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by sending an
# email to info@swedishembedded.com.
"""Template set v2 of the environment's Lua 5.1 exam generator: families no earlier exam has examined (``python -m predict generate-exam --families``).

``programs.TEMPLATES`` (set ``v1``) is frozen: a seed with it must keep giving the exams already drawn. These families cover what v1 touches
only lightly: closures and upvalue sharing, varargs and ``select``, the metamethods Lua 5.1 honours, coroutines, gsub with function and table
replacements, frontier and balanced patterns, number bases, sort comparators, assignment order, recursion, error values and levels,
``setfenv``/``loadstring``, custom iterators, and small interpreters and state machines written in Lua. The rules of ``programs.py`` hold:
a template is a function of a seeded ``random.Random``, draws its literals from it, prints only deterministic, address-free output, and the
pinned interpreter derives the reference (``exam.py``). Changing a template changes the set's digest; add families, never edit one that an
exam has been drawn from."""

from __future__ import annotations

import random
from collections.abc import Callable

from .programs import WORDS, decimal, fill, ints, lua_list, lua_strings, q


def _ident(r: random.Random) -> str:
    return r.choice(["acc", "total", "state", "count", "hits", "n", "box", "cell"])


# -- closures -------------------------------------------------------------------------------------------------------------------------

def closure_accumulator(r):
    step, start = r.randint(1, 9), r.randint(-5, 20)
    calls = r.randint(3, 6)
    return fill('local function make(start, step)\n  local v = start\n  return function(k)\n    v = v + step * (k or 1)\n    return v\n  end\nend\n'
                'local a, b = make(@s@, @d@), make(@s2@, @d2@)\nlocal out = {}\nfor i = 1, @n@ do\n  out[#out + 1] = a(i) .. ":" .. b()\nend\n'
                'print(table.concat(out, " "))', s=start, d=step, s2=r.randint(0, 9), d2=r.randint(1, 4), n=calls)


def closure_get_set_pair(r):
    a, b, c = ints(r, 3, -9, 30)
    return fill('local function cell(v)\n  return function() return v end, function(x) v = x end\nend\n'
                'local get1, set1 = cell(@a@)\nlocal get2, set2 = cell(@b@)\nset1(get1() + @c@)\nprint(get1(), get2())\nset2(get1() * 2)\n'
                'print(get1(), get2())', a=a, b=b, c=c)


def closure_while_capture(r):
    n, k = r.randint(3, 6), r.randint(2, 30)
    return fill('local fs = {}\nlocal i = 1\nwhile i <= @n@ do\n  local j = i * @k@\n  fs[i] = function() j = j + @d@; return i, j end\n  i = i + 1\nend\n'
                'for x = 1, @n@ do\n  print(fs[x]())\nend\nprint(fs[1]())', n=n, k=k, d=r.randint(1, 9))


def closure_nested_levels(r):
    a, b, c = r.randint(1, 9), r.randint(1, 9), r.randint(1, 9)
    return fill('local x = @a@\nlocal function outer()\n  local y = @b@\n  return function()\n    local z = @c@\n    return function()\n      x, y, z = x + 1, y * 2, z - 1\n'
                '      return x + y + z\n    end\n  end\nend\nlocal f, g = outer(), outer()\nlocal h1, h2 = f(), g()\n'
                'print(h1(), h1(), h2(), h1(), x)', a=a, b=b, c=c)


def closure_memoize(r):
    n = r.randint(4, 9)
    k = r.randint(2, 12)
    return fill('local calls = 0\nlocal function slow(x) calls = calls + 1; return x * x + @k@ end\nlocal function memo(f)\n  local cache = {}\n'
                '  return function(x)\n    local v = cache[x]\n    if v == nil then v = f(x); cache[x] = v end\n    return v\n  end\nend\n'
                'local fast = memo(slow)\nlocal sum = 0\nfor i = 1, @n@ do sum = sum + fast(i % @m@) end\nprint(sum, calls)', k=k, n=n * 2, m=n)


def closure_compose_curry(r):
    a, b, x = r.randint(2, 9), r.randint(1, 9), r.randint(1, 20)
    ops = r.sample(["add", "mul", "sub"], 2)
    table = {"add": "function(v) return v + %d end" % a, "mul": "function(v) return v * %d end" % b, "sub": "function(v) return v - %d end" % (a + b)}
    return fill('local function compose(f, g) return function(...) return f(g(...)) end end\nlocal function curry(f, a) return function(b) return f(a, b) end end\n'
                'local p = @p@\nlocal q = @q@\nprint(compose(p, q)(@x@), compose(q, p)(@x@))\n'
                'local add = curry(function(u, v) return u * 10 + v end, @a@)\nprint(add(@b@), compose(add, p)(@x@))', p=table[ops[0]], q=table[ops[1]], x=x, a=a, b=b)


# -- varargs --------------------------------------------------------------------------------------------------------------------------

def varargs_select_negative(r):
    xs = ints(r, r.randint(3, 6), 1, 50)
    return fill('local function f(...)\n  return select("#", ...), select(@i@, ...)\nend\nprint(f(@xs@))\nprint(select(@j@, @xs@))\nprint((select(@k@, @xs@)))',
                xs=", ".join(map(str, xs)), i=r.randint(1, len(xs)), j=-r.randint(1, len(xs)), k=r.randint(1, len(xs)))


def varargs_nil_holes(r):
    items = [r.choice(["nil", str(r.randint(1, 9)), "false"]) for _ in range(r.randint(3, 6))]
    items[-1] = r.choice(["nil", "7"])
    return fill('local function pack(...) return {n = select("#", ...), ...} end\nlocal t = pack(@xs@)\nprint(t.n, #t >= 0, t[1], t[t.n])\n'
                'print(select("#", unpack(t, 1, t.n)))\nprint(select("#", unpack(t)) <= t.n)', xs=", ".join(items))


def varargs_forwarding(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill('local function two() return @a@, @b@ end\nlocal function pass(...) return ... end\nlocal function count(...) return select("#", ...) end\n'
                'print(count(two(), two()))\nprint(count(two(), (two())))\nprint(count(pass(two()), 0))\nprint(count((pass())))\nprint(count(pass()))\n'
                'local t = {two(), two(), two()}\nprint(#t, t[1], t[2], t[#t])', a=a, b=b)


def varargs_recursive_sum(r):
    xs = ints(r, r.randint(3, 6), -9, 40)
    return fill('local function sum(first, ...)\n  if first == nil then return 0, 0 end\n  local rest, n = sum(...)\n  return first + rest, n + 1\nend\n'
                'print(sum(@xs@))\nprint(sum())', xs=", ".join(map(str, xs)))


# -- metatables -----------------------------------------------------------------------------------------------------------------------

def meta_index_chain(r):
    ws = r.sample(WORDS, 4)
    a, b = r.randint(1, 50), r.randint(1, 50)
    return fill('local base = {@w0@ = @a@}\nlocal mid = setmetatable({@w1@ = @b@}, {__index = base})\nlocal top = setmetatable({}, {__index = mid})\n'
                'print(top.@w0@, top.@w1@, top.@w2@, rawget(top, "@w0@"))\nmid.@w0@ = 0\nprint(top.@w0@, base.@w0@)\nbase.@w3@ = true\nprint(top.@w3@)',
                w0=ws[0], w1=ws[1], w2=ws[2], w3=ws[3], a=a, b=b)


def meta_index_function(r):
    k = r.randint(2, 6)
    return fill('local log = {}\nlocal t = setmetatable({}, {__index = function(self, key)\n  log[#log + 1] = tostring(key)\n  local v = type(key) == "number" and key * @k@ or "?"\n'
                '  rawset(self, key, v)\n  return v\nend})\nprint(t[@x@], t[@x@], t.name, t.name)\nprint(table.concat(log, ","), rawget(t, @x@))',
                k=k, x=r.randint(1, 30))


def meta_newindex_proxy(r):
    a, b = r.sample(WORDS, 2)
    v = r.randint(1, 90)
    return fill('local store, log = {}, {}\nlocal proxy = setmetatable({}, {\n  __index = store,\n  __newindex = function(_, k, v)\n    log[#log + 1] = k .. "=" .. tostring(v)\n'
                '    store[k] = v\n  end})\nproxy.@a@ = @v@\nproxy.@a@ = proxy.@a@ + 1\nproxy.@b@ = nil\nprint(table.concat(log, ";"))\nprint(rawget(proxy, "@a@"), store.@a@, proxy.@a@)',
                a=a, b=b, v=v)


def meta_call_object(r):
    a, b, c = r.randint(1, 9), r.randint(1, 9), r.randint(1, 9)
    return fill('local mt = {__call = function(self, x, y)\n  self.calls = self.calls + 1\n  return self.base + (x or 0) * @a@, y, self.calls\nend}\n'
                'local f = setmetatable({base = @b@, calls = 0}, mt)\nprint(f(@c@, "y"))\nprint(f())\nprint(pcall(f, 1))\nprint(select("#", f(1)), f.calls)',
                a=a, b=b, c=c)


def meta_comparison(r):
    xs = ints(r, 3, 1, 30)
    return fill('local mt = {}\nmt.__eq = function(p, q) return p.v % 10 == q.v % 10 end\nmt.__lt = function(p, q) return p.v < q.v end\nmt.__le = function(p, q) return p.v <= q.v end\n'
                'local function new(v) return setmetatable({v = v}, mt) end\nlocal a, b, c = new(@a@), new(@b@), new(@c@)\n'
                'print(a == b, a ~= c, a < b, a <= b, b > c, b >= c)\nprint(a == 5, rawequal(a, new(@a@)), new(@a@) == new(@a@))',
                a=xs[0], b=xs[1], c=xs[2])


def meta_concat_tostring(r):
    a, b = r.sample(WORDS, 2)
    n = r.randint(1, 99)
    return fill('local mt = {}\nmt.__tostring = function(s) return "<" .. s.name .. ">" end\nmt.__concat = function(x, y)\n  return tostring(x) .. "+" .. tostring(y)\nend\n'
                'local o = setmetatable({name = @a@}, mt)\nlocal p = setmetatable({name = @b@}, mt)\nprint(o, tostring(p))\nprint(o .. p)\nprint(o .. @n@)\nprint(@s@ .. o)\n'
                'print(@s@ .. @s@ .. o)', a=q(a), b=q(b), n=n, s=q(r.choice(WORDS)[:3]))


def meta_arithmetic_mixed(r):
    a, b, k = r.randint(1, 20), r.randint(1, 20), r.randint(2, 7)
    return fill('local V = {}\nV.__index = V\nlocal function v(x) return setmetatable({x = x}, V) end\nV.__add = function(p, q)\n  if type(p) == "number" then p = v(p) end\n'
                '  if type(q) == "number" then q = v(q) end\n  return v(p.x + q.x)\nend\nV.__unm = function(p) return v(-p.x) end\nV.__mod = function(p, q) return v(p.x % q) end\n'
                'V.__pow = function(p, q) return v(p.x ^ q) end\nV.__div = function(p, q) return v(p.x / q.x) end\n'
                'local a, b = v(@a@), v(@b@)\nprint((a + b).x, (a + @k@).x, (@k@ + a).x, (-a).x, (a % @k@).x, (b ^ 2).x, (a / b).x)', a=a, b=b, k=k)


def meta_protected(r):
    w = r.choice(WORDS)
    return fill('local t = setmetatable({}, {__metatable = "locked", __newindex = function(_, k) error("read-only " .. k, 2) end})\nprint(getmetatable(t))\n'
                'print(pcall(setmetatable, t, {}))\nlocal ok, err = pcall(function() t.@w@ = 1 end)\nprint(ok, err)\nprint(rawget(t, "@w@"))\nrawset(t, "@w@", @n@)\nprint(t.@w@)\n'
                'print(getmetatable("x").__index == string)', w=w, n=r.randint(1, 50))


def meta_default_counter(r):
    text = " ".join(r.choice(WORDS[:6]) for _ in range(r.randint(6, 10)))
    return fill('local count = setmetatable({}, {__index = function() return 0 end})\nfor w in string.gmatch(@s@, "%a+") do\n  count[w] = count[w] + 1\nend\n'
                'local keys = {}\nfor k in pairs(count) do keys[#keys + 1] = k end\ntable.sort(keys)\nfor _, k in ipairs(keys) do io.write(k, "=", count[k], " ") end\n'
                'print(count.zzz, rawget(count, "zzz"))', s=q(text))


def meta_class_super(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill('local Base = {}\nBase.__index = Base\nfunction Base.new(x) return setmetatable({x = x}, Base) end\nfunction Base:value() return self.x end\n'
                'function Base:describe() return "base:" .. self:value() end\nlocal Derived = setmetatable({}, {__index = Base})\nDerived.__index = Derived\n'
                'function Derived.new(x, y)\n  local o = Base.new(x)\n  o.y = y\n  return setmetatable(o, Derived)\nend\n'
                'function Derived:value() return Base.value(self) * @k@ + self.y end\nlocal b, d = Base.new(@a@), Derived.new(@a@, @b@)\n'
                'print(b:describe(), d:describe(), getmetatable(d) == Derived, rawget(Derived, "describe"))', a=a, b=b, k=r.randint(2, 5))


# -- coroutines -----------------------------------------------------------------------------------------------------------------------

def coroutine_generator(r):
    lo, step, n = r.randint(-3, 5), r.randint(1, 4), r.randint(3, 5)
    return fill('local gen = coroutine.create(function(a)\n  for i = 1, @n@ do a = coroutine.yield(@lo@ + i * @step@ + (a or 0)) end\n  return "done", a\nend)\n'
                'for i = 1, @m@ do print(coroutine.resume(gen, i)) end\nprint(coroutine.status(gen))', lo=lo, step=step, n=n, m=n + 2)


def coroutine_pass_values(r):
    a, b, c = r.randint(1, 20), r.randint(1, 20), r.randint(1, 20)
    return fill('local co = coroutine.create(function(x, y)\n  print("start", x, y)\n  local p, q = coroutine.yield(x + y)\n  print("got", p, q)\n  local r = coroutine.yield(p * q)\n'
                '  return r, "end"\nend)\nprint(coroutine.resume(co, @a@, @b@))\nprint(coroutine.resume(co, @c@, @a@))\nprint(coroutine.resume(co, "r"))\nprint(coroutine.resume(co))',
                a=a, b=b, c=c)


def coroutine_wrap_iterator(r):
    lo, hi, step = r.randint(-3, 3), r.randint(5, 12), r.randint(1, 3)
    mod = r.randint(2, 4)
    return fill('local function range(a, b, s)\n  return coroutine.wrap(function()\n    for i = a, b, s do\n      if i % @m@ ~= 0 then coroutine.yield(i, i * i) end\n    end\n  end)\nend\n'
                'local out = {}\nfor i, sq in range(@lo@, @hi@, @s@) do out[#out + 1] = i .. "/" .. sq end\nprint(#out, table.concat(out, " "))',
                lo=lo, hi=hi, s=step, m=mod)


def coroutine_status_lifecycle(r):
    n, tag = r.randint(1, 4), r.choice(WORDS)
    return fill('local co\nco = coroutine.create(function()\n  print("inside", coroutine.status(co))\n  local inner = coroutine.create(function() print("outer is", coroutine.status(co)) end)\n'
                '  coroutine.resume(inner)\n  for i = 1, @n@ do coroutine.yield(i * @k@, "@t@") end\nend)\nprint(coroutine.status(co))\nrepeat\n  local ok, v = coroutine.resume(co)\n  print(ok, v, coroutine.status(co))\n'
                'until coroutine.status(co) == "dead"\nprint(coroutine.resume(co))\nprint(coroutine.running() == nil)', n=n, k=r.randint(2, 30), t=tag)


def coroutine_error_inside(r):
    kind = r.choice(['error("boom")', 'error({code = 7})', 'error("lvl", 0)', 'local x = nil + 1', 'error()'])
    return fill('local co = coroutine.create(function(a)\n  coroutine.yield(a)\n  @e@\n  return "unreached"\nend)\nprint(coroutine.resume(co, @a@))\nlocal ok, e = coroutine.resume(co)\n'
                'print(ok, type(e), type(e) == "table" and e.code or e)\nprint(coroutine.status(co), coroutine.resume(co))', e=kind, a=r.randint(1, 9))


def coroutine_pipeline(r):
    n, m = r.randint(6, 12), r.randint(2, 4)
    k = r.randint(2, 5)
    return fill('local function producer(n) return coroutine.create(function() for i = 1, n do coroutine.yield(i) end end) end\n'
                'local function filter(src, m)\n  return coroutine.create(function()\n    while true do\n      local ok, v = coroutine.resume(src)\n      if not v then return end\n      if v % m ~= 0 then coroutine.yield(v) end\n    end\n  end)\nend\n'
                'local stage = filter(producer(@n@), @m@)\nlocal out = {}\nwhile true do\n  local ok, v = coroutine.resume(stage)\n  if not v then break end\n  out[#out + 1] = v * @k@\nend\nprint(table.concat(out, ","), coroutine.status(stage))',
                n=n, m=m, k=k)


# -- strings and patterns -------------------------------------------------------------------------------------------------------------

def gsub_function_nil_keeps(r):
    ws = r.sample(WORDS, 4)
    text = " ".join(ws + [ws[0]])
    banned = r.choice(ws)
    return fill('local seen = {}\nlocal s, n = string.gsub(@s@, "%a+", function(w)\n  seen[w] = (seen[w] or 0) + 1\n  if w == @b@ then return nil end\n  if seen[w] > 1 then return false end\n  return w:upper():sub(1, @k@)\nend)\nprint(s, n)',
                s=q(text), b=q(banned), k=r.randint(1, 3))


def gsub_anchor_limit(r):
    ws = r.sample(WORDS, 3)
    text = "  ".join(ws)
    return fill('local s = @s@\nprint(string.gsub(s, "^%s*", ">"))\nprint(string.gsub(s, "%s*$", "<"))\nprint(string.gsub(s, "%s+", "_", @n@))\nprint(string.gsub(s, "", "-", @m@))\nprint(string.gsub(s, "x*", "."))',
                s=q(text), n=r.randint(0, 3), m=r.randint(1, 3))


def gsub_table_missing(r):
    ws = r.sample(WORDS, 4)
    vals = [r.choice([q(str(r.randint(1, 99))), str(r.randint(1, 99)), "false"]) for _ in range(3)]
    text = "$" + "$ $".join(ws) + "$"
    return fill('local t = {@a@ = @x@, @b@ = @y@, @c@ = @z@}\nprint(string.gsub(@s@, "%$(%a+)%$", t))\nprint(string.gsub(@s@, "%$(%a+)%$", "[%1]"))',
                a=ws[0], b=ws[1], c=ws[2], x=vals[0], y=vals[1], z=vals[2], s=q(text))


def pattern_frontier(r):
    ws = r.sample(WORDS, 3)
    text = f"{ws[0]}_{ws[1]} {ws[2].upper()}{ws[0]}1 THE {ws[1]}"
    pat = r.choice(["%f[%a]%a+", "%f[%A]", "%f[%w]%w+%f[%W]", "%f[%l]%l+", "%f[%u]%u+"])
    return fill('local s = @s@\nlocal out = {}\nfor w in s:gmatch(@p@) do out[#out + 1] = "[" .. w .. "]" end\nprint(#out, table.concat(out))\nprint(s:gsub(@p@, "|"))\nprint(s:find(@p@))',
                s=q(text), p=q(pat))


def pattern_balanced(r):
    inner = [f"{r.choice(WORDS)[:3]}({r.randint(1, 9)})" for _ in range(r.randint(2, 3))]
    text = " + ".join(f"f({x})" for x in inner) + " [" + "x" * r.randint(1, 3) + "]"
    return fill('local s = @s@\nfor m in s:gmatch("%b()") do print(m, #m) end\nprint(s:match("%b[]"))\nprint(s:find("%b()", @i@))\nprint(s:gsub("%b()", "()"))\nprint(s:match("(%a)(%b())"))',
                s=q(text), i=r.randint(1, 8))


def pattern_nested_captures(r):
    a, b, n = r.sample(WORDS, 2) + [r.randint(10, 99)]
    text = f"{a}-{b}:{n}"
    pat = r.choice(["((%a+)-(%a+)):(%d+)", "(%a+)()-(%a+)():(%d+)", "(((%a)%a*)-)", "(%a+)-(%a+):(%d)(%d)"])
    return fill('local s = @s@\nprint(s:match(@p@))\nprint(string.find(s, @p@))\nprint(s:gsub(@p@, "%1"))', s=q(text), p=q(pat))


def gmatch_query_string(r):
    keys = r.sample(WORDS, r.randint(3, 5))
    parts = [f"{k}={r.randint(0, 99)}" if r.random() < 0.8 else k for k in keys]
    text = "?" + "&".join(parts)
    return fill('local q = {}\nfor k, v in (@s@):gmatch("([^&=?]+)=?([^&]*)") do q[k] = v == "" and true or tonumber(v) end\nlocal keys = {}\n'
                'for k in pairs(q) do keys[#keys + 1] = k end\ntable.sort(keys)\nfor _, k in ipairs(keys) do print(k, q[k]) end', s=q(text))


def string_escape_table(r):
    ws = r.sample(WORDS, 2)
    text = f'{ws[0]}\t"{ws[1]}"\n\\{ws[0][:2]}'
    return fill('local map = {["\\n"] = "\\\\n", ["\\t"] = "\\\\t", ["\\""] = "\\\\\\"", ["\\\\"] = "\\\\\\\\"}\nlocal s = @s@\nlocal e = s:gsub("[\\n\\t\\"\\\\]", map)\nprint(e)\nprint(#s, #e)', s=q(text))


def format_table_columns(r):
    rows = [(r.choice(WORDS), r.randint(1, 999), decimal(r, 0, 99, 3)) for _ in range(r.randint(2, 4))]
    body = ", ".join("{%s, %d, %s}" % (q(n), c, v) for n, c, v in rows)
    return fill('local rows = {@b@}\nfor _, row in ipairs(rows) do\n  print(string.format("%-@w@s|%@w2@d|%@w3@.@p@f|%s", row[1], row[2], row[3], tostring(row[3])))\nend',
                b=body, w=r.randint(5, 9), w2=r.randint(3, 6), w3=r.randint(5, 9), p=r.randint(0, 3))


def string_split_join(r):
    ws = r.sample(WORDS, r.randint(3, 5))
    sep = r.choice([",", ";;", "|", ", "])
    text = sep.join(w if r.random() < 0.8 else "" for w in ws)
    return fill('local function split(s, sep)\n  local out, pos = {}, 1\n  while true do\n    local a, b = s:find(sep, pos, true)\n    if not a then out[#out + 1] = s:sub(pos); break end\n    out[#out + 1] = s:sub(pos, a - 1)\n    pos = b + 1\n  end\n  return out\nend\n'
                'local parts = split(@s@, @sep@)\nprint(#parts, table.concat(parts, "/"))\nfor i, p in ipairs(parts) do io.write(i, ":", #p, " ") end\nprint()',
                s=q(text), sep=q(sep))


def string_caesar_bytes(r):
    word = r.choice(WORDS) + " " + r.choice(WORDS)
    return fill('local function shift(s, k)\n  return (s:gsub("%l", function(c) return string.char((c:byte() - 97 + k) % 26 + 97) end))\nend\nlocal s = @s@\nlocal e = shift(s, @k@)\nprint(e)\nprint(shift(e, -@k@) == s)\n'
                'print(e:byte(1, 3))', s=q(word), k=r.randint(1, 30))


def string_buffer_build(r):
    ws = r.sample(WORDS, r.randint(3, 5))
    return fill('local buf = {}\nfor i, w in ipairs(@w@) do\n  buf[#buf + 1] = (i % 2 == 0) and w:upper() or w:sub(1, @k@)\n  if i % 3 == 0 then buf[#buf + 1] = "\\n" end\nend\n'
                'local s = table.concat(buf, "@sep@")\nprint(s)\nprint(#s, select(2, s:gsub("\\n", "")))', w=lua_strings(ws), k=r.randint(1, 3), sep=r.choice(["", "-", ".."]))


# -- numbers and tables ---------------------------------------------------------------------------------------------------------------

def number_bases(r):
    n = r.randint(0, 5000)
    b1, b2 = r.sample([2, 3, 7, 8, 12, 16, 20, 36], 2)
    word = r.choice(["ff", "zz", "10", "7a", "Z9", "12 ", "-11", "1e1", "0x1f", "9"])
    return fill('local function digits(n, b)\n  local out = ""\n  repeat\n    local d = n % b\n    out = string.sub("0123456789abcdefghijklmnopqrstuvwxyz", d + 1, d + 1) .. out\n    n = (n - d) / b\n  until n == 0\n  return out\nend\n'
                'local s = digits(@n@, @b@)\nprint(s, tonumber(s, @b@), digits(@n@, @b2@))\nprint(tonumber(@w@, @b@), tonumber(@w@, 16), tonumber(@w@), tonumber(@w@, 36))',
                n=n, b=b1, b2=b2, w=q(word))


def sort_multikey(r):
    recs = [(r.choice(WORDS[:5]), r.randint(1, 4), r.randint(0, 3)) for _ in range(r.randint(5, 7))]
    body = ", ".join('{name = %s, rank = %d, id = %d}' % (q(n), k, i) for i, (n, k, _) in enumerate(recs))
    return fill('local t = {@b@}\ntable.sort(t, function(a, b)\n  if a.rank ~= b.rank then return a.rank @op@ b.rank end\n  if a.name ~= b.name then return a.name < b.name end\n  return a.id > b.id\nend)\n'
                'local out = {}\nfor _, e in ipairs(t) do out[#out + 1] = e.name:sub(1, 2) .. e.rank .. "#" .. e.id end\nprint(table.concat(out, " "))', b=body, op=r.choice(["<", ">"]))


def table_queue_stack_edges(r):
    xs = ints(r, r.randint(3, 5), 1, 40)
    return fill('local t = @t@\nlocal out = {}\nout[#out + 1] = tostring((table.remove(t)))\nout[#out + 1] = tostring((table.remove(t, 1)))\ntable.insert(t, #t + 1, @a@)\ntable.insert(t, 1, @b@)\n'
                'out[#out + 1] = tostring((table.remove(t, #t + 1)))\nout[#out + 1] = #t\nwhile #t > 0 do table.remove(t) end\nout[#out + 1] = tostring((table.remove(t)))\nout[#out + 1] = tostring((table.remove(t, 0)))\n'
                'print(table.concat(out, " "))\nprint(pcall(table.insert, {1, 2}, 5, 9))', t=lua_list(xs), a=r.randint(50, 60), b=r.randint(60, 70))


def concat_numbers_edges(r):
    xs = [r.choice([str(r.randint(1, 99)), decimal(r, 1, 9, 2), q(r.choice(WORDS)[:3])]) for _ in range(r.randint(3, 5))]
    return fill('local t = {@t@}\nprint(table.concat(t))\nprint(table.concat(t, "@sep@", @i@, @j@))\nprint(table.concat(t, ",", #t + 1))\nprint(table.concat({}, "x"))\n'
                'print(pcall(table.concat, {1, {}, 3}))\nprint(pcall(table.concat, t, ",", 1, #t + 1))', t=", ".join(xs), sep=r.choice(["-", ", ", ""]), i=r.randint(1, 2), j=r.randint(2, len(xs)))


def filter_in_place(r):
    xs = ints(r, r.randint(6, 9), 1, 30)
    m = r.randint(2, 4)
    return fill('local t = @t@\nlocal j = 0\nfor i = 1, #t do\n  if t[i] % @m@ ~= 0 then j = j + 1; t[j] = t[i] end\nend\nfor i = j + 1, #t do t[i] = nil end\nprint(#t, table.concat(t, " "))\n'
                'local u = @t@\nfor i = #u, 1, -1 do if u[i] % @m@ == 0 then table.remove(u, i) end end\nprint(#u, table.concat(u, " "))', t=lua_list(xs), m=m)


def iterator_stateful(r):
    n, k = r.randint(3, 7), r.randint(2, 4)
    ws = r.sample(WORDS, 3)
    return fill('local function evens(n)\n  local i = 0\n  return function() i = i + 2; if i <= n then return i, i / 2 end end\nend\nlocal function iter(t, i)\n  i = i + 1\n  if t[i] then return i, t[i]:upper() end\nend\n'
                'for a, b in evens(@n@) do io.write(a, ":", b, " ") end\nprint()\nfor i, w in iter, @t@, @k@ - 2 do io.write(i, w, " ") end\nprint()\nlocal f, s, c = ipairs({})\nprint(type(f), type(s), c)',
                n=n * 2, t=lua_strings(ws), k=r.randint(0, 2) + 2)


# -- control flow and evaluation ------------------------------------------------------------------------------------------------------

def for_float_negative_steps(r):
    a, b = r.randint(-4, 4), r.randint(5, 12)
    step = r.choice(["0.5", "0.25", "1.5", "-1", "-2", "-0.5", "3"])
    lo, hi = (a, b) if float(step) > 0 else (b, a)
    return fill('local n, last, sum = 0, nil, 0\nfor x = @lo@, @hi@, @st@ do n = n + 1; last = x; sum = sum + x end\nprint(n, last, sum)\n'
                'for x = @hi@, @lo@, @st@ do io.write(x, " ") end\nprint()\nfor x = 1, 0 do print("never") end\nprint(pcall(function() for x = 1, 10, 0 do break end return "ok" end))', lo=lo, hi=hi, st=step)


def assignment_evaluation_order(r):
    a, b, c = r.randint(1, 9), r.randint(1, 9), r.randint(1, 9)
    return fill('local i = 1\nlocal t = {10, 20, 30}\ni, t[i] = i + 1, 99\nprint(i, t[1], t[2])\nlocal a, b, c = @a@, @b@, @c@\na, b, c = c, a, b\nprint(a, b, c)\n'
                'local x, y = 1\nprint(x, y)\nlocal p, q = (function() return @a@, @b@, @c@ end)()\nprint(p, q)\nlocal u, v, w = 0, (function() return @a@, @b@ end)()\nprint(u, v, w)\n'
                't[1], t[2], t[3] = t[3], t[1]\nprint(t[1], t[2], t[3])', a=a, b=b, c=c)


def recursion_mutual(r):
    n = r.randint(0, 14)
    return fill('local isodd\nlocal function iseven(n) if n == 0 then return true end return isodd(n - 1) end\nfunction isodd(n) if n == 0 then return false end return iseven(n - 1) end\n'
                'print(iseven(@n@), isodd(@n@), iseven(@n2@))\nlocal F, M\nfunction F(n) if n == 0 then return 1 end return n - M(F(n - 1)) end\nfunction M(n) if n == 0 then return 0 end return n - F(M(n - 1)) end\n'
                'local out = {}\nfor i = 0, @n3@ do out[#out + 1] = F(i) .. M(i) end\nprint(table.concat(out, " "))',
                n=n, n2=n * r.randint(2, 4), n3=r.randint(5, 9))


def recursion_memo_calls(r):
    n = r.randint(8, 22)
    a, b = r.randint(0, 2), r.randint(1, 3)
    return fill('local calls, memo = 0, {}\nlocal function f(n)\n  calls = calls + 1\n  if n < 2 then return n * @b@ + @a@ end\n  if memo[n] then return memo[n] end\n  local v = f(n - 1) + f(n - 2)\n  memo[n] = v\n  return v\nend\n'
                'print(f(@n@), calls)\nprint(f(@n@), calls)\nprint(f(@m@), calls)', a=a, b=b, n=n, m=n - r.randint(1, 5))


def recursion_hanoi_ackermann(r):
    n = r.randint(2, 6)
    m, k = r.randint(0, 2), r.randint(0, 4)
    return fill('local moves, first = 0, {}\nlocal function hanoi(n, a, b, c)\n  if n == 0 then return end\n  hanoi(n - 1, a, c, b)\n  moves = moves + 1\n  if moves <= 3 then first[#first + 1] = a .. b end\n  hanoi(n - 1, c, b, a)\nend\n'
                'hanoi(@n@, "a", "b", "c")\nprint(moves, table.concat(first, ","))\nlocal function ack(m, n)\n  if m == 0 then return n + 1 end\n  if n == 0 then return ack(m - 1, 1) end\n  return ack(m - 1, ack(m, n - 1))\nend\n'
                'print(ack(@m@, @k@))', n=n, m=m, k=k)


def error_non_string_values(r):
    v = r.choice([str(r.randint(1, 99)), "{code = %d}" % r.randint(1, 99), "true", "nil", q(r.choice(WORDS)), decimal(r, 1, 9, 1)])
    return fill('local function try(...)\n  local r = {pcall(...)}\n  return r[1], type(r[2]), type(r[2]) == "table" and r[2].code or r[2]\nend\n'
                'print(try(error, @v@))\nprint(try(error, @v@, 0))\nprint(try(function() error(@v@, 2) end))\nprint(try(function() return 1 end))\nprint(select("#", pcall(error)))',
                v=v)


def error_levels_and_position(r):
    msg = r.choice(WORDS)
    return fill('local function check(x)\n  if type(x) ~= "number" then error("@m@: expected number", @l@) end\n  return x\nend\nlocal function user() check("s") end\n'
                'print(pcall(check, "s"))\nprint(pcall(user))\nprint(pcall(error, "@m@", 0))\nprint(pcall(function() local t = nil; return t.x end))\nprint(pcall(function() return #5 end))\n'
                'print(pcall(function() return {} < {} end))', m=msg, l=r.choice([0, 1, 2]))


def error_xpcall_handler(r):
    code, word = r.randint(1, 99), r.choice(WORDS)
    return fill('local function handler(e) return "H(" .. tostring(type(e) == "table" and e.code or e) .. ")" end\nprint(xpcall(function() error({code = @c@}) end, handler))\n'
                'print(xpcall(function() error("@w@", 0) end, handler))\nprint(xpcall(function(a, b) return a + b, a * b end, handler, @c@, @m@))\n'
                'print(xpcall(function() error("@w@2", 0) end, function(e) error("again", 0) end))\nlocal ok, e = pcall(function()\n  local ok, e = pcall(error, "deep", 0)\n  error(e .. "!", 0)\nend)\nprint(ok, e)',
                c=code, w=word, m=r.randint(2, 9))


def env_setfenv_sandbox(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    w = r.choice(WORDS)
    return fill('local chunk = loadstring("@w@ = (@w@ or 0) + @a@; return @w@ * y")\nlocal env = {y = @b@}\nsetfenv(chunk, env)\nprint(chunk(), chunk())\nprint(env.@w@, rawget(_G, "@w@"))\n'
                'print(getfenv(chunk) == env, getfenv(1) == _G)\nprint(loadstring("return +"))\nprint(setfenv(loadstring("return print"), {})())', w=w, a=a, b=b)


# -- interpreters and state machines --------------------------------------------------------------------------------------------------

def interpreter_stack_vm(r):
    pushes = ints(r, 3, 1, 12)
    ops = r.sample(["add", "mul", "sub", "dup", "swap"], 3)
    prog = [f'{{"push", {pushes[0]}}}', f'{{"push", {pushes[1]}}}'] + [f'{{"{o}"}}' for o in ops] + [f'{{"push", {pushes[2]}}}', '{"add"}', '{"print"}', '{"halt"}']
    return fill('local code = {@c@}\nlocal stack, pc = {}, 1\nlocal function pop() return table.remove(stack) end\nlocal ops = {\n  push = function(a) stack[#stack + 1] = a end,\n'
                '  add = function() local b, a = pop(), pop(); stack[#stack + 1] = (a or 0) + (b or 0) end,\n  sub = function() local b, a = pop(), pop(); stack[#stack + 1] = (a or 0) - (b or 0) end,\n'
                '  mul = function() local b, a = pop(), pop(); stack[#stack + 1] = (a or 1) * (b or 1) end,\n  dup = function() stack[#stack + 1] = stack[#stack] end,\n'
                '  swap = function() local b, a = pop(), pop(); stack[#stack + 1] = b; stack[#stack + 1] = a end,\n  print = function() print(#stack, stack[#stack]) end,\n}\n'
                'while code[pc] and code[pc][1] ~= "halt" do\n  ops[code[pc][1]](code[pc][2])\n  pc = pc + 1\nend\nprint(pc, #stack)', c=", ".join(prog))


def interpreter_rpn(r):
    a, b, c, d = ints(r, 4, 1, 15)
    form = r.choice([f"{a} {b} + {c} *", f"{a} {b} {c} * +", f"{a} {b} - {c} {d} * /", f"{a} {b} {c} {d} + - *", f"{a} dup * {b} -"])
    return fill('local function rpn(s)\n  local st = {}\n  for tok in s:gmatch("%S+") do\n    local n = tonumber(tok)\n    if n then st[#st + 1] = n\n    elseif tok == "dup" then st[#st + 1] = st[#st]\n    else\n'
                '      local y, x = table.remove(st), table.remove(st)\n      if tok == "+" then st[#st + 1] = x + y\n      elseif tok == "-" then st[#st + 1] = x - y\n      elseif tok == "*" then st[#st + 1] = x * y\n      else st[#st + 1] = x / y end\n    end\n  end\n'
                '  return st[1], #st\nend\nprint(rpn(@s@))\nprint(rpn(@t@))', s=q(form), t=q(f"{b} {c} - {d}"))


def interpreter_expression(r):
    a, b, c, d = ints(r, 4, 1, 9)
    expr = r.choice([f"{a}+{b}*{c}", f"({a}+{b})*{c}-{d}", f"{a}*{b}+{c}*{d}", f"{a}-{b}-{c}", f"{a}*({b}+{c}*({d}-{a}))", f"{a}+{b}*{c}-{d}*{a}"])
    return fill('local s, pos = @s@, 1\nlocal expr\nlocal function peek() return s:sub(pos, pos) end\nlocal function atom()\n  local c = peek()\n  if c == "(" then pos = pos + 1; local v = expr(); pos = pos + 1; return v end\n'
                '  local num = s:match("^%d+", pos)\n  pos = pos + #num\n  return tonumber(num)\nend\nlocal function term()\n  local v = atom()\n  while peek() == "*" do pos = pos + 1; v = v * atom() end\n  return v\nend\n'
                'function expr()\n  local v = term()\n  while peek() == "+" or peek() == "-" do\n    local op = peek(); pos = pos + 1\n    local rhs = term()\n    if op == "+" then v = v + rhs else v = v - rhs end\n  end\n  return v\nend\nprint(expr(), pos)',
                s=q(expr))


def state_machine_table(r):
    text = "".join(r.choice("abc") for _ in range(r.randint(6, 12)))
    return fill('local trans = {\n  idle = {a = "run", b = "idle", c = "idle"},\n  run = {a = "run", b = "stop", c = "idle"},\n  stop = {a = "idle", b = "stop", c = "run"},\n}\n'
                'local state, visits, path = "idle", {}, {}\nfor ch in (@s@):gmatch(".") do\n  state = trans[state][ch]\n  visits[state] = (visits[state] or 0) + 1\n  path[#path + 1] = state:sub(1, 1)\nend\n'
                'print(state, table.concat(path))\nprint(visits.idle or 0, visits.run or 0, visits.stop or 0)', s=q(text))


def lexer_tokens(r):
    toks = [r.choice([str(r.randint(0, 99)), r.choice(WORDS)[:4], "+", "==", "<=", '"' + r.choice(WORDS)[:3] + '"']) for _ in range(r.randint(4, 6))]
    text = " ".join(toks)
    return fill('local s = @s@\nlocal pos, out = 1, {}\nwhile pos <= #s do\n  local a, b = s:find("^%s+", pos)\n  if a then pos = b + 1 else\n    local kind, tok\n    tok = s:match("^%d+", pos); kind = "num"\n'
                '    if not tok then tok = s:match("^%a+", pos); kind = "id" end\n    if not tok then tok = s:match("^\\"[^\\"]*\\"", pos); kind = "str" end\n    if not tok then tok = s:match("^[<>=]=", pos); kind = "op2" end\n'
                '    if not tok then tok = s:sub(pos, pos); kind = "op" end\n    out[#out + 1] = kind .. ":" .. tok\n    pos = pos + #tok\n  end\nend\nprint(#out)\nprint(table.concat(out, " "))', s=q(text))


TEMPLATES: dict[str, Callable[[random.Random], str]] = {
    "closure.accumulator": closure_accumulator,
    "closure.get-set-pair": closure_get_set_pair,
    "closure.while-capture": closure_while_capture,
    "closure.nested-levels": closure_nested_levels,
    "closure.memoize": closure_memoize,
    "closure.compose-curry": closure_compose_curry,
    "varargs.select-negative": varargs_select_negative,
    "varargs.nil-holes": varargs_nil_holes,
    "varargs.forwarding": varargs_forwarding,
    "varargs.recursive-sum": varargs_recursive_sum,
    "meta.index-chain": meta_index_chain,
    "meta.index-function": meta_index_function,
    "meta.newindex-proxy": meta_newindex_proxy,
    "meta.call-object": meta_call_object,
    "meta.comparison": meta_comparison,
    "meta.concat-tostring": meta_concat_tostring,
    "meta.arithmetic-mixed": meta_arithmetic_mixed,
    "meta.protected": meta_protected,
    "meta.default-counter": meta_default_counter,
    "meta.class-super": meta_class_super,
    "coroutine.generator": coroutine_generator,
    "coroutine.pass-values": coroutine_pass_values,
    "coroutine.wrap-iterator": coroutine_wrap_iterator,
    "coroutine.status-lifecycle": coroutine_status_lifecycle,
    "coroutine.error-inside": coroutine_error_inside,
    "coroutine.pipeline": coroutine_pipeline,
    "gsub.function-nil-keeps": gsub_function_nil_keeps,
    "gsub.anchor-limit": gsub_anchor_limit,
    "gsub.table-missing": gsub_table_missing,
    "pattern.frontier": pattern_frontier,
    "pattern.balanced-extract": pattern_balanced,
    "pattern.nested-captures": pattern_nested_captures,
    "gmatch.query-string": gmatch_query_string,
    "string.escape-table": string_escape_table,
    "format.table-columns": format_table_columns,
    "string.split-join": string_split_join,
    "string.caesar-bytes": string_caesar_bytes,
    "string.buffer-build": string_buffer_build,
    "number.bases": number_bases,
    "sort.multikey": sort_multikey,
    "table.queue-stack-edges": table_queue_stack_edges,
    "concat.numbers-edges": concat_numbers_edges,
    "filter.in-place": filter_in_place,
    "iterator.stateful": iterator_stateful,
    "for.float-negative-steps": for_float_negative_steps,
    "assignment.evaluation-order": assignment_evaluation_order,
    "recursion.mutual": recursion_mutual,
    "recursion.memo-calls": recursion_memo_calls,
    "recursion.hanoi-ackermann": recursion_hanoi_ackermann,
    "error.non-string-values": error_non_string_values,
    "error.levels-and-position": error_levels_and_position,
    "error.xpcall-handler": error_xpcall_handler,
    "env.setfenv-sandbox": env_setfenv_sandbox,
    "interpreter.stack-vm": interpreter_stack_vm,
    "interpreter.rpn": interpreter_rpn,
    "interpreter.expression": interpreter_expression,
    "state.machine-table": state_machine_table,
    "lexer.tokens": lexer_tokens,
}
