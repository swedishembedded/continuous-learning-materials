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

import argparse
import json
import sys
from pathlib import Path

# The environments are not an installed package: the operator runs from the repository, whose root holds them.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from materials.operators.vim_manual import (  # noqa: E402
    REJECTED,
    REQUEST_SCHEMA,
    passed,
    proposals,
    trials,
    write_compiled,
)
from environments.vim import backward_tasks as backward  # noqa: E402
from environments.vim import manual_tasks as manual  # noqa: E402

ITEM = "describe.json"


def _items(out: Path, items: list[dict], rejected: list[dict]) -> None:
    index = {"schema": "splinter.items/1", "items": sorted(items, key=lambda i: i["id"]),
             "rejected": sorted(rejected, key=lambda r: r["id"])}
    (out / "items.json").write_text(json.dumps(index, indent=1) + "\n")


def reproduce_tasks(roots: list[Path]) -> tuple[list[manual.Admitted], list[backward.Refusal], int]:
    """The reproduce tasks of the proposals, the refusals and how many outcomes were proposed."""
    found, malformed = [], []
    for root in roots:
        for item, proposal in proposals(root):
            good, bad = backward.outcomes(proposal, f"{root.name}/{item}")
            found += good
            malformed += [backward.Refusal(f"{item}: {r.title}", r.reason, r.proposal) for r in bad]
    admitted, refused = backward.reproduce(found)
    return admitted, malformed + refused, len(found) + len(malformed)


def passed_calls(roots: list[Path]) -> tuple[dict[str, list[list[backward.Call]]], set[str]]:
    """The vim server calls that changed a file of every passed attempt, by task name, read from its trajectory; and the names
    of the tasks some attempt passed (a passed attempt without a readable trajectory still counts as solved)."""
    paths: dict[str, list[list[backward.Call]]] = {}
    solved: set[str] = set()
    for base, row in trials(roots):
        if not passed(row):
            continue
        name = row["task"].split("/")[-1]
        solved.add(name)
        trace = (row.get("trace") or {}).get("path")
        found = next((p for p in (base / trace, base.parent / trace) if p.is_file()), None) if trace else None
        if found is not None:
            paths.setdefault(name, []).append(backward.tool_calls(json.loads(found.read_text()), changed_only=True))
    return paths, solved


def write_describe(out: Path, admitted: list[manual.Admitted], attempts: list[Path]) -> int:
    """The solved reproduce tasks as the items of a fan-out for the writer of the request: each with the shortest
    solution among its passed attempts (by the calls that changed a file) that Vim reproduces. A task no attempt solved,
    or whose every passing solution Vim does not reproduce or that typed the target again, is listed as rejected with
    the reason."""
    paths, solved = passed_calls(attempts)
    items, rejected = [], []
    for a in sorted(admitted, key=lambda a: a.name):
        best, reasons = None, []
        for calls in sorted(paths.get(a.name, []), key=lambda calls: backward.size(tuple(calls))):
            try:  # the shortest that Vim reproduces; replaying the longer ones would cost Vim's time for nothing
                best = backward.solution(a.candidate.files, a.expected, calls)
                break
            except backward.Rejected as why:
                reasons.append(str(why))
        if best is None:
            reason = reasons[0] if reasons else ("no passed attempt has a readable trajectory" if a.name in solved
                                                 else "no attempt reproduced the target")
            rejected.append({"id": a.name, "reason": reason})
            continue
        (out / a.name).mkdir(parents=True, exist_ok=True)
        (out / a.name / ITEM).write_text(json.dumps(backward.describe_item(a, best), indent=1, sort_keys=True) + "\n")
        items.append({"id": a.name, "path": a.name})
    _items(out, items, rejected)
    return 0 if items else REJECTED


def final_tasks(items: Path, descriptions: Path) -> tuple[list[manual.Admitted], list[backward.Refusal]]:
    """The final tasks of the described items whose written request passes, and the refusals of the others."""
    root = items / "files" if (items / "files").is_dir() else items
    answers = dict(proposals(descriptions))
    known: set[str] = set()
    admitted, refused = [], []
    for entry in json.loads((root / "items.json").read_text())["items"]:
        item = json.loads((root / entry["path"] / ITEM).read_text())
        answer = answers.get(entry["id"])
        try:
            if answer is None:
                raise backward.Rejected("no request was written")
            admitted.append(backward.final_task(item, answer, known))
        except backward.Rejected as why:
            refused.append(backward.Refusal(entry["id"], str(why), {}))
    return admitted, refused


def _report(out: Path, name: str, report: dict, refused: list[backward.Refusal]) -> None:
    report["refusals"] = [{"title": r.title, "reason": r.reason} for r in sorted(refused, key=lambda r: (r.title, r.reason))]
    (out / name).write_text(json.dumps({"schema": "materials.vim-backward/1", **report}, indent=1, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="materials.operators.vim_backward")
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--mode", choices=("reproduce", "describe", "tasks"), required=True)
    args = parser.parse_args(argv)
    request = json.loads(args.request.read_text())
    if request.get("schema") != REQUEST_SCHEMA:
        print(f"not a {REQUEST_SCHEMA} request", file=sys.stderr)
        return 2
    out, repository, inputs = Path(request["out"]), Path(request["repository"]), request["inputs"]
    if args.mode == "tasks":
        admitted, refused = final_tasks(Path(inputs["items"][0]), Path(inputs["descriptions"][0]))
        report = {"mode": "tasks", "admitted": len(admitted), "refused": len(refused)}
    else:
        admitted, refused, proposed = reproduce_tasks([Path(r) for r in inputs["proposals"]])
        if args.mode == "describe":
            return write_describe(out, admitted, [Path(r) for r in inputs["attempts"]])
        report = {"mode": "reproduce", "proposed": proposed, "admitted": len(admitted), "refused": len(refused)}
    if not admitted:
        print(f"no task admitted; refused: {[(r.title, r.reason) for r in refused[:5]]}")
        return REJECTED
    write_compiled(admitted, repository, out)
    _report(out, f"backward-{args.mode}.json", report, refused)
    return 0


if __name__ == "__main__":
    sys.exit(main())
