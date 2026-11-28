# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams that no learner has seen for its clients.
# If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by sending an
# email to info@swedishembedded.com.
"""The program templates of the environment's own Python 3 exam family (``python -m predict generate-exam --language python3``).

A template is a family: a function of a seeded ``random.Random`` that returns a short Python 3 program exercising one behaviour of the
language reference (arithmetic, strings, containers, scoping, exceptions, generators, classes and protocols) or of a standard-library
module whose behaviour is fixed by its documentation (``itertools``, ``collections``, ``functools``, ``heapq``, ``bisect``, ``re``,
``json``, ``fractions``, ``decimal``, ``datetime``). Literals are drawn per item; the output is never written here: the pinned interpreter
derives it (``multi.py``).

Every program is deterministic by construction and independent of the interpreter's minor version where the documentation allows it:
no clock, no random numbers, no object address (no ``repr`` of a plain object, function or generator), no iteration order of a set of
strings (``hash`` randomisation: sets only hold small integers and are printed through ``sorted``), no exception message text (only the
exception class name, whose text changed between versions), no input, no file or network access. ``multi.py`` checks it anyway by running
each program twice."""

from __future__ import annotations

import random
import re
from collections.abc import Callable

from .programs import WORDS, ints


def fill(template: str, **values) -> str:
    """``template`` with each ``$name$`` replaced by ``str(values[name])`` (``$`` never occurs in the Python these templates write)."""
    return re.sub(r"\$(\w+)\$", lambda m: str(values[m.group(1)]), template).strip("\n")


def lit(text: str) -> str:
    """A Python string literal of ``text``."""
    return repr(text)


def _word(r: random.Random) -> str:
    return r.choice(WORDS)


# -- numbers --------------------------------------------------------------------------------------------------------------------------

def num_floor_div_mod(r):
    a, b = r.randint(-90, 90), r.choice([-7, -5, -3, -2, 2, 3, 4, 7, 9])
    return fill("a, b = $a$, $b$\nprint(a // b, a % b, divmod(a, b))\nprint(-a // b, a % -b, int(a / b))\nprint(a == (a // b) * b + a % b)", a=a, b=b)


def num_pow_mod(r):
    b, e, m = r.randint(2, 12), r.randint(5, 40), r.randint(7, 97)
    return fill("print(pow($b$, $e$, $m$), $b$ ** $e$ % $m$, pow($b$, -1, $m2$) if $m2$ % $b$ else 0)\nprint(2 ** -$k$, (-$b$) ** 3, $b$ ** 0)",
                b=b, e=e, m=m, m2=r.choice([11, 13, 17, 19, 23, 29, 31]), k=r.randint(1, 5))


def num_int_conversions(r):
    s, base = r.choice([("ff", 16), ("7f", 16), ("10", 8), ("zz", 36), ("1010", 2), ("z", 36), ("2a", 16), ("77", 8), ("10", 10)])
    n = r.randint(0, 5000)
    return fill("print(int('$s$', $b$))\nprint(bin($n$), oct($n$), hex($n$))\nprint(int(-$x$.9), int($x$.5), round($x$.5), round($y$.5), round(-$y$.5))",
                s=s, b=base, n=n, x=r.randint(1, 9), y=r.randint(10, 19) * 2)


def num_bitwise(r):
    a, b, s = r.randint(0, 255), r.randint(0, 255), r.randint(1, 6)
    return fill("a, b = $a$, $b$\nprint(a & b, a | b, a ^ b, ~a)\nprint(a << $s$, b >> $s$, (a << $s$) >> $s$ == a)\nprint(bin(a & b).count('1'), a.bit_length(), (-a).bit_length())",
                a=a, b=b, s=s)


def num_float_repr(r):
    a, b, c = r.randint(1, 9), r.randint(1, 9), r.randint(1, 9)
    return fill("x = $a$ / 10 + $b$ / 10\nprint(x, x == $s$ / 10, round(x, 1) == $s$ / 10)\nprint($a$ / $c$, $b$ // $c$, $b$ / $c$ * $c$ == $b$)\nprint(0.1 * 3, 1e16 + 1, 2.5e-5, 1e22)",
                a=a, b=b, c=c, s=a + b)


def num_round_half_even(r):
    xs = [r.randint(0, 30) + 0.5 for _ in range(5)]
    return fill("xs = $xs$\nprint([round(x) for x in xs])\nprint([round(x, 0) for x in xs[:2]], round($n$, -1), round($n$ + 5, -1))",
                xs=xs, n=r.randint(100, 999))


def num_bool_arithmetic(r):
    a, b = r.randint(0, 5), r.randint(0, 5)
    return fill("a, b = $a$, $b$\nprint(True + True, a == b, (a > b) + (a < b), True * $k$, sum([a > 1, b > 1, a == b]))\nprint(isinstance(True, int), 1 == True, 2 == True, bool([]), bool([0]), bool(''), bool(' '))",
                a=a, b=b, k=r.randint(2, 9))


def num_big_ints(r):
    n = r.randint(20, 60)
    return fill("f = 1\nfor i in range(2, $n$):\n    f *= i\nprint(f, len(str(f)), f % $m$, f.bit_length())\nprint(2 ** 64 - 1, -(2 ** 63) // 3, (2 ** 70) % 1000)",
                n=n, m=r.randint(1000, 99999))


def num_fractions_decimal(r):
    a, b, c, d = r.randint(1, 9), r.randint(2, 12), r.randint(1, 9), r.randint(2, 12)
    return fill("from fractions import Fraction\nfrom decimal import Decimal\nx = Fraction($a$, $b$) + Fraction($c$, $d$)\nprint(x, x.numerator, x.denominator, float(x) == $a$ / $b$ + $c$ / $d$)\n"
                "print(Decimal('0.$a$') + Decimal('0.$c$$a$'), Decimal('1.10') + Decimal('2.205'), Decimal('10') / Decimal('4'))\nprint(Fraction('3/$b$') * $d$)",
                a=a, b=b, c=c, d=d)


# -- strings --------------------------------------------------------------------------------------------------------------------------

def str_slicing(r):
    w = _word(r) + _word(r)
    a, b, c = r.randint(0, 5), r.randint(3, 9), r.randint(2, 3)
    return fill("s = $w$\nprint(s[$a$:$b$], s[::$c$], s[::-1], s[-$c$:], s[:-$c$], s[$b$:$a$], s[$a$:$b$:-1])\nprint(len(s), s[len(s) - 1], s[100:], s[-100:2])", w=lit(w), a=a, b=b, c=c)


def str_split_join(r):
    ws = r.sample(WORDS, 4)
    sep = r.choice([",", ";", "--", " "])
    return fill("s = $sep$.join($ws$)\nprint(s)\nprint(s.split($sep$), s.split($sep$, 1), s.rsplit($sep$, 2))\nprint('  a b   c '.split(), 'a,,b'.split(','), ''.split(','), ''.split())\nprint('|'.join(map(str, range($n$))), 'x'.join(''))",
                sep=lit(sep), ws=ws, n=r.randint(2, 6))


def str_strip_find(r):
    w = _word(r)
    pad = r.choice(["xx", "..", "  ", "\\t"])
    return fill("s = '$pad$' + $w$ + '$pad$'\nprint(repr(s.strip()), repr(s.lstrip('$p0$')), repr(s.rstrip('$p1$')))\nprint($w$.find('$c$'), $w$.rfind('$c$'), $w$.find('zz'), $w$.index('$c$'), $w$.count('$c$'))\nprint($w$.startswith(('a', '$c$')), $w$.endswith('$e$'), $w$.partition('$c$'), $w$.rpartition('$c$'))",
                pad=pad, w=lit(w), p0=pad[0] if pad[0] != "\\" else "t", p1=pad[-1] if pad[-1] != "t" else "x", c=r.choice(w), e=w[-1])


def str_replace_translate(r):
    w = _word(r) * 2
    a, b = r.sample("abcdefghijklmnop", 2)
    return fill("s = $w$\nprint(s.replace('$a$', '$b$'), s.replace('$a$', '$b$', 1), s.replace('', '-'))\nprint(s.translate(str.maketrans('$a$$b$', '$b$$a$')), s.translate({ord('$a$'): None}))\nprint(s.title(), s.upper().swapcase(), s.capitalize(), s.center($n$, '*'), s.zfill($n$ + 4), s.ljust($n$, '.') + '|')",
                w=lit(w), a=a, b=b, n=len(w) + r.randint(2, 7))


def str_format_spec(r):
    x, n = r.randint(1, 99999) / 100, r.randint(0, 99999)
    w, p = r.randint(6, 12), r.randint(0, 3)
    return fill("x, n = $x$, $n$\nprint(f'[{x:$w$.$p$f}] [{n:>$w$}] [{n:<$w$}] [{n:^$w$}] [{n:0$w$}]')\nprint(f'{n:,} {n:_x} {n:#o} {x:e} {x:.1%} {n:+d}')\nprint('{0}-{1}-{0}'.format('ab', n), '{:>{w}}'.format('z', w=$p$ + 3), f'{x!r:>10}|{n=}')",
                x=x, n=n, w=w, p=p)


def str_percent_format(r):
    a, b, c = r.randint(1, 999), r.randint(1, 99) / 7, _word(r)
    return fill("print('%d|%5d|%-5d|%05d' % ($a$, $a$, $a$, $a$))\nprint('%.3f %8.2f %e' % ($b$, $b$, $b$))\nprint('%s %r %s' % ($c$, $c$, [1, 'a']), '%(k)s=%(v)d' % {'k': $c$, 'v': $a$}, '%%')",
                a=a, b=b, c=lit(c))


def str_chars_codes(r):
    w = _word(r)
    return fill("s = $w$\nprint([ord(c) for c in s], chr(ord(s[0]) + $k$), sorted(s), ''.join(sorted(set(s))))\nprint(s.encode(), s.encode('utf-16-le')[:4], bytes([$a$, $b$, $c$]), bytearray(s[:3], 'ascii'))\nprint(s.isalpha(), s.isdigit(), '$a$'.isdigit(), s.islower(), s.istitle(), 'é'.encode('utf-8'), len('é'.encode()))",
                w=lit(w), k=r.randint(1, 5), a=r.randint(65, 90), b=r.randint(97, 122), c=r.randint(48, 57))


def str_comparison_sort(r):
    ws = r.sample(WORDS, 5)
    ws = [w if r.random() < 0.5 else w.upper() for w in ws]
    return fill("ws = $ws$\nprint(sorted(ws), sorted(ws, key=str.lower), sorted(ws, key=len, reverse=True))\nprint('a' < 'B', 'a' < 'b', 'abc' < 'abd', 'ab' < 'abc', '10' < '9', 10 < 9, (1, 'b') < (1, 'c'))\nprint(max(ws), min(ws, key=len), ws.index($w$))",
                ws=ws, w=lit(ws[2]))


# -- lists, tuples, dicts, sets -------------------------------------------------------------------------------------------------------

def list_mutation_methods(r):
    xs = ints(r, 5, 0, 30)
    return fill("xs = $xs$\nxs.append($a$)\nxs.extend([$b$, $c$])\nxs.insert(1, $d$)\nprint(xs, xs.pop(), xs.pop(0), xs)\nxs.remove($e$) if $e$ in xs else None\nxs.reverse()\nprint(xs, xs.index(xs[-1]), xs.count($e$), len(xs))\ndel xs[::2]\nprint(xs)",
                xs=xs, a=r.randint(31, 60), b=r.randint(0, 9), c=r.randint(0, 9), d=r.randint(61, 90), e=xs[r.randint(0, 4)])


def list_slice_assignment(r):
    xs = ints(r, 7, 0, 20)
    a, b = r.randint(0, 2), r.randint(3, 6)
    return fill("xs = $xs$\nxs[$a$:$b$] = [$p$, $q$]\nprint(xs)\nxs[1:1] = ['a', 'b', 'c']\nprint(xs)\nxs[::2] = [0] * len(xs[::2])\nprint(xs)\nxs[-2:] = []\nprint(xs, xs[::-1][:3])",
                xs=xs, a=a, b=b, p=r.randint(50, 60), q=r.randint(70, 80))


def list_aliasing_copy(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill("import copy\nrow = [$a$, $b$]\ngrid = [row] * 3\ngrid[0][0] = 0\nprint(grid)\ngrid2 = [row[:] for _ in range(2)]\ngrid2[0][1] = 7\nprint(grid2, row)\nnested = [[1], [2]]\nshallow, deep = nested.copy(), copy.deepcopy(nested)\nnested[0].append($a$)\nprint(shallow, deep, shallow[0] is nested[0], shallow is nested)",
                a=a, b=b)


def list_sort_stability(r):
    pairs = [(r.randint(1, 3), _word(r)[:4]) for _ in range(6)]
    return fill("data = $pairs$\nprint(sorted(data, key=lambda p: p[0]))\nprint(sorted(data, key=lambda p: -p[0]))\nprint(sorted(data, key=lambda p: (p[0], p[1]), reverse=True))\ndata.sort(key=lambda p: p[1][0])\nprint(data, [p[0] for p in data])",
                pairs=pairs)


def list_comprehension_scope(r):
    n = r.randint(3, 6)
    k = r.randint(2, 9)
    return fill("x = $k$\nsq = [x * x for x in range($n$)]\nprint(sq, x)\nevens = [i for i in range(20) if i % $m$ == 0 if i > 3]\nprint(evens)\npairs = [(i, j) for i in range(3) for j in range(i, 3)]\nprint(pairs, {i: i * i for i in range($n$) if i % 2}, {c for c in 'aabbc'} == {'a', 'b', 'c'})\nprint(sum(i for i in range($n$)), [[j for j in range(i)] for i in range($n$)])",
                k=k, n=n, m=r.randint(2, 4))


def tuple_unpacking(r):
    xs = ints(r, r.randint(4, 6), 0, 20)
    return fill("xs = $xs$\nfirst, *mid, last = xs\nprint(first, mid, last)\n(a, b), c = xs[:2], xs[2]\nprint(a, b, c)\n*init, tail = xs[:3]\nprint(init, tail)\na, b = b, a\nprint(a, b)\nx = y = []\nx.append($k$)\nprint(y, (1,), (1), (), tuple('ab'), (1, 2) + (3,) * 2)",
                xs=xs, k=r.randint(1, 9))


def dict_order_methods(r):
    ks = r.sample(WORDS, 4)
    return fill("d = {}\nfor i, k in enumerate($ks$):\n    d[k] = i * $m$\nprint(d)\nd.pop($k1$)\nd[$k1$] = $v$\nprint(list(d), list(d.values()), d.get('nope'), d.get('nope', -1), d.setdefault($k2$, 100), d.setdefault('new', 5))\nprint(d, len(d), $k0$ in d, sorted(d.items())[:2])\nd.update({$k0$: 1}, extra=2)\nprint(d, d.popitem(), list(reversed(d))[:2])",
                ks=ks, m=r.randint(2, 9), k0=lit(ks[0]), k1=lit(ks[1]), k2=lit(ks[2]), v=r.randint(50, 90))


def dict_defaultdict_counter(r):
    text = "".join(r.choice("abcab") for _ in range(r.randint(8, 14)))
    return fill("from collections import Counter, defaultdict\ntext = $t$\nc = Counter(text)\nprint(sorted(c.items()), c.most_common(2), c['z'], sum(c.values()))\nd = defaultdict(list)\nfor i, ch in enumerate(text):\n    d[ch].append(i)\nprint(dict(d), len(d), d['q'], len(d))\nprint(Counter(a=3, b=1) - Counter(a=1, b=2), Counter(a=2) + Counter(a=1, c=1))",
                t=lit(text))


def dict_comprehension_merge(r):
    a = {w: i for i, w in enumerate(r.sample(WORDS, 3))}
    b = {w: i * 10 for i, w in enumerate(r.sample(WORDS, 3))}
    return fill("a, b = $a$, $b$\nm = {**a, **b}\nprint(m == {**b, **a}, len(m) <= len(a) + len(b), sorted(m))\nprint(sorted((a | b).items()) == sorted(m.items()), {k: v for k, v in sorted(m.items(), key=lambda kv: -kv[1])})\ninv = {v: k for k, v in a.items()}\nprint(inv, dict(zip('abc', range($n$))), dict.fromkeys('xy', $n$))",
                a=a, b=b, n=r.randint(1, 5))


def set_operations(r):
    a, b = sorted(set(ints(r, 6, 0, 12))), sorted(set(ints(r, 6, 0, 12)))
    return fill("a, b = set($a$), set($b$)\nprint(sorted(a | b), sorted(a & b), sorted(a - b), sorted(a ^ b))\nprint(a <= (a | b), (a & b) <= b, a.isdisjoint(b), len(a | b) == len(a) + len(b) - len(a & b))\ns = set()\nprint(s.add($k$), sorted(s), sorted(s | {$k$ + 1}), $k$ in s, sorted(set(range($k$)) & a), frozenset([1, 2]) == frozenset([2, 1]))",
                a=a, b=b, k=r.randint(1, 8))


def mutable_default_argument(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill("def add(x, acc=[]):\n    acc.append(x)\n    return acc\n\ndef safe(x, acc=None):\n    acc = [] if acc is None else acc\n    acc.append(x)\n    return acc\n\nprint(add($a$), add($b$), add($a$, []), add($b$))\nprint(safe($a$), safe($b$), add.__defaults__)",
                a=a, b=b)


# -- control flow and exceptions ------------------------------------------------------------------------------------------------------

def flow_for_else(r):
    n, k = r.randint(8, 30), r.randint(2, 6)
    return fill("def first_multiple(limit, k):\n    for i in range(1, limit):\n        if i % k == 0 and i > $t$:\n            break\n    else:\n        return 'none'\n    return i\n\nprint(first_multiple($n$, $k$), first_multiple($t$, $k$))\ni = 0\nwhile i < $k$:\n    i += 1\n    if i == $j$:\n        continue\nelse:\n    print('done', i)\nfor x in []:\n    pass\nprint(x if 'x' in dir() else 'unbound')",
                n=n, k=k, t=r.randint(3, 8), j=r.randint(1, 3))


def flow_try_finally_order(r):
    a, b = r.randint(0, 3), r.randint(1, 9)
    return fill("def f(n):\n    out = []\n    try:\n        out.append('try')\n        if n == 1:\n            raise ValueError\n        if n == 2:\n            return out\n        out.append('after')\n    except ValueError:\n        out.append('except')\n    else:\n        out.append('else')\n    finally:\n        out.append('finally')\n    return out\n\nfor n in ($a$, 1, 2, $c$):\n    print(n, f(n))\ndef g():\n    try:\n        return 'try'\n    finally:\n        print('cleanup', $b$)\nprint(g())",
                a=a, b=b, c=r.randint(1, 4))


def flow_finally_with_loops(r):
    a = r.randint(1, 9)
    return fill("def f():\n    box = ['try', $b$]\n    try:\n        return box\n    finally:\n        box.append('finally')\n        box = ['rebound']\n\ndef g():\n    for i in range($a$ + 2):\n        try:\n            if i % 2:\n                continue\n            if i > 3:\n                break\n        finally:\n            print('f', i)\n    return i\n\nprint(f(), g())",
                a=a, b=r.randint(1, 99))


def exc_hierarchy_names(r):
    kinds = r.sample(["KeyError", "IndexError", "ZeroDivisionError", "TypeError", "ValueError", "AttributeError", "StopIteration", "OverflowError"], 4)
    raisers = {
        "KeyError": "{}['k']", "IndexError": "[][3]", "ZeroDivisionError": "1 // 0", "TypeError": "1 + 'a'", "ValueError": "int('x')",
        "AttributeError": "(1).nope", "StopIteration": "next(iter([]))", "OverflowError": "2.0 ** 10000",
    }
    body = "".join(f"    ({k!r}, lambda: {raisers[k]}),\n" for k in kinds)
    return fill("cases = [\n$body$]\nfor name, fn in cases:\n    try:\n        fn()\n    except (LookupError, ArithmeticError) as e:\n        print(name, 'lookup-or-arith', type(e).__name__, isinstance(e, Exception))\n    except Exception as e:\n        print(name, 'other', type(e).__name__, type(e).__mro__[1].__name__)\nprint(issubclass(KeyError, LookupError), issubclass(ZeroDivisionError, ArithmeticError), issubclass(KeyboardInterrupt, Exception))",
                body=body.rstrip("\n"))


def exc_chaining_custom(r):
    a, b, c = r.randint(1, 9), r.randint(1, 5), r.randint(10, 99)
    return fill("class AppError(Exception):\n    def __init__(self, code):\n        super().__init__(f'code {code}')\n        self.code = code\n\ndef risky(n):\n    try:\n        return 10 // n\n    except ZeroDivisionError as e:\n        raise AppError($a$) from e\n\ntry:\n    risky(0)\nexcept AppError as e:\n    print(e, e.code, type(e.__cause__).__name__, e.__suppress_context__, e.args)\nprint(risky($b$), str(AppError($c$)), repr(AppError($c$)))\ntry:\n    try:\n        raise KeyError('a')\n    except KeyError:\n        raise RuntimeError('b')\nexcept RuntimeError as e:\n    print(type(e.__context__).__name__, e.__cause__)",
                a=a, b=b, c=c)


def exc_group_loop_continue(r):
    n = r.randint(5, 9)
    return fill("results = []\nfor v in $vs$:\n    try:\n        results.append(100 // v)\n    except ZeroDivisionError:\n        results.append('inf')\n        continue\n    finally:\n        results.append('.')\nprint(results)\nprint(sum(1 for r in results if r == '.'), len(results), $n$ % 3)",
                vs=ints(r, 5, 0, 5), n=n)


def with_context_order(r):
    a, b = r.sample("ABCDEFGH", 2)
    return fill("class Res:\n    def __init__(self, name):\n        self.name = name\n    def __enter__(self):\n        print('enter', self.name)\n        return self.name.lower()\n    def __exit__(self, kind, value, tb):\n        print('exit', self.name, kind.__name__ if kind else None)\n        return kind is KeyError\n\nwith Res('$a$') as x, Res('$b$') as y:\n    print(x, y)\nwith Res('$a$'):\n    {}['k']\n    print('not reached')\nprint('after', $n$)\ntry:\n    with Res('$b$'):\n        raise ValueError\nexcept ValueError:\n    print('propagated')",
                a=a, b=b, n=r.randint(1, 99))


# -- functions and scope --------------------------------------------------------------------------------------------------------------

def func_args_kwargs(r):
    a, b, c = ints(r, 3, 1, 9)
    return fill("def f(a, b=$b$, *args, key=None, **kw):\n    return a, b, args, key, sorted(kw.items())\n\nprint(f($a$))\nprint(f($a$, $c$, 7, 8, key='k', z=1, y=2))\nprint(f(*[$a$, $c$], **{'key': 1, 'q': 2}))\ndef g(x, /, y, *, z):\n    return x, y, z\nprint(g(1, 2, z=3), g(1, y=2, z=$c$))\nprint(*range(3), sep='-')",
                a=a, b=b, c=c)


def func_late_binding(r):
    n = r.randint(3, 5)
    k = r.randint(2, 9)
    return fill("fs = [lambda: i * $k$ for i in range($n$)]\nprint([f() for f in fs])\ngs = [lambda i=i: i * $k$ for i in range($n$)]\nprint([g() for g in gs])\nhs = []\nfor j in range($n$):\n    hs.append(lambda: j)\nj = 100\nprint([h() for h in hs])\nprint([(lambda x: x + $k$)(i) for i in range($m$)], $j$)",
                n=n, k=k, m=r.randint(2, 5), j=r.randint(0, 99))


def func_nonlocal_global(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill("count = $a$\ndef bump():\n    global count\n    count += $b$\n    return count\n\ndef outer():\n    count = 0\n    def inner():\n        nonlocal count\n        count += 1\n        return count\n    inner(); inner()\n    return count, inner()\n\nprint(bump(), bump(), count, outer(), count)\ndef shadow():\n    print('local', 'x' in locals())\n    x = 1\n    return x\nprint(shadow())\ntry:\n    def broken():\n        y += 1\n    broken()\nexcept UnboundLocalError as e:\n    print(type(e).__name__)",
                a=a, b=b)


def func_closure_counter(r):
    a, b, c = r.randint(0, 9), r.randint(1, 5), r.randint(0, 20)
    return fill("def make(start, step):\n    n = start\n    def tick():\n        nonlocal n\n        n += step\n        return n\n    return tick\n\nc1, c2 = make($a$, $b$), make($c$, 1)\nprint(c1(), c1(), c2(), c1(), c2())\nprint(make.__code__.co_freevars, c1.__code__.co_freevars, [c.cell_contents for c in c1.__closure__])",
                a=a, b=b, c=c)


def func_recursion(r):
    n, m = r.randint(5, 12), r.randint(3, 6)
    return fill("def fib(n, memo={}):\n    if n < 2:\n        return n\n    if n not in memo:\n        memo[n] = fib(n - 1) + fib(n - 2)\n    return memo[n]\n\ndef hanoi(n, a='A', b='B', c='C'):\n    return 0 if n == 0 else hanoi(n - 1, a, c, b) + 1 + hanoi(n - 1, c, b, a)\n\ndef gcd(a, b):\n    return a if b == 0 else gcd(b, a % b)\n\nprint(fib($n$), hanoi($m$), gcd($a$, $b$), len(fib.__defaults__[0]))\nimport sys\nprint(sys.getrecursionlimit() > 100)",
                n=n, m=m, a=r.randint(20, 400), b=r.randint(20, 400))


def func_decorators(r):
    a, b, c = r.randint(1, 5), r.randint(2, 9), r.randint(1, 30)
    return fill("import functools\ndef times(n):\n    def deco(f):\n        @functools.wraps(f)\n        def wrapper(*args):\n            return [f(*args) for _ in range(n)]\n        return wrapper\n    return deco\n\ndef logged(f):\n    def wrapper(*args):\n        print('call', f.__name__, args)\n        return f(*args)\n    return wrapper\n\n@times($a$)\n@logged\ndef add(x, y):\n    '''adds'''\n    return x + y\n\nprint(add($b$, $c$))\nprint(add.__name__, add.__doc__, logged(add).__name__)",
                a=a, b=b, c=c)


def func_functools_tools(r):
    xs = ints(r, 5, 1, 9)
    return fill("import functools, operator\nxs = $xs$\nprint(functools.reduce(lambda a, b: a * 10 + b, xs), functools.reduce(operator.add, xs, 100), functools.reduce(max, xs))\nsquare = functools.partial(pow, exp=2)\nprint(square(7), functools.partial(pow, 2)($k$), list(map(square, xs[:3])))\ncalls = []\n@functools.lru_cache(maxsize=None)\ndef f(n):\n    calls.append(n)\n    return n * n\nprint([f(x) for x in xs + xs], len(calls) == len(set(xs)), f.cache_info().hits)\nprint(list(filter(None, [0, 1, '', 'a'])), sorted(xs, key=operator.neg)[:2])",
                xs=xs, k=r.randint(3, 9))


def func_lambda_map_zip(r):
    xs, ys = ints(r, 4, 1, 9), ints(r, 4, 1, 9)
    return fill("xs, ys = $xs$, $ys$\nprint(list(map(lambda a, b: a * b, xs, ys)), list(zip(xs, ys[:3])), list(zip(*[(1, 'a'), (2, 'b')])))\nprint(list(enumerate(xs, $s$))[:2], list(reversed(xs)), any(x > 8 for x in xs), all(x > 0 for x in ys), sum(map(int, '$d$')))\nprint(dict(zip(xs, ys)), min(zip(xs, ys)), sorted(zip(ys, xs))[0], list(zip()), next(iter(zip(xs, ys))))",
                xs=xs, ys=ys, s=r.randint(1, 9), d=r.randint(100, 99999))


# -- generators and iteration ---------------------------------------------------------------------------------------------------------

def gen_basic_and_exhaustion(r):
    n, m = r.randint(3, 6), r.randint(0, 40)
    return fill("def gen(n):\n    for i in range(n):\n        print('make', i)\n        yield i * $k$\n\ng = gen($n$)\nprint('created')\nprint(next(g), next(g))\nprint(list(g), list(g), next(g, 'done'))\nsq = (x * x for x in range($n$))\nprint(sum(sq), sum(sq), list(sq), $m$)",
                n=n, k=r.randint(2, 9), m=m)


def gen_send_close(r):
    a, b = r.randint(1, 9), r.randint(10, 99)
    return fill("def acc():\n    total = 0\n    try:\n        while True:\n            x = yield total\n            if x is None:\n                continue\n            total += x\n    finally:\n        print('closed at', total)\n\ng = acc()\nprint(next(g), g.send($a$), g.send($a$ * 2), next(g), g.send($b$))\ng.close()\nprint(list(acc.__code__.co_varnames))\ndef two():\n    r = yield from sub()\n    yield r\ndef sub():\n    yield 1\n    yield 2\n    return 'ret'\nprint(list(two()))",
                a=a, b=b)


def gen_itertools(r):
    xs = ints(r, 5, 1, 9)
    return fill("import itertools as it\nxs = $xs$\nprint(list(it.islice(it.count($a$, $b$), 4)), list(it.accumulate(xs)), list(it.chain(xs[:2], 'ab')), list(it.islice(it.cycle('xyz'), 5)))\nprint(list(it.product('ab', repeat=2)), list(it.permutations(xs[:3], 2))[:4], list(it.combinations(range(4), 2)))\nprint([(k, list(g)) for k, g in it.groupby('aabccd')], list(it.takewhile(lambda x: x < 5, xs)), list(it.dropwhile(lambda x: x < 5, xs)), list(it.zip_longest('ab', [1], fillvalue=0)))",
                xs=xs, a=r.randint(0, 9), b=r.randint(1, 5))


def gen_iterator_protocol(r):
    n, m, k = r.randint(3, 6), r.randint(2, 9), r.randint(2, 20)
    return fill("class Countdown:\n    def __init__(self, n):\n        self.n = n\n    def __iter__(self):\n        return self\n    def __next__(self):\n        if self.n <= 0:\n            raise StopIteration\n        self.n -= 1\n        return self.n + 1\n\nc = Countdown($n$)\nprint(list(c), list(c), list(Countdown($m$)))\nit = iter([1, 2, 3])\nprint(next(it), list(it), iter(it) is it)\nclass Bag:\n    def __getitem__(self, i):\n        if i >= $n$:\n            raise IndexError\n        return i * i\nprint(list(Bag()), $k$ in Bag(), sum(Bag()))\nprint(list(iter(lambda c=iter([1, $m$, 0, 5]): next(c), 0)))",
                n=n, m=m, k=k)


# -- classes --------------------------------------------------------------------------------------------------------------------------

def cls_class_vs_instance_attr(r):
    a, b = r.randint(1, 9), r.randint(10, 20)
    return fill("class Box:\n    size = $a$\n    items = []\n    def __init__(self, tag):\n        self.tag = tag\n    def add(self, x):\n        self.items.append(x)\n        self.size += 1\n\nb1, b2 = Box('p'), Box('q')\nb1.add($b$)\nb2.add($b$ + 1)\nprint(Box.size, b1.size, b2.size, b1.items, b2.items is Box.items)\nBox.size = 0\nprint(b1.size, b2.size, sorted(vars(b1)), sorted(vars(b2)))\nb1.__class__.size = 5\nprint(Box.size, hasattr(b2, 'tag'), getattr(b2, 'zz', 'dflt'))",
                a=a, b=b)


def cls_inheritance_mro(r):
    names = r.sample("ABCDEF", 4)
    return fill("class $A$:\n    def who(self):\n        return '$A$'\nclass $B$($A$):\n    def who(self):\n        return '$B$' + super().who()\nclass $C$($A$):\n    def who(self):\n        return '$C$' + super().who()\nclass $D$($B$, $C$):\n    def who(self):\n        return '$D$' + super().who()\n\nprint($D$().who())\nprint([c.__name__ for c in $D$.__mro__])\nprint(issubclass($D$, $C$), isinstance($B$(), $C$), $D$.__bases__[0].__name__, $C$().who())",
                A=names[0], B=names[1], C=names[2], D=names[3])


def cls_dunder_operators(r):
    a, b, c, d = ints(r, 4, 1, 9)
    return fill("class V:\n    def __init__(self, x, y):\n        self.x, self.y = x, y\n    def __add__(self, o):\n        return V(self.x + o.x, self.y + o.y)\n    def __mul__(self, k):\n        return V(self.x * k, self.y * k)\n    __rmul__ = __mul__\n    def __eq__(self, o):\n        return (self.x, self.y) == (o.x, o.y)\n    def __repr__(self):\n        return f'V({self.x}, {self.y})'\n    def __bool__(self):\n        return bool(self.x or self.y)\n    def __len__(self):\n        return 2\n    def __neg__(self):\n        return V(-self.x, -self.y)\n\nu, v = V($a$, $b$), V($c$, $d$)\nprint(u + v, u * 2, 3 * v, -u, u == V($a$, $b$), u != v, [u, v], str(u))\nprint(bool(V(0, 0)), len(u), V(0, 0) == V(0, 0), u in [v, u])",
                a=a, b=b, c=c, d=d)


def cls_str_repr_format(r):
    n, w = r.randint(1, 99), _word(r)
    return fill("class P:\n    def __init__(self, name, n):\n        self.name, self.n = name, n\n    def __repr__(self):\n        return f'P({self.name!r}, {self.n})'\n\nclass Q(P):\n    def __str__(self):\n        return f'<{self.name}>'\n    def __format__(self, spec):\n        return f'Q[{spec}]'\n\np, q = P($w$, $n$), Q($w$, $n$)\nprint(p, str(p), repr(q), q, [q, p], f'{q:fmt}', f'{p!r:>15}|', '%s %r' % (q, q), format(q, ''))",
                w=lit(w), n=n)


def cls_properties_slots(r):
    a, b, k = r.randint(2, 20), r.randint(0, 60), r.randint(1, 9)
    return fill("class Temp:\n    def __init__(self, c):\n        self._c = c\n    @property\n    def f(self):\n        return self._c * 9 // 5 + 32\n    @f.setter\n    def f(self, v):\n        self._c = (v - 32) * 5 // 9\n    @property\n    def c(self):\n        return self._c\n\nt = Temp($a$ * 5)\nprint(t.f, t.c)\nt.f = $b$ + 32\nprint(t.c, t.f)\ntry:\n    t.c = 5\nexcept AttributeError as e:\n    print(type(e).__name__)\nclass S:\n    __slots__ = ('a',)\ns = S()\ns.a = $a$\ntry:\n    s.b = 1\nexcept AttributeError:\n    print('no b', hasattr(s, '__dict__'), s.a)\nt.c if $k$ else 0",
                a=a, b=b, k=k)


def cls_classmethod_static(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill("class Base:\n    count = 0\n    def __init__(self):\n        type(self).count += 1\n    @classmethod\n    def make(cls, n):\n        return [cls() for _ in range(n)]\n    @staticmethod\n    def helper(x):\n        return x * $a$\n    def inst(self):\n        return type(self).__name__\n\nclass Child(Base):\n    pass\n\nBase.make($b$)\nChild.make(2)\nprint(Base.count, Child.count, Child.helper(3), Base().helper(2), Child().inst(), Base.count, Child.count)\nprint(Child.make.__self__ is Child, [type(o).__name__ for o in Child.make(2)])",
                a=a, b=b)


def cls_eq_hash(r):
    a, b, k = r.randint(1, 5), r.randint(1, 5), r.randint(2, 30)
    return fill("class K:\n    def __init__(self, v):\n        self.v = v\n    def __eq__(self, o):\n        return isinstance(o, K) and self.v == o.v\n    def __hash__(self):\n        return hash(self.v)\n\nclass N:\n    def __init__(self, v):\n        self.v = v\n    def __eq__(self, o):\n        return self.v == o.v\n\nd = {K($a$): 'a', K($b$): 'b'}\nprint(len(d), d[K($a$)], K($a$) in d, K(1) == 1)\ntry:\n    {N(1)}\nexcept TypeError as e:\n    print(type(e).__name__)\nprint(N.__hash__, $k$ in {K($k$).v}, len({K(1), K(1), K($k$)}), hash(1) == hash(1.0), 1 == 1.0, {1: 'x', 1.0: 'y', True: 'z'})",
                a=a, b=b, k=k)


def cls_getattr_hooks(r):
    k, n, w = r.randint(1, 9), r.randint(1, 50), _word(r)
    return fill("class Dyn:\n    real = 'R'\n    def __getattr__(self, name):\n        return f'missing:{name}'\n    def __setattr__(self, name, value):\n        object.__setattr__(self, name, value * $k$)\n    def __delattr__(self, name):\n        print('del', name)\n    def __getattribute__(self, name):\n        if name == 'hidden':\n            raise AttributeError(name)\n        return object.__getattribute__(self, name)\n\nd = Dyn()\nd.x = $n$\nd.$w$ = $n$ + 1\nprint(d.x, d.real, d.y, d.$w$, d.hidden, hasattr(d, 'hidden'))\ndel d.x\nprint(d.x, vars(d))",
                k=k, n=n, w=w)


def cls_dataclass_enum(r):
    a, b = r.randint(1, 9), r.randint(1, 9)
    return fill("from dataclasses import dataclass, field, replace\nfrom enum import Enum, IntEnum\n\n@dataclass(order=True)\nclass Pt:\n    x: int\n    y: int = $b$\n    tags: list = field(default_factory=list, compare=False)\n\np, q = Pt($a$), Pt($a$, 1, ['t'])\nprint(p, p == Pt($a$, $b$, ['z']), p > q, replace(p, y=0), sorted([p, q]))\nclass Color(Enum):\n    RED = 1\n    GREEN = 2\nclass Lvl(IntEnum):\n    LOW = 1\n    HIGH = 5\nprint(Color.RED, Color(2).name, Color['RED'].value, list(Color), Lvl.HIGH > Lvl.LOW, Lvl.HIGH + 1, Color.RED == 1, Lvl.LOW == 1)",
                a=a, b=b)


def cls_descriptor_metaclass(r):
    a, b, w = r.randint(2, 9), r.randint(1, 99), _word(r)
    return fill("class Positive:\n    def __set_name__(self, owner, name):\n        self.name = '_' + name\n    def __get__(self, obj, owner=None):\n        return self if obj is None else getattr(obj, self.name, 0)\n    def __set__(self, obj, value):\n        if value < 0:\n            raise ValueError\n        setattr(obj, self.name, value * $a$)\n\nclass Acct:\n    bal = Positive()\n\na = Acct()\na.bal = $b$\nprint(a.bal, Acct.bal.name, vars(a))\ntry:\n    a.bal = -1\nexcept ValueError:\n    print('rejected', a.bal)\nclass Meta(type):\n    def __new__(m, name, bases, ns):\n        ns['tag'] = name.lower() + '$w$'\n        return super().__new__(m, name, bases, ns)\nclass Widget(metaclass=Meta):\n    pass\nprint(Widget.tag, type(Widget).__name__, type(Widget()).__name__)",
                a=a, b=b, w=w)


# -- stdlib behaviours with a fixed contract ------------------------------------------------------------------------------------------

def lib_deque_heapq_bisect(r):
    xs = ints(r, 6, 0, 40)
    return fill("import heapq, bisect\nfrom collections import deque\nxs = $xs$\nh = list(xs)\nheapq.heapify(h)\nprint(heapq.heappop(h), heapq.nsmallest(2, xs), heapq.nlargest(2, xs), len(h))\nheapq.heappush(h, $k$)\nprint(sorted(h)[:3])\ns = sorted(xs)\nprint(bisect.bisect_left(s, $k$), bisect.bisect_right(s, $k$), s)\nbisect.insort(s, $k$)\nprint(s)\nd = deque(xs[:4], maxlen=$m$)\nd.appendleft(1)\nd.rotate(2)\nprint(d, d.popleft(), list(d), len(d))",
                xs=xs, k=r.randint(0, 40), m=r.randint(4, 6))


def lib_re_module(r):
    w1, w2 = _word(r), _word(r)
    n1, n2 = r.randint(1, 99), r.randint(100, 999)
    return fill("import re\ns = '$w1$ $n1$, $w2$ $n2$; $w1$ 7'\nprint(re.findall(r'\\d+', s), re.findall(r'([a-z]+) (\\d+)', s))\nprint(re.sub(r'\\d+', lambda m: str(int(m.group()) * 2), s))\nm = re.search(r'(?P<w>[a-z]+) (?P<n>\\d+)', s)\nprint(m.group('w'), m.group(2), m.span(), m.groupdict(), m.start('n'))\nprint(re.split(r'[,;] ?', s), re.match(r'\\d', s), bool(re.fullmatch(r'[a-z ]+', '$w1$ $w2$')), re.sub(r'(a|e)', r'<\\1>', '$w1$'))\nprint(re.findall(r'a*?', 'aa'), re.sub('x*', '-', 'abc'), re.escape('a.b'))",
                w1=w1, w2=w2, n1=n1, n2=n2)


def lib_json_roundtrip(r):
    a, b = r.randint(1, 99), _word(r)
    return fill("import json\nobj = {'b': [$a$, 2.5, None, True], 'a': {'k': $b$, 'n': -0.0}, 'u': 'é'}\nprint(json.dumps(obj, sort_keys=True))\nprint(json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=False)[:30].count('\\n'), json.dumps([1, (2, 3)], separators=(',', ':')))\nback = json.loads('{\"x\": [1, 2.0, \"s\", null, false], \"y\": {\"z\": 1e2}}')\nprint(back, type(back['y']['z']).__name__, json.loads('1') + 1, json.dumps('a\"b'), json.dumps({1: 2, None: 3}))",
                a=a, b=lit(b))


def lib_datetime_arith(r):
    y, m, d = r.randint(1990, 2030), r.randint(1, 12), r.randint(1, 28)
    return fill("from datetime import date, timedelta\nd = date($y$, $m$, $d$)\nprint(d, d + timedelta(days=$n$), d - timedelta(weeks=1), d.weekday(), d.isoformat(), d.replace(day=1).strftime('%Y/%m/%d'))\nprint((date($y$ + 1, 1, 1) - d).days, d < date($y$, 12, 31), date($y$, 3, 1) - timedelta(days=1), d.toordinal() - date(1, 1, 1).toordinal())\nimport calendar\nprint(calendar.isleap($y$), calendar.monthrange($y$, $m$))",
                y=y, m=m, d=d, n=r.randint(1, 400))


def lib_struct_bytes(r):
    a, b = r.randint(0, 65535), r.randint(0, 255)
    return fill("import struct\np = struct.pack('>HB', $a$, $b$)\nprint(p, len(p), struct.unpack('>HB', p), struct.pack('<H', $a$), struct.calcsize('<IH'))\nb = bytes([$b$, 1, 2])\nprint(b, b[0], b[:2], list(b), b.hex(), bytes.fromhex('0a0b'), int.from_bytes(b, 'big'), ($a$).to_bytes(2, 'little'), b'ab' + b'c', bytearray(b'ab')[0])",
                a=a, b=b)


def lib_string_module_textwrap(r):
    ws = r.sample(WORDS, 5)
    return fill("import string, textwrap\ntext = ' '.join($ws$)\nprint(textwrap.wrap(text, $w$))\nprint(textwrap.shorten(text, width=$w$ + 2, placeholder='~'), textwrap.indent('a\\nb', '> '), textwrap.dedent('  x\\n   y'))\nprint(string.ascii_lowercase[$a$:$a$ + 3], string.digits, string.Template('$$x-$$y').substitute(x=$a$, y='q'), 'ab'.isidentifier())",
                ws=ws, w=r.randint(10, 20), a=r.randint(0, 20)).replace("$x-$y", "$x-$y")


# -- misc semantics -------------------------------------------------------------------------------------------------------------------

def misc_chained_comparison_shortcircuit(r):
    a, b, c = ints(r, 3, 0, 9)
    return fill("a, b, c = $a$, $b$, $c$\ndef t(x):\n    print('eval', x)\n    return x\nprint(a < b < c, a < b == b > c, 0 <= t(a) < t(b))\nprint(t(0) or t(a) or t(b), t(a) and t(0) and t(c), not t(a))\nprint(a if a > b else b, [a, b][a > b], (a, b)[b > c], None or 'x', 0 or [] or None, 1 and 2 and 3, '' and 1)\nprint(a is None, a is not None, None == 0, not None, 1 < 2 < 3 > 2.5)",
                a=a, b=b, c=c)


def misc_walrus_match(r):
    n, p, q, w = r.randint(1, 30), r.randint(1, 9), r.randint(1, 9), _word(r)
    return fill("data = [$n$, '$w$', ($p$, 2), {'k': $q$}, [1, 2, $p$], None, 3.5]\ndef describe(v):\n    match v:\n        case int() if v > 10:\n            return 'big'\n        case int():\n            return 'small'\n        case str():\n            return 'str'\n        case (a, b):\n            return f'pair{a + b}'\n        case {'k': k}:\n            return f'k{k}'\n        case [first, *rest]:\n            return f'seq{first}{len(rest)}'\n        case None:\n            return 'none'\n        case _:\n            return 'other'\nprint([describe(v) for v in data])\nif (m := len(data)) > 5:\n    print(m, (y := m * 2) + 1, y)\nprint([z for x in range($p$) if (z := x * x) > 3])",
                n=n, p=p, q=q, w=w)


def misc_truthiness_identity(r):
    a, b, c = r.randint(1, 9), r.randint(-9, -1), r.choice(['0', 'a', 'no', 'False', ' '])
    return fill("vals = [0, 1, '', 'a', [], [0], {}, {0: 0}, set(), (), (0,), None, 0.0, $a$, '$c$', $b$]\nprint([bool(v) for v in vals])\nprint([v is None for v in vals].count(True), [] == [], [] is [], () == (), {} == set(), 0 == False, '' == None)\nx = [1, 2]\ny = x\nz = list(x)\nprint(x is y, x is z, x == z, id(x) == id(y), type(x) is list, type(None).__name__, isinstance($a$, (str, int)))",
                a=a, b=b, c=c)


def misc_operator_precedence(r):
    a, b, c = r.randint(1, 9), r.randint(1, 5), r.randint(2, 4)
    return fill("a, b, c = $a$, $b$, $c$\nprint(a + b * c ** 2, (a + b) * c, -a ** 2, (-a) ** 2, a - b - c, a ** b ** c % 7)\nprint(a // b * c, a / b * c, not a == b, a < b or c > b and a > c, 2 + 3 << 1, 1 | 2 & 3 ^ 4, ~a + 1, a % b ** c)\nprint(-7 // 2, -7 % 3, 7 // -2, 7.5 // 2, -7.5 % 2, 2 ** 0.5 == 4 ** 0.25, 10 / 4, 10 // 4.0)",
                a=a, b=b, c=c)


def misc_shadowing_builtins(r):
    a, b, w = r.randint(1, 9), r.randint(1, 99), _word(r)
    return fill("def f(list):\n    return list * $a$\nprint(f($b$), f('$w$'), len([1, $a$]))\nsum = $b$\nprint(sum)\ndel sum\nprint(sum([1, 2, 3]))\nclass C:\n    len = 3\n    def n(self):\n        return len('$w$')\n    m = len\nprint(C().n(), C.len, C.m)\nx = 1\ndef g():\n    print(x)\n    return [x for x in range(3)]\nprint(g(), x)\nprint(type(type), type(int), int.__name__, abs.__name__, (lambda: 0).__name__)",
                a=a, b=b, w=w)


def misc_string_mutability_interning(r):
    w, x, n = _word(r), r.choice('xyzq'), r.randint(2, 5)
    return fill("s = $w$\nt = s\ns += '$x$'\nprint(s, t, s is t, t == $w$)\nb = bytearray(t, 'ascii')\nb[0] = ord('Z')\nprint(b, t, bytes(b), b.decode())\nl = list(t)\nl[1] = '-'\nprint(''.join(l), t)\ntry:\n    t[0] = 'Q'\nexcept TypeError as e:\n    print(type(e).__name__)\nprint(t * $n$, t * 0, t[0] * 3 + t[-1], 'a' 'b', 'ab' in 'cabd')",
                w=lit(w), x=x, n=n)


def misc_global_state_init_order(r):
    a, w, v = r.randint(1, 99), _word(r), _word(r)
    return fill("log = []\ndef mark(tag):\n    log.append(tag)\n    return tag\n\nclass A:\n    x = mark('class-$w$')\n    def __init_subclass__(cls, **kw):\n        mark('subclass-' + cls.__name__)\n    def __init__(self):\n        mark('init')\n    def __del__(self):\n        pass\n\nclass B(A):\n    y = mark('b-$v$')\n\ndef f(d=mark('default-$a$')):\n    mark('call')\n\nf(); f()\nB()\nprint(log)\nprint([mark(i) for i in 'ab'], log[-2:], (mark('t'), mark('u')), {mark('k'): mark('v')}, log[-4:])",
                a=a, w=w, v=v)


def misc_dict_views_mutation(r):
    ks = r.sample(WORDS, 4)
    return fill("d = {k: len(k) for k in $ks$}\nkeys, vals = d.keys(), d.values()\nd['new'] = 0\nprint(list(keys)[-1], len(vals), 'new' in keys, sorted(vals))\ntry:\n    for k in d:\n        d[k + '!'] = 1\nexcept RuntimeError as e:\n    print(type(e).__name__)\nfor k in list(d):\n    if len(k) > 4:\n        del d[k]\nprint(sorted(d), keys == d.keys(), d.keys() & {'new'}, sorted(d.keys() - {'new'}))\nxs = [1, 2, 3, 4, 5, 6]\nfor x in xs:\n    if x % 2 == 0:\n        xs.remove(x)\nprint(xs)",
                ks=ks)


def misc_string_int_sorting_keys(r):
    xs = [r.randint(1, 120) for _ in range(6)]
    return fill("xs = $xs$\nss = [str(x) for x in xs]\nprint(sorted(ss), sorted(xs), sorted(ss, key=int) == [str(x) for x in sorted(xs)], max(ss), max(xs))\nprint(sorted(xs, key=lambda x: (x % 3, -x)), sorted(set(xs), reverse=True)[:3], sorted(xs, key=str)[:3])\nprint(sorted([[2, 1], [1, 9], [1, 2], [2]]), sorted([(1, 'b'), (1, 'a'), (0, 'z')]), sorted('Banana', key=str.casefold), sorted([True, 0, 2.5, -1]))",
                xs=xs)


def misc_generators_vs_lists_laziness(r):
    n, m, t = r.randint(3, 6), r.randint(2, 9), r.randint(1, 9)
    return fill("trace = []\ndef f(x):\n    trace.append(x)\n    return x * 2\n\nlazy = map(f, range($n$))\nprint(trace)\nfirst = next(lazy)\nprint(trace, first)\neager = [f(x) for x in range($t$)]\nprint(trace)\nany(f(x) > $m$ for x in range(10, 20))\nprint(trace[-1], len(trace))\nr = range($t$, $n$ * 9 + $t$, $m$)\nprint(r, len(r), r[1], r[-1], $m$ + 13 in r, list(r)[:2], r[::2])",
                n=n, m=m, t=t)


TEMPLATES: dict[str, Callable[[random.Random], str]] = {
    "python3." + name[: name.index("_")] + "." + name[name.index("_") + 1:].replace("_", "-"): fn
    for name, fn in sorted(globals().items(), key=lambda kv: kv[1].__code__.co_firstlineno if callable(kv[1]) and hasattr(kv[1], "__code__") else 0)
    if callable(fn) and getattr(fn, "__module__", None) == __name__ and name.split("_")[0] in {"num", "str", "list", "tuple", "dict", "set", "mutable", "flow", "exc", "with", "func", "gen", "cls", "lib", "misc"}
}
