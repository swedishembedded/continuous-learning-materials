#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Markdown headings for the Vim user manual as OCR leaves it.

The manual's chapters start at a ``usr_NN.txt`` header line and its sections at a line ``NN.N  Title``. Those lines become
``#`` and ``##`` headings so that ``source.ingest`` splits the manual into its own sections; the tables of contents, which repeat
the titles, are left as they are. Reads one file, writes another.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CHAPTER = re.compile(r"^usr_(\d\d)\.txt\s+For Vim version")
SECTION = re.compile(r"^(\d\d\.\d+)\s+(\S.*)$")
RULE = re.compile(r"^={20,}\s*$")


def add_headings(text: str) -> str:
    """The manual with a ``#`` line at each chapter and a ``##`` line at each section's own title. A section title is the last
    place its number is written at the start of a line: the tables of contents (the manual's, then the chapter's) come first, and
    OCR dropped the rule above many titles, so a rule is not required."""
    lines = text.split("\n")
    last: dict[str, int] = {}
    for i, line in enumerate(lines):
        match = SECTION.match(line)
        if match:
            last[match.group(1)] = i
    out: list[str] = []
    for i, line in enumerate(lines):
        chapter, section = CHAPTER.match(line), SECTION.match(line)
        if chapter:
            out += [f"# Chapter {chapter.group(1)}", "", line]
        elif section and last[section.group(1)] == i:
            while out and (not out[-1].strip() or RULE.match(out[-1])):  # a rule, or the blank lines, above the title
                out.pop()
            out += ["", f"## {section.group(1)} {section.group(2).strip()}"]
        else:
            out.append(line)
    return "\n".join(out)


MAX_WORDS = 1500


def split_long(text: str, limit: int = MAX_WORDS) -> str:
    """The text with a ``###`` heading wherever a section has run past ``limit`` words, at the next blank line, so that
    no section is more than one model call can read."""
    out: list[str] = []
    words, part, heading = 0, 1, ""
    for block in text.split("\n\n"):
        if block.lstrip().startswith(("# ", "## ")):
            words, part, heading = 0, 1, block.strip().splitlines()[0].lstrip("# ")
        elif words >= limit and heading:
            part += 1
            out.append(f"### {heading}, part {part}")
            words = 0
        words += len(block.split())
        out.append(block)
    return "\n\n".join(out)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: manual_headings.py IN.md OUT.md", file=sys.stderr)
        return 2
    Path(argv[2]).write_text(split_long(add_headings(Path(argv[1]).read_text())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
