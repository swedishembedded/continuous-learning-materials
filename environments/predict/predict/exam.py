# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams that no learner has seen for its clients.
# If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by sending an
# email to info@swedishembedded.com.
"""``python -m predict generate-exam``: a fresh Lua 5.1 exam drawn by the environment's own generator (``programs.py``).

    python -m predict generate-exam --interpreter LUA --seed-file PRIVATE/seed --out PRIVATE/exam --name NAME [--per-family 30] [--families v1|v2|v2-new-only]

``--families`` names the frozen template set (``programs.TEMPLATES`` is ``v1``, ``programs_v2.TEMPLATES`` the families no exam has examined).
A family draws the same programs under every set that holds it, so ``v2`` is ``v1`` plus new families and a ``v1`` exam never changes. Items of
a ``v2`` or ``v2-new-only`` exam carry ``family_set`` (``v1`` or ``v2``), the stratum the group comparison reports with
``[strata] family_sets = true``; the provenance records the set's name and the digest of its template sources.

Each family (template) draws programs from a ``random.Random`` seeded by the exam seed and the family's name, in draw order, until it
holds ``--per-family`` items. A program is kept when it is new to the exam (neither the same text nor the same after comments and
whitespace are removed: the overlap audit's near form) and the pinned interpreter derives its reference: run twice in an empty
directory with no environment, exit 0, the same output both times, non-empty, at most ``MAX_LINES`` lines and ``MAX_CHARS`` characters,
no address of a table, function, thread or userdata. Nothing is selected by how any model answers.

The seed is the exam's secret: it is read from (or drawn into, mode 600) ``--seed-file`` in a directory only its owner can enter, and is
written nowhere else; the provenance records ``seed: null``. The output directory receives the exam ``<name>.jsonl``, its provenance
``<name>.provenance.json`` (items, families, exam sha256, interpreter, generator version and templates digest) and an examination
collection ``predict-<name>/collection.toml`` that names the exam by absolute path, for the examiner."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import secrets
import stat
import subprocess
import tomllib
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

from materials.examination.overlap import near_form

from . import generate, programs, programs_v2

GENERATOR_VERSION = 1  # the drawing algorithm; the template set is versioned by its name (FAMILY_SETS)
PINNED = {"banner": "Lua 5.1.5", "sha256": "4341300318ecc67f4e077b0db1c6b6160a39d39fb5b01eb29c194972130d25c7"}
MAX_LINES = 24
MAX_CHARS = 1500
MAX_DRAWS_PER_ITEM = 40  # a family that needs more draws than this per kept item has too little variety to fill its share
DEFAULT_PER_FAMILY = 30
DEFAULT_FAMILIES = "v1"
INSTRUCTION = "What does the following Lua code print?\n\n```lua\n%s\n```"
_ADDRESS = re.compile(r"\b(table|function|thread|userdata): (0x)?[0-9a-fA-F]{6,}|\bfile \((0x)?[0-9a-fA-F]{6,}\)")
_PYTHON_ADDRESS = re.compile(r"\bat 0x[0-9a-fA-F]{4,}>|\bobject at 0x[0-9a-fA-F]+")  # <function f at 0x7f...>, <__main__.C object at 0x...>
_COMMENTS = re.compile(tomllib.loads((Path(__file__).resolve().parents[1] / "protocols.toml").read_text())["overlap"]["comments"]["lua51"], re.S)


class FamilySet:
    """A named, frozen set of families: the modules whose templates it draws (in this order) and the ``family_set`` each module's items are
    marked with. An exam's items are marked only when its set is not ``v1``, so that a ``v1`` exam stays byte for byte what it always was."""

    def __init__(self, modules: list[tuple[str, object]]) -> None:
        self.modules = modules

    @property
    def templates(self) -> dict[str, Callable[[random.Random], str]]:
        return {family: template for _, module in self.modules for family, template in module.TEMPLATES.items()}

    def marked(self, family: str) -> str:
        return next(label for label, module in self.modules if family in module.TEMPLATES)

    def digest(self) -> str:
        """sha256 of the template sources, concatenated in order (for ``v1``, the digest of ``programs.py`` alone, as before the sets)."""
        return hashlib.sha256(b"".join(Path(module.__file__).read_bytes() for _, module in self.modules)).hexdigest()


FAMILY_SETS = {
    "v1": FamilySet([("v1", programs)]),
    "v2": FamilySet([("v1", programs), ("v2", programs_v2)]),
    "v2-new-only": FamilySet([("v2", programs_v2)]),
}


def family_set(name: str) -> FamilySet:
    if name not in FAMILY_SETS:
        raise SystemExit(f"unknown family set {name!r}: one of {', '.join(FAMILY_SETS)}")
    return FAMILY_SETS[name]


def near(code: str) -> str:
    """The program's near form (comments and all whitespace removed), the identity duplicates are found by, as in the overlap audit."""
    return near_form(code, _COMMENTS)


def is_pinned(interpreter: Path) -> bool:
    return generate.sha256_file(interpreter.resolve()) == PINNED["sha256"]


def check_pinned(interpreter: str) -> None:
    """Refuse any interpreter but the pinned binary (by its sha256, then its banner): the references are that binary's output."""
    path = Path(interpreter)
    if not path.is_file() or not is_pinned(path):
        digest = generate.sha256_file(path.resolve()) if path.is_file() else "missing"
        raise SystemExit(f"{interpreter} is not the pinned {PINNED['banner']} interpreter (sha256 {digest}, pinned {PINNED['sha256']})")
    generate.check_interpreter(interpreter, {"language": "lua51", "interpreter": PINNED})


def address_pattern(language: str) -> re.Pattern:
    """How an object address shows in ``language``'s output: Python reprs ``at 0x...``, everything else (Lua 5.1 and its dialects) as in ``_ADDRESS``."""
    return _PYTHON_ADDRESS if language == "python3" else _ADDRESS


def derive(interpreter: str, code: str, language: str = "lua51") -> tuple[str | None, str | None]:
    """The program's reference (its standard output, the final newline removed) and None, or None and why it has none
    (``category: detail``). ``language`` picks how the interpreter is invoked and how an address looks."""
    address = address_pattern(language)
    outputs = []
    for _ in range(2):
        try:
            done = generate._run(interpreter, language, code)
        except subprocess.TimeoutExpired:
            return None, "timeout: the program did not finish"
        if done.returncode != 0:
            return None, f"exit: status {done.returncode}: {done.stderr.strip()[:120]}"
        if address.search(done.stdout):  # checked first: an address usually differs between runs too
            return None, "address: the output shows an object address"
        outputs.append(done.stdout)
    if outputs[0] != outputs[1]:
        return None, "nondeterministic: the output differs between two runs"
    output = outputs[0].removesuffix("\n")
    if not generate.normalise(output):
        return None, "empty: the program prints nothing to predict"
    if len(output) > MAX_CHARS or output.count("\n") + 1 > MAX_LINES:
        return None, f"long: more than {MAX_LINES} lines or {MAX_CHARS} characters"
    return output, None


def _stream(seed: int, family: str, template: Callable[[random.Random], str]) -> Iterator[str]:
    rng = random.Random(f"{seed}/{family}")  # keyed by the family alone: a family draws the same programs in every set that holds it
    while True:
        yield template(rng)


def select(seed: int, per_family: int, accept: Callable[[str], tuple[str | None, str | None]],
           families: str = DEFAULT_FAMILIES) -> tuple[list[dict], Counter]:
    """The exam's items of the family set ``families``, family by family in template order: each family's draws in order, a draw kept when it
    is new to the exam (across every family of the set) and ``accept`` gives it a reference. Returns the items and the count of each reason a draw was not kept."""
    chosen = family_set(families)
    seen: set[str] = set()
    items: list[dict] = []
    rejected: Counter = Counter()
    for family, template in chosen.templates.items():
        kept = draws = 0
        for code in _stream(seed, family, template):
            draws += 1
            if draws > per_family * MAX_DRAWS_PER_ITEM:
                raise SystemExit(f"{family}: only {kept} distinct valid programs in {draws - 1} draws; the template needs more variety")
            key = near(code)
            if key in seen:
                rejected["duplicate"] += 1
                continue
            seen.add(key)  # a rejected program is not drawn again either
            reference, why = accept(code)
            if why is not None:
                rejected[why.split(":", 1)[0]] += 1
                continue
            item = {"family": family, "instruction": INSTRUCTION % code, "reference": reference}
            if families != "v1":
                item["family_set"] = chosen.marked(family)
            items.append(item)
            kept += 1
            if kept == per_family:
                break
    return items, rejected


def draw(seed: int, per_family: int, families: str = DEFAULT_FAMILIES) -> list[tuple[str, str]]:
    """The (family, program) draws an exam of this seed would consider first, without running them (deduplicated, not yet derived)."""
    items, _ = select(seed, per_family, lambda code: ("", None), families)
    return [(i["family"], generate.program_of(i, "lua51")) for i in items]


def _write_private(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as f:
        f.write(data)
    os.replace(temporary, path)


def generate_exam(interpreter: str, seed: int, out: Path, name: str, per_family: int = DEFAULT_PER_FAMILY, families: str = DEFAULT_FAMILIES) -> dict:
    """Draw, derive and write the exam ``name`` into ``out`` (see the module doc); returns its provenance (which holds no seed)."""
    check_pinned(interpreter)
    if per_family < 1:
        raise SystemExit("--per-family must be at least 1")
    chosen = family_set(families)
    items, rejected = select(seed, per_family, lambda code: derive(interpreter, code), families)
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    exam = out / f"{name}.jsonl"
    raw = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode()
    _write_private(exam, raw)
    digest = hashlib.sha256(raw).hexdigest()
    family_count = len({i["family"] for i in items})
    provenance = {
        "name": name, "language": "lua51", "seed": None, "items": len(items), "families": family_count, "per_family": per_family,
        "source": f"the environment's own Lua 5.1 program generator (python -m predict generate-exam, version {GENERATOR_VERSION}), drawn with a seed "
                  "only the examiner holds",
        "selection": "none by any model: per family, every distinct program the template draws, in draw order, that the pinned interpreter "
                     "runs deterministically with a bounded, address-free output, until the family holds its share",
        "interpreter": PINNED, "tier": None, "sealed": True, "exam_sha256": digest,
        "generator": {"version": GENERATOR_VERSION, "family_set": families, "templates": len(chosen.templates), "templates_sha256": chosen.digest()},
        "draws_not_kept": dict(sorted(rejected.items())),
    }
    _write_private(exam.with_suffix(".provenance.json"), (json.dumps(provenance, indent=1, sort_keys=True) + "\n").encode())
    collection = out / f"predict-{name}"
    collection.mkdir(exist_ok=True, mode=0o700)
    _write_private(collection / "collection.toml", (
        "# An examination collection of a generated exam (python -m predict generate-exam): the examiner reads the\n"
        "# exam it names; it is not materialised as task folders.\n"
        f'schema = "materials.collection/1"\ngenerator = "predict"\ntasks = {len(items)}\n\n[inputs]\n'
        f"exam = {json.dumps(str(exam.resolve()))}\nexam_sha256 = \"{digest}\"\n\n[admission]\n"
        f'interpreter = "{PINNED["banner"]}"\nreferences_rederived = {len(items)}\nexam_items = {len(items)}\n').encode())
    return provenance


def draw_seed(path: Path) -> str:
    """The exam seed held in ``path``; a fresh one (63 random bits, in decimal) is drawn into it, mode 600, when it does not exist.
    The file must be private (mode 600) and its directory too (mode 700; created so when missing). The seed is never printed."""
    path = Path(os.path.abspath(path))
    parent = path.parent
    if not parent.exists():
        parent.mkdir(mode=0o700, parents=True)
    if stat.S_IMODE(parent.stat().st_mode) & 0o077:
        raise SystemExit(f"{parent}: the seed's directory must be private (mode 700)")
    if path.exists():
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise SystemExit(f"{path}: the seed file must be private (mode 600)")
        seed = path.read_text().strip()
        if not seed:
            raise SystemExit(f"{path}: the seed file is empty")
        return seed
    seed = str(secrets.randbits(63) or 1)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(seed + "\n")
    return seed


def read_or_draw_seed(path: Path) -> int:
    """The exam seed held in ``path`` as a number (drawn into it, mode 600 in a private directory, when it does not exist; never
    printed)."""
    text = draw_seed(path)
    if not text.isdigit():
        raise SystemExit(f"{path}: a predict exam seed is a decimal number")
    return int(text)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="predict generate-exam", description=__doc__.splitlines()[0])
    parser.add_argument("--interpreter", help=f"the pinned {PINNED['banner']} binary (sha256 {PINNED['sha256']}); any other is refused")
    parser.add_argument("--seed-file", required=True, type=Path, help="the exam's secret seed: read, or drawn into it (mode 600) when absent")
    parser.add_argument("--out", required=True, type=Path, help="where the exam, its provenance and its collection are written (keep it private)")
    parser.add_argument("--name", required=True)
    parser.add_argument("--per-family", type=int, default=DEFAULT_PER_FAMILY, help="items per family (template)")
    parser.add_argument("--families", choices=list(FAMILY_SETS), default=DEFAULT_FAMILIES,
                        help="the template set: v1 (the 78 original families; items carry no family_set, byte for byte as ever), v2 (v1 plus the new "
                             "families, every item marked family_set v1 or v2) or v2-new-only (only the new families)")
    parser.add_argument("--language", action="append", default=[], metavar="NAME[=INTERPRETER]",
                        help="draw a multi-language exam instead (repeatable): python3, or a Lua 5.1 dialect lua51-dialect-<x>; the interpreter "
                             "python3 defaults to the host's python3, a Lua 5.1 dialect names its interpreter; items are marked "
                             "family_set = the language, one combined exam and one exam per language are written (multi.py)")
    parser.add_argument("--expect-sha256", action="append", default=[], metavar="NAME=HEX",
                        help="with --language: refuse the language's interpreter unless its binary has this sha256")
    parser.add_argument("--semantic", action="store_true",
                        help="with --language: keep only semantic references (no memorised digits or interpreter internals, predict/semantic.py); "
                             "a template that cannot fill its share is dropped and listed in the provenance")
    args = parser.parse_args(argv)
    if args.language:
        if args.interpreter or args.families != DEFAULT_FAMILIES:
            parser.error("--language draws a multi-language exam: --interpreter and --families belong to the Lua 5.1 exam")
        from . import multi

        expected = dict(spec.partition("=")[::2] for spec in args.expect_sha256)
        provenance = multi.generate_multi(multi.parse_languages(args.language), read_or_draw_seed(args.seed_file), args.out, args.name,
                                          args.per_family, expected, semantic_only=args.semantic)
        counts = ", ".join(f"{n} {name}" for name, n in sorted(Counter(
            json.loads(line)["family_set"] for line in (args.out / f"{args.name}.jsonl").read_text().splitlines()).items()))
        print(f"{provenance['items']} items in {provenance['families']} families ({counts}), sha256 {provenance['exam_sha256']}: {args.out}")
        return 0
    if args.semantic:
        parser.error("--semantic goes with --language")
    if not args.interpreter or args.expect_sha256:
        parser.error("--interpreter is required (the pinned Lua 5.1 binary); --expect-sha256 goes with --language")
    provenance = generate_exam(args.interpreter, read_or_draw_seed(args.seed_file), args.out, args.name, args.per_family, args.families)
    print(f"{provenance['items']} items in {provenance['families']} families, sha256 {provenance['exam_sha256']}: {args.out}")
    return 0
