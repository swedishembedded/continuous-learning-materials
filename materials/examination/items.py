# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for examining learning systems independently of the systems that learn for its clients.
# If your team needs expertise in sealed, signed evaluation of self-improving models then you can procure our services by
# sending an email to info@swedishembedded.com.
"""The items of a sealed exam as an examination puts them to a model, each with the id and digest the examination's item manifest pins.

An exam is a collection directory holding ``collection.toml`` whose ``[inputs]`` name the exam (a JSONL file, one item per line)
and its sha256, and whose ``generator`` names the environment (``environments/<generator>``) that declares the protocols and the
check. An item is a line of the exam; its id is its line number and its digest that of its canonical JSON. The exam file is
refused when its sha256 is not the one the collection names."""

from __future__ import annotations

import hashlib
import json
import tomllib
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from materials.errors import UsageError
from materials.examination.protocols import Declaration, load_declaration
from materials.hashing import sha256_file
from materials.jsonio import canonical_bytes

MULTI_LANGUAGE = "multi"  # an exam whose items are of several languages, each item naming its own (``language``)


@dataclass(frozen=True)
class Collection:
    """A sealed exam's examination material: its items and the environment that declares its protocols."""

    name: str
    environment: str
    exam_sha256: str  # digest of the exam: the exam file, or the item manifest (ids and digests) of a selection
    items: list[dict]
    language: str | None
    declaration: Declaration
    selection: dict = field(default_factory=dict)
    sealed: bool = False  # sealed exam material (an exam drawn from a private seed): only then can a verdict claim generalisation

    @property
    def comment_pattern(self) -> str | dict[str, str] | None:
        """How the programs' comments are recognised: the pattern of the collection's language, or, for a collection of several languages
        (``language`` is ``MULTI_LANGUAGE``; each item names its own), every language's pattern."""
        patterns = self.declaration.comment_patterns
        return dict(patterns) if self.language == MULTI_LANGUAGE else patterns.get(self.language or "")

    @property
    def manifest(self) -> dict[str, str]:
        """The expected item manifest: item id -> digest."""
        return {item["id"]: item["digest"] for item in self.items}

    @property
    def by_id(self) -> dict[str, dict]:
        return {item["id"]: item for item in self.items}


def load_collection(path: Path, root: Path, per_lineage: int | None = None) -> Collection:
    """The collection at ``path`` (its directory); ``root`` is the repository root, where ``environments/<generator>`` is and relative exam paths
    start. ``per_lineage`` keeps the first N items of each lineage (an exam item's family) in id order."""
    if per_lineage is not None and per_lineage < 1:
        raise UsageError("--per-lineage must be at least 1")
    manifest = path / "collection.toml"
    try:
        data = tomllib.loads(manifest.read_text())
        exam = root / data["inputs"]["exam"]
        expected, environment = data["inputs"]["exam_sha256"], data["generator"]
    except (OSError, ValueError, KeyError) as exc:
        raise UsageError(f"{path}: not a collection of an exam ({exc})") from None
    if selecting := sorted(set(data["inputs"]) - {"exam", "exam_sha256"}):  # the generator's own selection is not re-implemented here
        raise UsageError(f"{path}: the collection selects items of its exam ({', '.join(selecting)}): examine the whole exam's collection "
                         "with --per-lineage instead of guessing which items it holds")
    digest = sha256_file(exam)
    if digest != expected:
        raise UsageError(f"{exam}: sha256 {digest} is not the manifest's {expected}: the exam changed")
    provenance = exam.with_suffix(".provenance.json")
    recorded = json.loads(provenance.read_text()) if provenance.is_file() else {}
    language = recorded.get("language")
    rows = [json.loads(line) for line in exam.read_text().splitlines() if line.strip()]
    items = [{**row, "id": str(n), "digest": hashlib.sha256(canonical_bytes(row)).hexdigest(), "lineage": row.get("family", str(n))}
             for n, row in enumerate(rows)]
    selection = {"set": "all", "per_lineage": per_lineage}
    if per_lineage is not None:
        items = _per_lineage(items, per_lineage)
        digest = manifest_digest(items)
    return Collection(path.name, environment, digest, items, language, load_declaration(root / "environments" / environment), selection,
                      recorded.get("sealed") is True)


def _per_lineage(items: list[dict], count: int) -> list[dict]:
    kept: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        if len(kept[item["lineage"]]) < count:
            kept[item["lineage"]].append(item)
    keep = {id(i) for group in kept.values() for i in group}
    return [i for i in items if id(i) in keep]


def manifest_digest(items: list[dict]) -> str:
    """An exam's digest over its item manifest: each item's id and content digest, in the order given (by id)."""
    return hashlib.sha256("".join(f"{i['id']} {i['digest']}\n" for i in items).encode()).hexdigest()
