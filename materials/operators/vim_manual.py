# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
#
# Swedish Embedded AB implements solutions for turning product documentation into verified practice tasks for AI
# agents for its clients. If your team needs expertise in document-grounded, executable task generation then you can
# procure our services by sending an email to info@swedishembedded.com.
"""``vim.manual.tasks``: a model's task proposals made into verified vim practice tasks, as a recipe stage.

The input is the product of an ``agent`` stage that read sections of the Vim manual: ``items.json`` and, per item,
an ``output.json`` of the shape ``{"tasks": [{title, instruction, files, commands, ideas}]}``. The product is the
dataset of Harbor tasks (``train/``), which ``tasks.pin`` pins. ``environments/vim/manual_tasks.py`` decides what is admitted:
the expected files are what Vim leaves when the proposal's commands run, never what a model says they are.
The optional ``earlier`` input is the product of an earlier generation of this stage: its tasks are not made again."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator
from pathlib import Path

# The environments are not an installed package: the operator runs from the repository, whose root holds them.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from environments.vim import harbor_task  # noqa: E402
from environments.vim import manual_tasks as manual  # noqa: E402

REQUEST_SCHEMA = "splinter.operator-request/1"
REJECTED = 3
REPORT = "manual-tasks.json"


def proposals(root: Path) -> list[tuple[str, dict]]:
    """Each answered item of an agent product as (item id, its output)."""
    root = root / "files" if (root / "files").is_dir() else root
    index = json.loads((root / "items.json").read_text())
    found = []
    for item in index["items"]:
        output = root / item["path"] / "output.json"
        if output.is_file():
            found.append((item["id"], json.loads(output.read_text())))
    return found


def earlier_fingerprints(root: Path) -> set[str]:
    """What an earlier generation's report recorded, so none of its tasks is made again."""
    report = (root / "files" if (root / "files").is_dir() else root) / REPORT
    return set(json.loads(report.read_text())["fingerprints"]) if report.is_file() else set()


def approvals(root: Path) -> set[str]:
    """The ids of the reviewed tasks the reviewer found consistent (verdict ``ok``)."""
    return {item for item, answer in proposals(root) if answer.get("verdict") == "ok"}


def trials(roots: list[Path]) -> Iterator[tuple[Path, dict]]:
    """Every trial of the given attempt products (``trials.jsonl``, one per slot) with the directory its paths, such as
    its trace's, are relative to."""
    for root in roots:
        found = (root / "files" if (root / "files").is_dir() else root) / "trials.jsonl"
        if not found.is_file():
            found = root / "trials.jsonl"
        for line in found.read_text().splitlines():
            yield found.parent, json.loads(line)


def passed(row: dict) -> bool:
    return bool((row.get("grade") or {}).get("passed"))


def verdicts(root: Path) -> dict[str, dict]:
    """The reviewer's answer for each reviewed task, by task name."""
    return dict(proposals(root))


def write_fixes(out: Path, admitted: list[manual.Admitted], reviewed: dict[str, dict]) -> int:
    """The tasks the reviewer did not find consistent, as the items of a repair fan-out: the proposal as written and what
    the reviewer found (for each step that failed), with the files before and after so that the author sees the difference."""
    items = []
    for a in sorted(admitted, key=lambda a: a.name):
        found = []
        for item, shown in manual.review_items(a).items():
            answer = reviewed.get(item)
            if answer is not None and answer.get("verdict") == "ok":
                continue
            if answer is None:
                answer = {"verdict": "not reviewed", "why": "no answer"}
            where = f"step {item.rsplit('.', 1)[1]}" if a.states else "the result"
            files = "".join(f"\n{name}:\n{text}" for name, text in shown["after"].items())
            found.append(f"The review found {where} does not match its requirement ({answer['verdict']}): {answer['why']}\n"
                         f"The files after it:\n{files}\n")
        if not found:
            continue
        (out / a.name).mkdir(parents=True, exist_ok=True)
        (out / a.name / "proposal.json").write_text(json.dumps(manual.proposal_of(a.candidate), indent=1, sort_keys=True) + "\n")
        (out / a.name / "problem.txt").write_text("\n".join(found))
        items.append({"id": a.name, "path": a.name})
    (out / "items.json").write_text(json.dumps({"schema": "splinter.items/1", "items": items, "rejected": []}, indent=1) + "\n")
    return 0 if items else REJECTED


def write_review(out: Path, admitted: list[manual.Admitted]) -> int:
    """The items a reviewer is shown: one per admitted task, or per step of a task written as steps."""
    items = []
    for a in sorted(admitted, key=lambda a: a.name):
        for item, shown in manual.review_items(a).items():
            (out / item).mkdir(parents=True, exist_ok=True)
            (out / item / "review.json").write_text(json.dumps(shown, indent=1, sort_keys=True) + "\n")
            items.append({"id": item, "path": item})
    items.sort(key=lambda item: item["id"])
    (out / "items.json").write_text(json.dumps({"schema": "splinter.items/1", "items": items, "rejected": []}, indent=1) + "\n")
    return 0 if items else REJECTED


def write_refusals(out: Path, refusals: list[manual.Refusal]) -> int:
    """The refused proposals a model can repair, as the items of a fan-out: each holds the proposal and Vim's reason.
    A proposal that only repeats an admitted task is not repairable and is left out."""
    items = []
    for r in sorted(refusals, key=lambda r: (r.title, r.reason)):
        if not r.proposal or "exists" in r.reason:
            continue
        name = manual.fingerprint("repair", [r.title, r.reason, json.dumps(r.proposal, sort_keys=True)])[:16]
        (out / name).mkdir(parents=True, exist_ok=True)
        (out / name / "proposal.json").write_text(json.dumps(r.proposal, indent=1, sort_keys=True) + "\n")
        (out / name / "problem.txt").write_text(r.reason + "\n")
        items.append({"id": name, "path": name})
    items.sort(key=lambda item: item["id"])  # the index is in id order
    (out / "items.json").write_text(json.dumps({"schema": "splinter.items/1", "items": items, "rejected": []}, indent=1) + "\n")
    return 0 if items else REJECTED


def write_compiled(admitted: list[manual.Admitted], repository: Path, out: Path) -> None:
    """The tasks as the dataset of Harbor tasks a ``tasks.pin`` stage pins, every one on the train side (a generated task is
    practice, never an exam)."""
    harbor_task.write_tasks(admitted, out, repository / "environments" / "vim")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="materials.operators.vim_manual")
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--mode", choices=("tasks", "refusals", "review", "fixes"), default="tasks")
    args = parser.parse_args(argv)
    request = json.loads(args.request.read_text())
    if request.get("schema") != REQUEST_SCHEMA:
        print(f"not a {REQUEST_SCHEMA} request", file=sys.stderr)
        return 2
    out, repository = Path(request["out"]), Path(request["repository"])
    known = earlier_fingerprints(Path(request["inputs"]["earlier"][0])) if request["inputs"].get("earlier") else set()
    before = set(known)
    found, malformed = [], []
    for root in request["inputs"]["proposals"]:
        for item, proposal in proposals(Path(root)):
            good, bad = manual.candidates(proposal, f"{Path(root).name}/{item}")
            found += good
            malformed += [manual.Refusal(f"{item}: {r.title}", r.reason, r.proposal) for r in bad]
    admitted, refused = manual.admit(found, known)
    if args.mode == "refusals":
        return write_refusals(out, malformed + refused)
    if args.mode == "review":
        return write_review(out, admitted)
    if args.mode == "fixes":
        return write_fixes(out, admitted, verdicts(Path(request["inputs"]["reviews"][0])))
    if request["inputs"].get("reviews"):
        approved = set().union(*(approvals(Path(root)) for root in request["inputs"]["reviews"]))
        unapproved = [a for a in admitted if not manual.approved(a, approved)]
        refused += [manual.Refusal(a.candidate.title, "the review found the result does not match the request", {}) for a in unapproved]
        admitted = [a for a in admitted if manual.approved(a, approved)]
    limit = request.get("parameters", {}).get("max_tasks")
    if limit:
        admitted = admitted[:limit]
    if not admitted:
        print(f"no task admitted from {len(found)} candidates; refused: {refused[:5]}")
        return REJECTED
    write_compiled(admitted, repository, out)
    report = {
        "schema": "materials.vim-manual-tasks/1",
        "candidates": len(found), "admitted": len(admitted), "malformed": len(malformed), "refused": len(refused),
        "tiers": {str(t): sum(1 for a in admitted if manual.tier(a.steps) == t) for t in range(1, 7)},
        "refusals": [{"title": r.title, "reason": r.reason} for r in sorted(malformed + refused, key=lambda r: (r.title, r.reason))],
        "fingerprints": sorted(known - before | {manual.fingerprint("commands", [" ".join(x.split()) for x in a.candidate.commands]) for a in admitted}),
    }
    (out / REPORT).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
