# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for turning product documentation into verified practice tasks for AI
# agents for its clients. If your team needs expertise in document-grounded, executable task generation then you can
# procure our services by sending an email to info@swedishembedded.com.
"""``vim.manual.tasks``: a model's task proposals made into verified vim practice tasks, as a recipe stage.

The input is the product of an ``agent`` stage that read sections of the Vim manual: ``items.json`` and, per item,
an ``output.json`` of the shape ``{"tasks": [{title, instruction, files, commands, ideas}]}``. The product is the
collection of task manifests (``train/NAME.yaml``), which ``tasks.pin`` pins. ``environments/vim/manual_tasks.py`` decides what is admitted:
the expected files are what Vim leaves when the proposal's commands run, never what a model says they are.
The optional ``earlier`` input is the product of an earlier generation of this stage: its tasks are not made again."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import splinter_operator as op

# The environments are not an installed package: the operator runs from the repository, whose root holds them.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from environments.vim import manifests  # noqa: E402
from environments.vim import manual_tasks as manual  # noqa: E402

REPORT = "manual-tasks.json"


def candidates_of(views: list[Path]) -> tuple[list[manual.Candidate], list[manual.Refusal]]:
    """The candidates of every proposal of the given agent products, and the refusals of the malformed ones."""
    found, malformed = [], []
    for view in views:
        for item, proposal in op.answers(view):
            good, bad = manual.candidates(proposal, f"{view.name}/{item}")
            found += good
            malformed += [manual.Refusal(f"{item}: {r.title}", r.reason, r.proposal) for r in bad]
    return found, malformed


def earlier_fingerprints(view: Path) -> set[str]:
    """What an earlier generation's report recorded, so none of its tasks is made again."""
    report = (view / "files" if (view / "files").is_dir() else view) / REPORT
    return set(json.loads(report.read_text())["fingerprints"]) if report.is_file() else set()


def approvals(view: Path) -> set[str]:
    """The ids of the reviewed tasks the reviewer found consistent (verdict ``ok``)."""
    return {item for item, answer in op.answers(view) if answer.get("verdict") == "ok"}


def admitted_of(request: op.Request) -> tuple[list[manual.Admitted], list[manual.Refusal], list[manual.Refusal], int]:
    """The tasks Vim admits from the request's proposals (none an earlier generation made), the malformed proposals, the
    refusals, and how many candidates there were."""
    known = earlier_fingerprints(request.input("earlier")) if request.has("earlier") else set()
    found, malformed = candidates_of(request.inputs("proposals"))
    admitted, refused = manual.admit(found, known)
    return admitted, malformed, refused, len(found)


def refusals(request: op.Request) -> None:
    _, malformed, refused, _ = admitted_of(request)
    made = manual.repair_items(malformed + refused)
    if not made:
        raise op.Rejected("nothing to repair")
    op.write_items(request.out, made)


def review(request: op.Request) -> None:
    admitted, _, _, _ = admitted_of(request)
    made = manual.review_fanout(admitted)
    if not made:
        raise op.Rejected("nothing to review")
    op.write_items(request.out, made)


def fixes(request: op.Request) -> None:
    admitted, _, _, _ = admitted_of(request)
    made = manual.fix_items(admitted, dict(op.answers(request.inputs("reviews")[0])))
    if not made:
        raise op.Rejected("nothing to fix")
    op.write_items(request.out, made)


def tasks(request: op.Request) -> None:
    """The verified tasks, as the task manifests a ``tasks.pin`` stage pins (practice, never an exam), and a report."""
    admitted, malformed, refused, candidates = admitted_of(request)
    if request.has("reviews"):
        approved = set().union(*(approvals(view) for view in request.inputs("reviews")))
        refused += [manual.Refusal(a.candidate.title, "the review found the result does not match the request", {})
                    for a in admitted if not manual.approved(a, approved)]
        admitted = [a for a in admitted if manual.approved(a, approved)]
    limit = request.params.get("max_tasks")
    if limit:
        admitted = admitted[:limit]
    if not admitted:
        raise op.Rejected(f"no task admitted from {candidates} candidates; refused: {refused[:5]}")
    manifests.write_tasks(admitted, request.out)
    op.write_json(request.out / REPORT, {
        "schema": "materials.vim-manual-tasks/1",
        "candidates": candidates, "admitted": len(admitted), "malformed": len(malformed), "refused": len(refused),
        "tiers": {str(t): sum(1 for a in admitted if manual.tier(a.steps) == t) for t in range(1, 7)},
        "refusals": [{"title": r.title, "reason": r.reason} for r in sorted(malformed + refused, key=lambda r: (r.title, r.reason))],
        "fingerprints": sorted({manual.fingerprint("commands", [" ".join(x.split()) for x in a.candidate.commands]) for a in admitted}),
    })


if __name__ == "__main__":
    op.run({"tasks": tasks, "refusals": refusals, "review": review, "fixes": fixes})
