# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""The OCR'd manual gets the headings its sections are split at, and no section is longer than a model can read."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from environments.vim import manual_headings as headings  # noqa: E402

TOC = "02.1 Inserting text\n02.2 Moving around\n"
BODY = "usr_02.txt For Vim version 8.0.\n\n====================\n02.1 Inserting text\n\nType i.\n\n02.2 Moving around\n\nUse hjkl.\n"


def test_a_section_title_is_the_last_place_its_number_starts_a_line():
    out = headings.add_headings(TOC + BODY)
    assert re.findall(r"^## .*$", out, re.M) == ["## 02.1 Inserting text", "## 02.2 Moving around"]
    assert out.startswith(TOC)  # the table of contents keeps its lines


def test_a_chapter_header_becomes_a_chapter_heading():
    assert "# Chapter 02" in headings.add_headings(BODY)


def test_a_long_section_is_cut_at_a_blank_line_and_each_part_is_named():
    text = "## 03.1 Words\n\n" + "\n\n".join(" ".join(["word"] * 400) for _ in range(5))
    out = headings.split_long(text, limit=700)
    assert re.findall(r"^### .*$", out, re.M) == ["### 03.1 Words, part 2", "### 03.1 Words, part 3"]
    assert all(len(part.split()) <= 800 for part in re.split(r"^#+ .*$", out, flags=re.M))
