# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building sealed program-output exams that measure a language's semantics rather than
# memorised digits for its clients. If your team needs expertise in exam validity then you can procure our services by sending an
# email to info@swedishembedded.com.
"""Which references test a language's semantics. A reference is not semantic when predicting it needs memorised digits or interpreter
internals rather than the language's rules: a fractional number with more than six significant digits (``math.sqrt(20)``), an integer of
more than seven digits, an object or address repr, a listing of two or more dunder names, or an interpreter's version. A semantic exam
(``--semantic``) keeps only semantic references; the examiner's own rule, independent of any learner's."""

from __future__ import annotations

import re

THRESHOLDS = {"max_fraction_significant_digits": 6, "max_integer_digits": 7, "max_dunder_names": 1}

_NUMBER = re.compile(r"(?<![\w.])-?(\d+)(?:\.(\d+))?(?:[eE][-+]?\d+)?(?![\w.])")
_REPR = re.compile(r"0x[0-9a-fA-F]{6,}|\bobject at\b|<function\b|<class\b|<built-in\b|<bound method\b|\b(table|function|thread|userdata): ")
_DUNDER = re.compile(r"__[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*__")
_VERSION = re.compile(r"\bLua 5\.\d\b|\b3\.1[0-9]\.\d+\b|\bPython 3\.\d+")


def _significant(whole: str, fraction: str) -> int:
    return len((whole + fraction).lstrip("0")) or 1


def why(reference: str) -> str | None:
    """None when ``reference`` is semantic, else the reason it is not (``memorisation: detail``)."""
    for match in _NUMBER.finditer(reference):
        whole, fraction = match.group(1), match.group(2)
        if fraction is not None and _significant(whole, fraction) > THRESHOLDS["max_fraction_significant_digits"]:
            return f"memorisation: {match.group(0)} needs more than {THRESHOLDS['max_fraction_significant_digits']} significant digits"
        if fraction is None and len(whole.lstrip("0")) > THRESHOLDS["max_integer_digits"]:
            return f"memorisation: {match.group(0)} has more than {THRESHOLDS['max_integer_digits']} digits"
    if _REPR.search(reference):
        return "memorisation: an object or address repr"
    if len(_DUNDER.findall(reference)) > THRESHOLDS["max_dunder_names"]:
        return "memorisation: a listing of interpreter internals"
    if _VERSION.search(reference):
        return "memorisation: an interpreter version"
    return None
