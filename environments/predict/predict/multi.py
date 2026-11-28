# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for building fresh, sealed program-output exams across several languages that no learner has seen
# for its clients. If your team needs expertise in seeded, interpreter-verified exam generation then you can procure our services by
# sending an email to info@swedishembedded.com.
"""``python -m predict generate-exam --language NAME[=INTERPRETER] ...``: a sealed exam over output-prediction languages beyond Lua 5.1.

Languages (each a ``family_set`` mark on its items, so the group comparison reports them as strata with ``[strata] family_sets = true``):

* ``lua51``: stock Lua 5.1.5 (the pinned binary), template set v2 (``programs.py`` and ``programs_v2.py``, families under their own names, so
  a seed draws the programs a ``--families v2`` exam draws); an item records its set (v1 or v2) as ``template_set``, never as ``family_set``;
* ``python3``: Python 3 programs (``programs_python.py``), run by the node's ``python3`` as ``python3 -I -``;
* ``lua51-dialect-<x>``: a counterfactual Lua 5.1 dialect (``programs_dialect.py``), run by the interpreter of that dialect; the documented
  dialect (``plus-concat``, ``zero-index``) is read from the interpreter's banner, so the label ``<x>`` says nothing about the rules.

Nothing here knows an interpreter in advance: the draw pins the binary it was given by its sha256 and its version banner, records both in the
provenance, and refuses a binary that differs from ``--expect-sha256 NAME=HEX``. Every program runs twice in an empty directory with no
environment under ``sandbox.py``'s limits (memory, CPU time, no inet sockets, ``MAX_SECONDS`` wall time); it is kept when both runs
exit 0 with the same non-empty output of at most ``exam.MAX_LINES`` lines and ``exam.MAX_CHARS`` characters showing no object address, and
it is new to the exam (the same text, or the same after comments and whitespace are removed). A family keeps its first ``--per-family``
such draws in draw order; its stream is keyed by the exam seed and the family's own name, which carries the language. Nothing is selected by
how any model answers.

One draw writes, into ``--out``: the combined exam ``<name>.jsonl`` (language ``multi``; each item names its ``language`` and carries
``family_set`` = the language), a per-language exam ``<name>-<language>.jsonl`` of the same items (the one ``predict generate`` admits), their
provenances and one examination collection for each (``predict-<name>``, ``predict-<name>-<language>``). The seed is the exam's secret and is
handled as in ``exam.py``."""

from __future__ import annotations

import hashlib
import json
import random
import re
import shutil
import subprocess
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from materials.examination.items import MULTI_LANGUAGE
from materials.examination.overlap import near_form

from . import exam, generate, programs_dialect, programs_python, sandbox, semantic

GENERATOR_VERSION = 1
DIALECT_PREFIX = "lua51-dialect-"
_PROTOCOLS = Path(__file__).resolve().parents[1] / "protocols.toml"
Template = Callable[[random.Random], str]


@dataclass(frozen=True)
class Language:
    """An exam language: what is asked, what is drawn, which files freeze its templates and how its comments are recognised."""

    name: str
    question: str  # the instruction, with %s for the program
    templates: dict[str, Template]
    sources: list[Path]
    comments: re.Pattern
    template_sets: Callable[[str], str] | None = None  # family -> the frozen set (v1 or v2) it came from, recorded as the item's ``template_set``

    def digest(self) -> str:
        return hashlib.sha256(b"".join(path.read_bytes() for path in self.sources)).hexdigest()

    def default_interpreter(self) -> str:
        if self.name == "python3":
            return next((c for c in ("/usr/bin/python3", shutil.which("python3")) if c and Path(c).is_file()), "python3")
        raise SystemExit(f"{self.name}: no interpreter given; pass --language {self.name}=PATH")


def language(name: str, banner: str = "") -> Language:
    """The language ``name``; for a dialect, ``banner`` (its interpreter's version line) names the documented dialect whose rule families it draws."""
    comments = re.compile(tomllib.loads(_PROTOCOLS.read_text())["overlap"]["comments"].get(name, "(?!)"), re.S)
    if name == "lua51":  # stock Lua 5.1.5, template set v2: the families of programs.py (v1) then programs_v2.py, under their own names
        v2 = exam.family_set("v2")
        return Language(name, exam.INSTRUCTION, v2.templates, [Path(m.__file__) for _, m in v2.modules], comments, v2.marked)
    if name == "python3":
        question = "What does the following Python 3 code print?\n\n```python\n%s\n```"
        return Language(name, question, programs_python.TEMPLATES, [Path(programs_python.__file__)], comments)
    if name.startswith(DIALECT_PREFIX) and name != DIALECT_PREFIX:
        generate.register_dialect(name)
        question = f"The following Lua 5.1 code is run by the interpreter of the dialect {name}. What does it print?\n\n```lua\n%s\n```"
        return Language(name, question, programs_dialect.templates(name, banner), programs_dialect.sources(), comments)
    raise SystemExit(f"unknown language {name!r}: lua51, python3 or {DIALECT_PREFIX}<name>")


def banner_of(name: str, interpreter: str) -> str:
    """The first line ``interpreter`` prints for its version flag (empty when it prints none)."""
    shown = subprocess.run([str(resolve(interpreter)), *generate.LANGUAGES[name].banner], capture_output=True, text=True, check=False, env={})
    lines = (shown.stdout + shown.stderr).strip().splitlines()
    return lines[0] if lines else ""


def parse_languages(specs: list[str]) -> list[tuple[Language, str]]:
    """``NAME`` or ``NAME=INTERPRETER`` for each ``--language``, in order, each name once. A dialect's families follow its interpreter."""
    chosen: list[tuple[Language, str]] = []
    for spec in specs:
        name, _, path = spec.partition("=")
        if any(name == known.name for known, _ in chosen):
            raise SystemExit(f"--language {name} given twice")
        base = language(name)
        interpreter = path or base.default_interpreter()
        chosen.append((language(name, banner_of(name, interpreter)) if resolve(interpreter).is_file() else base, interpreter))
    return chosen


def resolve(interpreter: str) -> Path:
    """The binary ``interpreter`` names (a path, or a command found on ``PATH``) with symlinks resolved: the file that is pinned and run."""
    return Path(shutil.which(interpreter) or interpreter).resolve()


def pin(lang: Language, interpreter: str, expect_sha256: str | None = None) -> dict:
    """The interpreter's pin: its version banner and the sha256 of its binary (the file the path resolves to), recorded in the provenance."""
    resolved = resolve(interpreter)
    if not resolved.is_file():
        raise SystemExit(f"{lang.name}: interpreter {interpreter} is not a file")
    if lang.name == "lua51":
        exam.check_pinned(str(resolved))  # stock Lua is the one hard-wired pin
    digest = generate.sha256_file(resolved)
    if expect_sha256 and digest != expect_sha256:
        raise SystemExit(f"{lang.name}: {interpreter} has sha256 {digest}, expected {expect_sha256}")
    banner = banner_of(lang.name, str(resolved))
    if not banner:
        raise SystemExit(f"{lang.name}: {interpreter} prints no version banner")
    return {"banner": banner, "sha256": digest}


def select(seed: int, per_family: int, languages: list[Language], accept: Callable[[Language, str], tuple[str | None, str | None]],
           dropped: list[str] | None = None) -> tuple[list[dict], Counter]:
    """The exam's items, language by language and family by family in template order, each family's draws in order; a draw is kept when it is
    new to the exam (any language) and ``accept`` gives it a reference. Returns the items and a count of each reason a draw was not kept."""
    seen: set[str] = set()
    items: list[dict] = []
    rejected: Counter = Counter()
    for lang in languages:
        for family, template in lang.templates.items():
            kept = draws = 0
            for code in exam._stream(seed, family, template):
                draws += 1
                if draws > per_family * exam.MAX_DRAWS_PER_ITEM:
                    if dropped is None:
                        raise SystemExit(f"{family}: only {kept} distinct valid programs in {draws - 1} draws; the template needs more variety")
                    # A semantic exam drops a template that cannot fill its share with semantic references, whole.
                    items = [i for i in items if not (i["family"] == family and i["family_set"] == lang.name)]
                    dropped.append(f"{lang.name}:{family}")
                    break
                key = f"{lang.name}:{near_form(code, lang.comments)}"
                if key in seen:
                    rejected["duplicate"] += 1
                    continue
                seen.add(key)
                reference, why = accept(lang, code)
                if why is not None:
                    rejected[why.split(":", 1)[0]] += 1
                    continue
                item = {"family": family, "instruction": lang.question % code, "reference": reference, "family_set": lang.name}
                if lang.template_sets:
                    item["template_set"] = lang.template_sets(family)
                items.append(item)
                kept += 1
                if kept == per_family:
                    break
    return items, rejected


def draw(seed: int, per_family: int, names: list[str], banners: dict[str, str] | None = None) -> list[tuple[str, str]]:
    """The (family, program) draws an exam of this seed would consider first, without running them (``banners``: a dialect's interpreter banner)."""
    items, _ = select(seed, per_family, [language(n, (banners or {}).get(n, "")) for n in names], lambda lang, code: ("", None))
    return [(i["family"], generate.program_of(i, i["family_set"])) for i in items]


def _write_exam(out: Path, name: str, items: list[dict], provenance: dict, tasks_name: str) -> str:
    raw = "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items).encode()
    path = out / f"{name}.jsonl"
    exam._write_private(path, raw)
    digest = hashlib.sha256(raw).hexdigest()
    provenance = {**provenance, "name": name, "items": len(items), "families": len({i["family"] for i in items}), "exam_sha256": digest}
    exam._write_private(path.with_suffix(".provenance.json"), (json.dumps(provenance, indent=1, sort_keys=True) + "\n").encode())
    collection = out / f"predict-{tasks_name}"
    collection.mkdir(exist_ok=True, mode=0o700)
    exam._write_private(collection / "collection.toml", (
        "# An examination collection of a generated exam (python -m predict generate-exam): the examiner reads the\n"
        "# exam it names; it is not materialised as task folders.\n"
        f'schema = "materials.collection/1"\ngenerator = "predict"\ntasks = {len(items)}\n\n[inputs]\n'
        f"exam = {json.dumps(str(path.resolve()))}\nexam_sha256 = \"{digest}\"\n\n[admission]\nexam_items = {len(items)}\n").encode())
    return digest


def generate_multi(chosen: list[tuple[Language, str]], seed: int, out: Path, name: str, per_family: int = exam.DEFAULT_PER_FAMILY,
                   expect_sha256: dict[str, str] | None = None, semantic_only: bool = False) -> dict:
    """Draw, derive and write the combined exam ``name`` and each language's own exam into ``out`` (see the module doc). Returns the combined
    provenance, which holds no seed."""
    if per_family < 1:
        raise SystemExit("--per-family must be at least 1")
    if not chosen:
        raise SystemExit("no language given")
    pins = {lang.name: pin(lang, path, (expect_sha256 or {}).get(lang.name)) for lang, path in chosen}
    paths = {lang.name: str(resolve(path)) for lang, path in chosen}
    dropped: list[str] | None = [] if semantic_only else None

    def accept(lang: Language, code: str) -> tuple[str | None, str | None]:
        reference, why = exam.derive(paths[lang.name], code, lang.name)
        if reference is not None and semantic_only:
            not_semantic = semantic.why(reference)
            if not_semantic is not None:
                return None, not_semantic
        return reference, why

    items, rejected = select(seed, per_family, [lang for lang, _ in chosen], accept, dropped)
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    limits = {"memory_bytes": sandbox.MEMORY_BYTES, "cpu_seconds": sandbox.CPU_SECONDS, "wall_seconds": generate.RUN_TIMEOUT_SECONDS,
              "network": "no inet sockets (seccomp)", "environment": "empty", "directory": "empty"}
    common = {"seed": None, "per_family": per_family, "tier": None, "sealed": True, "limits": limits,
              "selection": "none by any model: per family, every distinct program the template draws, in draw order, that the pinned interpreter "
                           "runs deterministically with a bounded, address-free output, until the family holds its share"}
    generators = {}
    for lang, _ in chosen:
        mine = [i for i in items if i["family_set"] == lang.name]
        generators[lang.name] = {"version": GENERATOR_VERSION, "family_set": lang.name, "templates": len(lang.templates),
                                 "templates_sha256": lang.digest()}
        _write_exam(out, f"{name}-{lang.name}", mine, {
            **common, "language": lang.name, "interpreter": pins[lang.name], "generator": generators[lang.name],
            "source": f"the environment's own {lang.name} program generator (python -m predict generate-exam --language {lang.name}, version "
                      f"{GENERATOR_VERSION}), drawn with a seed only the examiner holds"}, f"{name}-{lang.name}")
    combined = [{**i, "language": i["family_set"]} for i in items]
    provenance = {**common, "language": MULTI_LANGUAGE, "interpreter": pins, "generator": {"version": GENERATOR_VERSION, "languages": generators},
                  "source": "the environment's own multi-language program generator (python -m predict generate-exam --language ..., version "
                            f"{GENERATOR_VERSION}), drawn with a seed only the examiner holds",
                  "draws_not_kept": dict(sorted(rejected.items()))}
    if semantic_only:
        provenance["semantic"] = {"thresholds": semantic.THRESHOLDS, "families_dropped": dropped,
                                  "rule": "references needing memorised digits or interpreter internals are not kept (predict.semantic)"}
    _write_exam(out, name, combined, provenance, name)
    return json.loads((out / f"{name}.provenance.json").read_text())
