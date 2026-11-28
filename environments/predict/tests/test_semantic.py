# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building sealed program-output exams that measure a language's semantics rather than
# memorised digits for its clients. If your team needs expertise in exam validity then you can procure our services by sending an
# email to info@swedishembedded.com.
"""A semantic exam keeps only references a reader can derive from the language's rules: no long float digits, huge integers, object
reprs, internals listings or interpreter versions."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

from predict import semantic  # noqa: E402


def test_references_that_need_memorised_digits_or_internals_are_not_semantic() -> None:
    for output in ("4.47213595499958", "x=0.3333333", "123456789", "<function f at 0x7f00aa>", "<__main__.C object at 0x1>",
                   "table: 0x55aa11bb22cc", "['__module__', '__doc__']", "Lua 5.1", "3.14.4 (main)"):
        assert semantic.why(output) is not None, output


def test_short_numbers_text_and_ordinary_structure_are_semantic() -> None:
    for output in ("3.5", "0.25\n-12", "1234567", "hello world", "{1, 2, 3}", "True\nFalse", "__init__", "1e-05", "a b c\n10 20"):
        assert semantic.why(output) is None, output


def test_the_thresholds_are_recorded() -> None:
    assert semantic.THRESHOLDS == {"max_fraction_significant_digits": 6, "max_integer_digits": 7, "max_dunder_names": 1}
