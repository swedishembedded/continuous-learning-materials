# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Proposals become tasks only through Vim: the expected files are what the reference leaves, and what is not a task is refused."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from environments.vim import harbor_task, manual_tasks as manual  # noqa: E402

VIM_ENVIRONMENT = Path(__file__).resolve().parents[1]

REQUEST = "The inventory file lists items one per line. Remove the line for the broken lamp and put the items in alphabetical order."


def proposal(**over) -> dict:
    task = {
        "title": "tidy inventory", "instruction": REQUEST, "ideas": ["dd", ":sort"],
        "files": {"inv.txt": "pear\nbroken lamp\napple\n"},
        "commands": ["args inv.txt", "g/broken lamp/d", "%sort"],
    }
    task.update(over)
    return {"tasks": [task]}


def admitted(**over):
    good, bad = manual.candidates(proposal(**over), "s1")
    assert not bad, bad
    return manual.admit(good)


def test_the_expected_files_are_what_vim_leaves():
    ok, refused = admitted()
    assert not refused
    assert ok[0].expected == {"inv.txt": "apple\npear\n"}
    assert ok[0].steps == 2 and manual.tier(ok[0].steps) == 1


def test_a_reference_that_changes_nothing_is_not_a_task():
    _, refused = admitted(commands=["args inv.txt", "%sort", "%sort"], files={"inv.txt": "a\nb\n"})
    assert "changes nothing" in refused[0][1]


def test_an_error_message_from_vim_refuses_the_proposal():
    ok, refused = admitted(commands=["args inv.txt", "s/zzz/y/", "%sort"])
    assert not ok and refused[0][0] == "tidy inventory"  # Vim exits non-zero on a failed command or prints an E-message


def test_the_request_may_not_contain_a_reference_command():
    _, refused = admitted(instruction=REQUEST + " Use g/broken lamp/d for it.")
    assert "own commands" in refused[0][1]


@pytest.mark.parametrize("line", ["!ls", "r !date", "source x.vim", "python3 print(1)"])
def test_commands_that_leave_text_editing_are_refused_before_vim_runs(line):
    _, bad = manual.candidates(proposal(commands=["args inv.txt", line]), "s1")
    assert "leaves Vim" in bad[0][1]


def test_files_stay_inside_the_workspace():
    _, bad = manual.candidates(proposal(files={"../x": "a"}), "s1")
    assert "plain name" in bad[0][1]


def test_the_same_commands_are_admitted_once_across_generations():
    first, _ = admitted()
    known: set[str] = set()
    good, _ = manual.candidates(proposal(), "s1")
    manual.admit(good, known)
    again, refused = manual.admit(good, known)
    assert first and not again and "exists" in refused[0][1]


def test_trailing_writes_and_quits_are_the_runners_not_the_models():
    ok, _ = admitted(commands=["args inv.txt", "g/broken lamp/d", "%sort", "wqall", "qall!"])
    assert ok[0].candidate.commands[-1] == "%sort"


def test_tiers_rise_with_the_distinct_commands_a_reference_needs():
    assert [manual.tier(n) for n in (1, 2, 3, 6, 10, 15, 40)] == [1, 1, 2, 3, 4, 5, 6]


def test_writing_the_same_tasks_again_gives_the_same_bytes(tmp_path):
    """A task is written as a standalone Harbor task that depends on nothing of where it was written, so a rerun is byte-identical."""
    ok, _ = admitted()
    trees = []
    for place in ("one", "two"):
        harbor_task.write_tasks(ok, tmp_path / place, VIM_ENVIRONMENT)
        root = tmp_path / place / "train" / ok[0].name
        trees.append({p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()})
    assert trees[0] == trees[1]
    assert {"task.toml", "instruction.md", "solution/solve.sh", "tests/test.sh", "tests/expected/inv.txt", "tests/materials/verify.sh",
            "tests/materials/grade.py", "environment/Dockerfile", "environment/vim_mcp.py", "environment/sven.yaml",
            "environment/workspace/inv.txt"} <= set(trees[0])


def test_the_refusals_are_items_in_id_order_with_the_proposal_and_vims_reason(tmp_path):
    """A repair stage fans out over the refused proposals: each item holds the proposal and what Vim said, in id order."""
    import json

    from materials.operators.vim_manual import write_refusals

    _, refused = admitted(commands=["args inv.txt", "s/zzz/y/", "%sort"])
    _, again = admitted(title="tidy again", commands=["args inv.txt", "%s/nothing here/x/", "%sort"])
    assert write_refusals(tmp_path, refused + again) == 0
    index = json.loads((tmp_path / "items.json").read_text())
    ids = [item["id"] for item in index["items"]]
    assert ids == sorted(ids) and len(ids) == 2
    item = tmp_path / ids[0]
    assert json.loads((item / "proposal.json").read_text())["files"] == {"inv.txt": "pear\nbroken lamp\napple\n"}
    assert (item / "problem.txt").read_text().strip()


def test_a_task_is_kept_only_when_the_reviewer_found_its_result_to_match_the_request(tmp_path):
    """Vim shows a reference runs, not that it does what the request says: the reviewer's verdict decides."""
    import json

    from materials.operators.vim_manual import approvals, write_review

    ok, _ = admitted()
    assert write_review(tmp_path / "items", ok) == 0 if (tmp_path / "items").mkdir() is None else False
    item = json.loads((tmp_path / "items" / ok[0].name / "review.json").read_text())
    assert item == {"request": REQUEST, "before": {"inv.txt": "pear\nbroken lamp\napple\n"}, "after": {"inv.txt": "apple\npear\n"}}
    reviews = tmp_path / "reviews"
    for name, verdict in ((ok[0].name, "ok"), ("another", "wrong"), ("third", "ambiguous")):
        (reviews / name).mkdir(parents=True)
        (reviews / name / "output.json").write_text(json.dumps({"verdict": verdict, "why": "x"}))
    (reviews / "items.json").write_text(json.dumps({"schema": "splinter.items/1", "rejected": [],
                                                    "items": [{"id": n, "path": n} for n in sorted([ok[0].name, "another", "third"])]}))
    assert approvals(reviews) == {ok[0].name}


def test_the_rejected_tasks_go_back_with_the_reviewers_finding_and_the_files_the_reference_leaves(tmp_path):
    import json

    from materials.operators.vim_manual import write_fixes

    ok, _ = admitted()
    verdict = {ok[0].name: {"verdict": "wrong", "why": "the lamp line is still there"}}
    tmp_path.mkdir(exist_ok=True)
    assert write_fixes(tmp_path, ok, verdict) == 0
    item = tmp_path / ok[0].name
    assert json.loads((item / "proposal.json").read_text())["title"] == "tidy inventory"
    problem = (item / "problem.txt").read_text()
    assert "the lamp line is still there" in problem and "apple\npear" in problem
    assert write_fixes(tmp_path / "none", ok, {ok[0].name: {"verdict": "ok", "why": ""}}) != 0 if (tmp_path / "none").mkdir() is None else False


STEPS = {
    "title": "tidy inventory in steps",
    "context": "The shop's `inv.txt` needs a clean-up before the stocktake:",
    "files": {"inv.txt": "pear\nbroken lamp\napple\n"},
    "steps": [
        {"requirement": "The line for the broken lamp is removed.", "commands": ["args inv.txt", "g/broken lamp/d"]},
        {"requirement": "The remaining items are in alphabetical order.", "commands": ["%sort"]},
        {"requirement": "Each item ends with a semicolon.", "commands": ["%s/$/;/"]},
    ],
    "ideas": ["dd", ":sort"],
}


def admitted_steps(**over):
    task = {**STEPS, **over}
    good, bad = manual.candidates({"tasks": [task]}, "s1")
    assert not bad, bad
    return manual.admit(good)


def test_a_task_written_as_steps_has_the_files_after_each_step_and_a_request_that_lists_the_requirements():
    ok, refused = admitted_steps()
    assert not refused
    a = ok[0]
    assert [s for s in a.states] == [
        {"inv.txt": "pear\nbroken lamp\napple\n"}, {"inv.txt": "pear\napple\n"}, {"inv.txt": "apple\npear\n"}, {"inv.txt": "apple;\npear;\n"}]
    assert a.expected == {"inv.txt": "apple;\npear;\n"}
    assert a.candidate.instruction.startswith("The shop's `inv.txt` needs a clean-up before the stocktake:\n\n1. The line for the broken lamp")
    assert a.candidate.instruction.rstrip().endswith("3. Each item ends with a semicolon.")


def test_a_step_that_changes_nothing_or_fails_is_refused_naming_the_step():
    first = STEPS["steps"][0]
    idle = {"requirement": "Blank lines are removed; there are none to remove.", "commands": ["g/^$/d"]}
    _, refused = admitted_steps(steps=[first, idle])
    assert "step 2 changes nothing" in refused[0].reason
    failing = {"requirement": "Replace the word zzz with yyy in every line.", "commands": ["%s/zzz/yyy/"]}
    _, refused = admitted_steps(steps=[first, failing])
    assert "step 2" in refused[0].reason


def test_each_step_is_reviewed_alone_and_the_task_is_kept_only_when_every_step_is_found_consistent():
    ok, _ = admitted_steps()
    a = ok[0]
    items = manual.review_items(a)
    assert list(items) == [f"{a.name}.1", f"{a.name}.2", f"{a.name}.3"]
    assert items[f"{a.name}.2"] == {"request": "The remaining items are in alphabetical order.",
                                    "before": {"inv.txt": "pear\napple\n"}, "after": {"inv.txt": "apple\npear\n"}}
    every = set(items)
    assert manual.approved(a, every)
    assert not manual.approved(a, every - {f"{a.name}.3"})


def test_the_expected_files_keep_the_line_endings_vim_writes(tmp_path):
    """A file Vim reads as DOS it writes back as DOS: a substitute for the carriage returns finds none, so the expected
    file keeps them, and the written task holds the very bytes Vim wrote (the verifier compares bytes)."""
    ok, refused = admitted(files={"app.conf": "host=a\r\ndebug=false\r\n"},
                           commands=["args app.conf", r"%s/\r$//e", "%s/debug=false/debug=true/"])
    assert not refused
    assert ok[0].expected == {"app.conf": "host=a\r\ndebug=true\r\n"}
    (name,) = harbor_task.write_tasks(ok, tmp_path, VIM_ENVIRONMENT)
    task = tmp_path / "train" / name
    assert (task / "tests" / "expected" / "app.conf").read_bytes() == b"host=a\r\ndebug=true\r\n"
    assert (task / "environment" / "workspace" / "app.conf").read_bytes() == b"host=a\r\ndebug=false\r\n"


def test_a_reference_is_run_in_the_locale_of_the_task_image():
    """The task image sets no locale, so its Vim's encoding is latin1 and a character typed as \\u20ac is written as one
    byte that is not UTF-8: such a reference does not give the result its request asks for, and is refused."""
    _, refused = admitted(files={"invoice.csv": "item,amount\ntotal,3.00\n"},
                          commands=["args invoice.csv", r'execute "normal! /total\rA\u20ac"'])
    assert refused and "not text" in refused[0].reason
