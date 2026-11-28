# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for keeping evaluation sets uncontaminated by training material for its clients. If your
# team needs expertise in train/test overlap audits for code models then you can procure our services by sending an email to
# info@swedishembedded.com.
"""Overlap audit, an integrity check of an examination: how many items of the training material a candidate brings are programs of the
sealed collection. Only counts leave this module."""

from __future__ import annotations

import json
import re
from pathlib import Path

_FENCE = re.compile(r"```[a-zA-Z0-9]*\n(.*?)```", re.S)


def exact_form(program: str) -> str:
    """A program as text with its line endings and surrounding blank space normalised."""
    return "\n".join(line.rstrip() for line in program.strip().splitlines())


def near_form(program: str, comments: re.Pattern | None) -> str:
    """A program with comments removed (when the language's pattern is known), case kept, and all whitespace dropped: two programs that
    differ only in layout or comments have the same near form."""
    return re.sub(r"\s+", "", comments.sub("", program) if comments else program)


def item_program(instruction: str) -> str | None:
    blocks = _FENCE.findall(instruction)
    return blocks[-1] if len(blocks) == 1 else None


def record_program(line: str) -> str | None:
    """The program a training-material line carries (``program``, ``code`` or the one fenced block of its ``instruction``), else None."""
    try:
        record = json.loads(line)
        program = record.get("program") or record.get("code") or (item_program(record["instruction"]) if "instruction" in record else None)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return program if isinstance(program, str) and program.strip() else None


def _comments_of(comment_pattern: str | dict[str, str] | None, item: dict) -> re.Pattern | None:
    """The comment pattern that applies to ``item``: the one pattern given, or, for a collection of several languages (a dict of language to
    pattern), the pattern of the item's own ``language``; None when the language's comments are not known."""
    pattern = comment_pattern.get(str(item.get("language"))) if isinstance(comment_pattern, dict) else comment_pattern
    return re.compile(pattern, re.S) if pattern else None


def _item_forms(items: list[dict], comment_pattern: str | dict[str, str] | None) -> list[tuple[str, str, re.Pattern | None] | None]:
    """Per item its (exact, near, comment pattern) forms, None for an item that holds no single program."""
    forms = []
    for item in items:
        program = item["program"] if "program" in item else item_program(item["instruction"])  # a task item says it holds none
        comments = _comments_of(comment_pattern, item)
        forms.append(None if program is None else (exact_form(program), near_form(program, comments), comments))
    return forms


def _near_keys(program: str, patterns: set[re.Pattern | None]) -> set[tuple[re.Pattern | None, str]]:
    """The program's near form under each comment pattern an item of the collection is read with."""
    return {(p, near_form(program, p)) for p in patterns}


def audit(training_material: Path, items: list[dict], comment_pattern: str | dict[str, str] | None = None) -> dict:
    """Counts only: records checked, exact matches, near duplicates beyond the exact ones, records that held no program."""
    forms = [f for f in _item_forms(items, comment_pattern) if f]
    exact = {e for e, _, _ in forms}
    near = {(c, n) for _, n, c in forms}
    patterns = {c for _, _, c in forms}
    checked = exact_matches = near_only = unreadable = 0
    for line in training_material.read_text().splitlines():
        if not line.strip():
            continue
        checked += 1
        program = record_program(line)
        if program is None:
            unreadable += 1
        elif exact_form(program) in exact:
            exact_matches += 1
        elif _near_keys(program, patterns) & near:
            near_only += 1
    return {"records_checked": checked, "exact_matches": exact_matches, "near_duplicates": near_only, "unreadable": unreadable}


def matching_ids(materials: list[Path], items: list[dict], comment_pattern: str | dict[str, str] | None = None) -> set[str]:
    """Ids of the items whose program equals (exactly, or after comments and whitespace are removed) a program of any of the
    material files. The ids are for the caller's own use; nothing item-level is ever reported."""
    forms = _item_forms(items, comment_pattern)
    patterns = {f[2] for f in forms if f}
    exact: set[str] = set()
    near: set[tuple[re.Pattern | None, str]] = set()
    for path in materials:
        for line in path.read_text().splitlines():
            if line.strip() and (program := record_program(line)) is not None:
                exact.add(exact_form(program))
                near |= _near_keys(program, patterns)
    return {item["id"] for item, form in zip(items, forms, strict=True) if form and (form[0] in exact or (form[2], form[1]) in near)}


_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|\S")


def token_set(program: str, comments: re.Pattern | None) -> frozenset[str]:
    """A program's normalised token set: comments removed, then identifiers, numbers and single punctuation characters."""
    return frozenset(_TOKEN.findall(comments.sub("", program) if comments else program))


def nearest_similarity(materials: list[Path], items: list[dict], comment_pattern: str | dict[str, str] | None = None) -> list[float | None]:
    """Per item (in order) the token-set Jaccard similarity of its program to the most similar program of any material file (1.0: the
    same tokens); None for an item that holds no single program, 0.0 when there is no material. For the caller's aggregates only."""
    patterns = {_comments_of(comment_pattern, item) for item in items}
    corpus: dict[re.Pattern | None, set[frozenset[str]]] = {p: set() for p in patterns}
    for path in materials:
        for line in path.read_text().splitlines():
            if line.strip() and (program := record_program(line)) is not None:
                for p in patterns:
                    corpus[p].add(token_set(program, p))
    by_size = {p: sorted(tokens, key=len) for p, tokens in corpus.items()}
    found: list[float | None] = []
    for item in items:
        program = item["program"] if "program" in item else item_program(item["instruction"])
        if program is None:
            found.append(None)
            continue
        comments = _comments_of(comment_pattern, item)
        tokens = token_set(program, comments)
        best = 0.0
        for other in by_size[comments]:
            if len(other) * 1.0 < best * len(tokens) or (best and len(tokens) < best * len(other)):
                continue  # |A n B| / |A u B| <= min / max: this one cannot beat the best so far
            union = len(tokens | other)
            if union and (score := len(tokens & other) / union) > best:
                best = score
                if best == 1.0:
                    break
        found.append(best)
    return found
