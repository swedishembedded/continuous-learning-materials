# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for measuring and teaching whether a language model can reason about what code
# does for its clients. If your team needs expertise in program-output prediction tasks then you can procure our services by
# sending an email to info@swedishembedded.com.
"""``predict.tasks``: Lua programs whose output the agent predicts, as Splinter task manifests.

The environment's own generator (``environments/predict/predict/exam.py``) draws programs family by family from ``seed``; the
interpreter derives each one's output (twice, in an empty directory, deterministic, no object address). Each program becomes a
task under ``SPLIT/``: the program is in the instruction and in ``program.lua``, the agent writes what it prints into
``answer.txt``, and the task's check compares the two after the environment's whitespace normalisation (each line's runs of
whitespace collapsed and stripped, blank lines dropped), as the examiner does. The image has no Lua: the agent predicts, it
cannot run. A program whose near form (comments and whitespace removed) is in an ``exclude`` product is not drawn, so an
exam never holds a practice program."""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

import splinter_operator as op

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "environments" / "predict"))

from predict import exam, generate  # noqa: E402

ENVIRONMENT = "environments/predict/environment.yaml"
ASK = "\n\nWrite exactly what it prints into `answer.txt`, without running it."
# The check: both texts normalised as the examiner does, then compared.
CHECK = r"""#!/bin/sh
logs="${SPLINTER_LOGS:-/logs}/verifier"
mkdir -p "$logs"
normal() { sed -e 's/[[:space:]][[:space:]]*/ /g' -e 's/^ //' -e 's/ $//' "$1" | grep -v '^$'; }
answer="${SPLINTER_WORKSPACE:-/workspace/repo}/answer.txt"
if [ -f "$answer" ] && [ "$(normal "$answer")" = "$(normal reference.txt)" ]; then echo 1 > "$logs/reward.txt"; else echo 0 > "$logs/reward.txt"; fi
"""


def near(program: str) -> str:
    return "".join(program.split())


def excluded(views: list[Path]) -> set[str]:
    """The near forms of the programs of the task manifests in ``views``."""
    found = set()
    for view in views:
        for manifest in view.rglob("*.yaml"):
            task = json.loads(manifest.read_text())
            program = task.get("initial", {}).get("files", {}).get("program.lua")
            if program is not None:
                found.add(near(program))
    return found


def manifest(family: str, program: str, output: str) -> dict:
    reference = output + "\n"
    encoded = base64.b64encode(reference.encode()).decode()
    return {
        "schema": "splinter.task/v1", "environment": ENVIRONMENT,
        "instruction": exam.INSTRUCTION % program + ASK,
        "initial": {"files": {"program.lua": program}},
        "verify": {"command": {"run": "sh check.sh", "files": {"check.sh": CHECK, "reference.txt": reference}}},
        "solution": {"script": f"printf '%s' '{encoded}' | base64 -d > answer.txt"},
        "family": family, "metadata": {"language": "lua51"},
    }


def tasks(request: op.Request) -> None:
    p = request.params
    interpreter, split = p.get("interpreter", "lua5.1"), p.get("split", "train")
    avoid = excluded(request.inputs("exclude"))

    def accept(code: str):
        if near(code) in avoid:
            return None, "excluded: the program is in an excluded product"
        return exam.derive(interpreter, code)

    items, _ = exam.select(p["seed"], p.get("per_family", 1), accept, p.get("families", "v1"))
    if p.get("limit"):
        items = items[: p["limit"]]
    if not items:
        raise op.Rejected("the generator drew no program the interpreter gave an output for")
    for item in items:
        program = generate.program_of(item, "lua51")
        name = item["family"].replace(".", "-") + "-" + hashlib.sha256(program.encode()).hexdigest()[:12]
        op.write_json(request.out / split / f"{name}.yaml", manifest(item["family"], program, item["reference"]))


if __name__ == "__main__":
    op.run(tasks)
