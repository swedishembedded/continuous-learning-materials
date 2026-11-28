# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring whether a language model can reason about what code does,
# deterministically and without a judge, for its clients. If your team needs expertise in program-output prediction
# exams then you can procure our services by sending an email to info@swedishembedded.com.
"""The exam of the predict environment: a frozen set of programs and their outputs, and what checks it.

An exam is a JSONL file, one item per line,

    {"family": "math.frexp", "instruction": "What does the following Lua code print? ...```lua ... ```", "reference": "-0.5\\t2"}

and a sidecar ``<name>.provenance.json`` that says where it came from (``source``, ``selection``), its ``language``
(``lua51``, ``python3`` or a Lua 5.1 dialect), its ``seed`` (null for a sealed exam), the interpreter that derives its references
(``interpreter.banner``, optionally ``interpreter.sha256`` of the binary), an optional holdout ``tier`` and ``sealed`` (the exam is
exam material drawn from a private seed). The items are fixed by the file and its digest; one item asks one program closed-book (the
program is in the instruction; the model predicts, it does not run), the item's family is the unit a verdict clusters by, and the
check is the whitespace-normalised exact match of ``oracle/score.py``.

``verify-exam`` re-derives every reference: the program is extracted (exactly one fenced block of the language) and run, twice, by the
pinned interpreter; its exit status must be 0 and its output, normalised, must equal the exam's reference both times. An item whose
reference cannot be re-derived (wrong, nondeterministic, crashing, empty) is not an item of the exam this environment can stand behind."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from materials.hashing import sha256_file

from . import sandbox

RUN_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class Language:
    fence: str  # the fenced block that holds the program
    run: tuple[str, ...]  # arguments after the interpreter that run a program read from standard input
    banner: tuple[str, ...]  # arguments after the interpreter that print its version


LANGUAGES = {"lua51": Language("lua", ("-",), ("-v",)), "python3": Language("python", ("-I", "-"), ("--version",))}


def register_dialect(name: str) -> None:
    """Make ``name`` (a counterfactual Lua 5.1 dialect: ``lua51-dialect-a``) a language of exams: it runs and is fenced like Lua 5.1."""
    LANGUAGES.setdefault(name, LANGUAGES["lua51"])


for _dialect in ("lua51-dialect-a", "lua51-dialect-b"):
    register_dialect(_dialect)


def load_exam(path: Path) -> list[dict]:
    """The items of an exam file; the sidecar is read by ``load_provenance``."""
    items = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for number, item in enumerate(items):
        if not {"family", "instruction", "reference"} <= set(item) <= {"family", "instruction", "reference", "family_set", "template_set"} or not all(
                isinstance(v, str) for v in item.values()):
            raise SystemExit(f"{path}: item {number} must hold the strings family, instruction and reference, and may hold family_set and template_set")
    return items


def load_provenance(exam: Path) -> dict:
    sidecar = exam.with_suffix(".provenance.json")
    try:
        provenance = json.loads(sidecar.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"{sidecar}: an exam needs its provenance file ({exc})") from None
    for key in ("name", "language", "seed", "source", "selection", "interpreter"):
        if key not in provenance:
            raise SystemExit(f"{sidecar}: missing {key}")
    if provenance["language"] not in LANGUAGES:
        raise SystemExit(f"{sidecar}: language must be one of {', '.join(LANGUAGES)}")
    if provenance.get("tier") not in (None, "a", "b", "c"):
        raise SystemExit(f"{sidecar}: tier must be a, b, c or absent")
    if not isinstance(provenance.get("sealed", False), bool):
        raise SystemExit(f"{sidecar}: sealed must be true or false")
    return provenance


def program_of(item: dict, language: str) -> str:
    blocks = re.findall(rf"```{LANGUAGES[language].fence}\n(.*?)```", item["instruction"], re.S)
    if len(blocks) != 1:
        raise SystemExit(f"{item['family']}: the instruction must hold exactly one {language} program, found {len(blocks)}")
    return blocks[0]


def normalise(text: str) -> list[str]:
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def _run(interpreter: str, language: str, code: str) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory(prefix="predict-") as scratch:  # an empty directory, no environment: nothing for the program to read
        return sandbox.run([interpreter, *LANGUAGES[language].run], code, scratch, RUN_TIMEOUT_SECONDS)  # memory, CPU and network limits


def check_interpreter(interpreter: str, provenance: dict) -> None:
    """The interpreter that derives the references must be the one the exam pins: its version banner, and its binary's
    sha256 when the exam pins one."""
    language = LANGUAGES[provenance["language"]]
    shown = subprocess.run([interpreter, *language.banner], capture_output=True, text=True, check=False, env={})
    banner = (shown.stdout + shown.stderr).strip()
    pinned = provenance["interpreter"]
    if not banner.startswith(pinned["banner"]):
        raise SystemExit(f"{interpreter} is not the pinned interpreter: reports {banner!r}, the exam pins {pinned['banner']!r}")
    if "sha256" in pinned and sha256_file(Path(interpreter).resolve()) != pinned["sha256"]:
        raise SystemExit(f"{interpreter} does not match the pinned sha256 {pinned['sha256']}")


def rederive(item: dict, number: int, language: str, interpreter: str) -> str | None:
    """Why ``item``'s reference cannot be re-derived by the interpreter (None when it can)."""
    name = f"{item['family']} item {number}"
    code = program_of(item, language)
    outputs = []
    for _ in range(2):  # a program whose output varies between two runs has no reference
        try:
            done = _run(interpreter, language, code)
        except subprocess.TimeoutExpired:
            return f"{name}: the program did not finish in {RUN_TIMEOUT_SECONDS:.0f}s"
        if done.returncode != 0:
            return f"{name}: the program exits {done.returncode}: {done.stderr.strip()[:120]}"
        outputs.append(normalise(done.stdout))
    if outputs[0] != outputs[1]:
        return f"{name}: the program's output differs between two runs"
    if not normalise(item["reference"]):
        return f"{name}: an empty expected output cannot be told from no answer"
    if outputs[0] != normalise(item["reference"]):
        return f"{name}: the interpreter's output differs from the exam's reference ({item['reference'][:60]!r})"
    return None


def verify_exam(exam_path: Path, interpreter: str) -> list[str]:
    """The problems of an exam file: its provenance, its digest, its items, and every reference re-derived by ``interpreter`` (empty: sound)."""
    provenance = load_provenance(exam_path)
    check_interpreter(interpreter, provenance)
    if provenance.get("exam_sha256") not in (None, sha256_file(exam_path)):
        raise SystemExit(f"{exam_path} is not the frozen exam its provenance describes (sha256 differs)")
    items = load_exam(exam_path)
    if provenance.get("items") not in (None, len(items)):
        raise SystemExit(f"{exam_path}: the provenance counts {provenance['items']} items, the file has {len(items)}")
    problems = (rederive(item, number, provenance["language"], interpreter) for number, item in enumerate(items))
    return [p for p in problems if p]


def main(argv: list[str]) -> int:
    if argv[:1] == ["generate-exam"]:  # the exam generator (exam.py)
        from .exam import main as generate_exam

        return generate_exam(argv[1:])
    parser = argparse.ArgumentParser(prog="predict", description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["verify-exam"], help="verify-exam: re-derive every reference of an exam; generate-exam: draw a fresh exam (exam.py)")
    parser.add_argument("--exam", required=True, type=Path)
    parser.add_argument("--interpreter", required=True, help="the interpreter the exam pins (every reference is re-derived with it)")
    args = parser.parse_args(argv)
    problems = verify_exam(args.exam, args.interpreter)
    for problem in problems[:20]:
        print(problem, file=sys.stderr)
    print(f"{len(problems)} reference(s) cannot be re-derived" if problems else "every reference re-derives")
    return 1 if problems else 0
