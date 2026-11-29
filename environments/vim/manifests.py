# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for turning product documentation into verified practice tasks for AI
# agents for its clients. If your team needs expertise in document-grounded, executable task generation then you can
# procure our services by sending an email to info@swedishembedded.com.
"""Admitted vim tasks written as Splinter task manifests.

An admitted task (``manual_tasks.Admitted``) becomes one file ``<out>/train/<name>.yaml`` (``splinter.task/v1``,
written as JSON, which is YAML too, so every byte of a file is kept): the instruction, the start files, the files Vim
left as the expected result, the reference solution and the task's metadata, in the environment
``environments/vim/environment.yaml``. Splinter compiles it into the task a worker runs (the image with the vim tool,
the workspace, the verifier that passes exactly the expected files). Every generated task is practice: it is written
under ``train/``, never ``eval/``. Writing the same tasks again gives the same bytes.
"""

from __future__ import annotations

import json
from pathlib import Path

from environments.vim import manual_tasks as manual

SIDE = "train"
SCHEMA = "splinter.task/v1"
ENVIRONMENT = "environments/vim/environment.yaml"


def instruction(a: manual.Admitted) -> str:
    files = "\n\n".join(f"`{n}`\n\n```text\n{t.rstrip(chr(10))}\n```" for n, t in a.candidate.files.items())
    return a.candidate.instruction + "\n\n## Starting point\n\n" + files + "\n"


def manifest(a: manual.Admitted) -> dict:
    """The task's manifest: ``family`` is the unit a split and a report cluster by; the tier is its difficulty."""
    c = a.candidate
    metadata = {"suite": "vim", "dimension": f"vim.{a.name}", "category": a.kind, "difficulty": manual.tier(a.steps),
                "steps": a.steps, "environment": "vim", "ideas": list(c.ideas), "source": c.source}
    # Where a relabelled task came from (source task, attempt, policy model); tasks made any other way carry none.
    if "provenance" in a.origin:
        metadata["provenance"] = dict(sorted(a.origin["provenance"].items()))
    return {"schema": SCHEMA, "name": f"swedishembedded/vim-{a.name}", "environment": ENVIRONMENT,
            "instruction": instruction(a), "initial": {"files": dict(c.files)}, "expected": {"files": dict(a.expected)},
            "solution": {"script": manual.solve_sh(a.reference, replayed=bool(a.calls))}, "family": a.kind,
            "metadata": metadata}


def write_tasks(admitted: list[manual.Admitted], out: Path) -> list[str]:
    """Write every task into ``out/train/<name>.yaml`` (replacing one of the same name); return the names."""
    (out / SIDE).mkdir(parents=True, exist_ok=True)
    for a in admitted:
        text = json.dumps(manifest(a), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        (out / SIDE / f"{a.name}.yaml").write_text(text, encoding="utf-8")
    return [a.name for a in admitted]
