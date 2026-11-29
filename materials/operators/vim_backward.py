# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for turning product documentation into verified practice tasks for AI
# agents for its clients. If your team needs expertise in document-grounded, executable task generation then you can
# procure our services by sending an email to info@swedishembedded.com.
"""``vim.backward.*``: vim tasks made outcome first, as recipe stages (``environments/vim/backward_tasks.py``).

Three modes, one per stage of ``recipes/vim-manual/workflows/backward.yaml``:

``reproduce``
    ``proposals`` (agent products of ``{"tasks": [{title, goal, files, target, changes, ideas}]}``) become reproduce
    tasks, compiled for ``tasks.pin``: the target shown in full, graded byte for byte. Report ``backward-reproduce.json``.
``describe``
    the same ``proposals`` and the ``attempts`` products of the reproduce tasks become the items of a fan-out in which a
    model writes the request: each reproduce task some attempt solved, with the shortest passing solution Vim
    reproduces (``describe.json``); the others are listed as rejected with the reason.
``tasks``
    the ``items`` of ``describe`` and the ``descriptions`` (the agent product answering them) become the final tasks,
    compiled for ``tasks.pin``: the request over the start files, the target as the expected files, the replayed
    solution as the reference. Report ``backward-tasks.json``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import splinter_operator as op

# The environments are not an installed package: the operator runs from the repository, whose root holds them.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from environments.vim import backward_tasks as backward  # noqa: E402
from environments.vim import manifests  # noqa: E402
from environments.vim import manual_tasks as manual  # noqa: E402


def reproduce_tasks(views: list[Path]) -> tuple[list[manual.Admitted], list[backward.Refusal], int]:
    """The reproduce tasks of the proposals, the refusals and how many outcomes were proposed."""
    found, malformed = [], []
    for view in views:
        for item, proposal in op.answers(view):
            good, bad = backward.outcomes(proposal, f"{view.name}/{item}")
            found += good
            malformed += [backward.Refusal(f"{item}: {r.title}", r.reason, r.proposal) for r in bad]
    admitted, refused = backward.reproduce(found)
    return admitted, malformed + refused, len(found) + len(malformed)


def write_tasks(out: Path, mode: str, admitted: list[manual.Admitted], refused: list[backward.Refusal], report: dict) -> None:
    if not admitted:
        raise op.Rejected(f"no task admitted; refused: {[(r.title, r.reason) for r in refused[:5]]}")
    manifests.write_tasks(admitted, out)
    report["refusals"] = [{"title": r.title, "reason": r.reason} for r in sorted(refused, key=lambda r: (r.title, r.reason))]
    op.write_json(out / f"backward-{mode}.json", {"schema": "materials.vim-backward/1", **report})


def reproduce(request: op.Request) -> None:
    admitted, refused, proposed = reproduce_tasks(request.inputs("proposals"))
    write_tasks(request.out, "reproduce", admitted, refused,
                {"mode": "reproduce", "proposed": proposed, "admitted": len(admitted), "refused": len(refused)})


def describe(request: op.Request) -> None:
    admitted, _, _ = reproduce_tasks(request.inputs("proposals"))
    made, rejected = backward.describe_items(admitted, op.trials(request.inputs("attempts")))
    if not made:
        raise op.Rejected("no reproduce task was solved by a solution Vim reproduces")
    op.write_items(request.out, made, rejected)


def tasks(request: op.Request) -> None:
    described = [(item, json.loads((path / backward.ITEM).read_text())) for item, path in op.items(request.input("items"))]
    admitted, refused = backward.final_tasks(described, dict(op.answers(request.input("descriptions"))))
    write_tasks(request.out, "tasks", admitted, refused, {"mode": "tasks", "admitted": len(admitted), "refused": len(refused)})


if __name__ == "__main__":
    op.run({"reproduce": reproduce, "describe": describe, "tasks": tasks})
