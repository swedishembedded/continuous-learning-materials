# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 Martin Schröder <info@swedishembedded.com>
"""Outcome-first vim tasks: a proposed result becomes a reproduce task, a passed attempt becomes the reference, and the
request a model writes last becomes the final task only when Vim replaying that reference reproduces the result."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from environments.vim import backward_tasks as backward  # noqa: E402
from environments.vim import manifests  # noqa: E402


FIXTURE = Path(__file__).parent / "fixtures" / "backward-trajectory.json"
START = {"stock.csv": "name,qty\npear,3\nbroken lamp,1\napple,7\n", "notes.txt": "check stock\n"}
TARGET = {"stock.csv": "name,qty\napple,7\npear,3\n", "notes.txt": "check stock\nlamp removed\n"}
EDITS = (("args stock.csv", "g/broken/d", "2,$sort", "write"), ("edit notes.txt", "normal! Golamp removed", "write"))
REQUEST = ("The shop's stock list `stock.csv` still lists the broken lamp. Remove its row, keep the header first and put "
           "the remaining rows in alphabetical order by name. Then add a line `lamp removed` at the end of `notes.txt`.")


def proposal(**over) -> dict:
    task = {"title": "Retire the broken lamp", "goal": "The shop retires a broken lamp and keeps its stock list in order.",
            "files": dict(START), "target": dict(TARGET),
            "changes": ["remove the lamp row", "sort the rows by name", "note the removal"], "ideas": [":global", ":sort"]}
    task.update(over)
    return {"tasks": [task]}


def reproduce(**over):
    good, bad = backward.outcomes(proposal(**over), "section-1")
    assert not bad, bad
    return backward.reproduce(good)


def files(root: Path) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): p.read_text() for p in sorted(root.rglob("*")) if p.is_file()}


def written(out: Path, name: str) -> dict:
    """The manifest of the task ``name`` written under ``out``."""
    return json.loads((out / "train" / f"{name}.yaml").read_text(encoding="utf-8"))


def solve(task: dict, tmp_path: Path) -> dict[str, str]:
    """The files the task's reference solution leaves in a copy of its start files, run as the oracle runs it."""
    work = tmp_path / "solve"
    for name, text in task["initial"]["files"].items():
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_text(text)
    script = tmp_path / "solve.sh"
    script.write_text(task["solution"]["script"])
    subprocess.run(["bash", str(script)], env={"PATH": "/usr/bin:/bin", "MATERIALS_WORKSPACE": str(work),
                                               "HOME": str(tmp_path), "TMPDIR": str(tmp_path)},
                   check=True, capture_output=True)
    return files(work)


def test_a_proposal_becomes_a_reproduce_task_that_shows_the_target_and_whose_reference_vim_verified(tmp_path):
    ok, refused = reproduce()
    assert not refused and len(ok) == 1
    a = ok[0]
    assert a.name.startswith("reproduce-") and a.expected == TARGET and a.candidate.files == START
    (name,) = manifests.write_tasks(ok, tmp_path / "tasks")
    task = written(tmp_path / "tasks", name)
    instruction = task["instruction"]
    assert "exactly" in instruction and "check stock\nlamp removed" in instruction and "apple,7\npear,3" in instruction
    assert task["initial"]["files"] == START and task["expected"]["files"] == TARGET
    assert task["metadata"]["category"] == "manual-reproduce"
    assert solve(task, tmp_path) == TARGET, "the reference of a reproduce task must give the target"


@pytest.mark.parametrize(("over", "reason"), [
    ({"target": dict(START)}, "changes nothing"),
    ({"files": {"../x": "a\n"}}, "plain name"),
    ({"target": {"stock.csv": TARGET["stock.csv"]}}, "removes"),
    ({"files": {**START, "big.txt": "x" * 5000}}, "bytes"),
    ({"changes": ["one"]}, "changes"),
    ({"goal": ""}, "goal"),
])
def test_a_malformed_oversized_or_idle_proposal_is_refused(over, reason):
    good, bad = backward.outcomes(proposal(**over), "section-1")
    refusals = bad + backward.reproduce(good)[1]
    assert len(refusals) == 1 and reason in refusals[0].reason, refusals


def test_the_same_outcome_is_made_once():
    good, _ = backward.outcomes(proposal(), "section-1")
    again, _ = backward.outcomes(proposal(title="the same again"), "section-2")
    ok, refused = backward.reproduce(good + again)
    assert len(ok) == 1 and "exists" in refused[0].reason


def test_the_vim_calls_an_attempt_made_are_read_from_its_trajectory_in_order():
    calls = backward.tool_calls(json.loads(FIXTURE.read_text()))
    assert calls == [("args stock.csv", "%print"), *EDITS], "invalid, refused and other tools' calls are not the tool's"
    assert backward.tool_calls(json.loads(FIXTURE.read_text()), changed_only=True) == list(EDITS), "the reply says it changed nothing"


def test_a_replayed_solution_keeps_the_calls_that_change_files_and_must_reproduce_the_target():
    calls = backward.tool_calls(json.loads(FIXTURE.read_text()))
    assert backward.solution(START, TARGET, calls) == EDITS
    with pytest.raises(backward.Rejected, match="does not reproduce"):
        backward.solution(START, TARGET, calls[:2])


def test_a_solution_that_types_the_file_again_is_not_a_path():
    start = {"app.conf": "".join(f"setting_number_{i} = value_{i}\n" for i in range(6))}
    target = {"app.conf": start["app.conf"].replace("value_3", "changed")}
    retype = ("edit app.conf", "%delete", *(f"call append(line('$') - 1, '{line}')" for line in target["app.conf"].splitlines()),
              "$delete", "write")
    assert backward.replay(start, [retype])[0] == target
    with pytest.raises(backward.Rejected, match="types"):
        backward.solution(start, target, [retype])


def attempts_product(root: Path, name: str, trials: list[tuple[bool, list[tuple[str, ...]]]]) -> Path:
    """An attempt stage's product as the learning factory writes it: trials.jsonl and each trial's trajectory."""
    rows = []
    for number, (passed, calls) in enumerate(trials):
        path = f"batches/0/harbor/job/{name}__{number}/agent/trajectory.json"
        steps = [{"step_id": i, "source": "agent", "message": "",
                  "tool_calls": [{"tool_call_id": f"c{i}", "function_name": "vim-vim", "arguments": {"commands": list(c), "intent": ""}}],
                  "observation": {"results": [{"source_call_id": f"c{i}", "content": "exit status: 0"}]}} for i, c in enumerate(calls)]
        (root / path).parent.mkdir(parents=True)
        (root / path).write_text(json.dumps({"steps": steps}))
        rows.append({"task": f"train/{name}", "grade": {"passed": passed}, "trace": {"path": path}})
    rows.append({"task": "train/reproduce-unsolved", "grade": {"passed": False}, "trace": None})
    (root / "trials.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return root


def agent_product(root: Path, answers: dict[str, dict]) -> Path:
    for item, answer in answers.items():
        (root / item).mkdir(parents=True)
        (root / item / "output.json").write_text(json.dumps(answer))
    (root / "items.json").write_text(json.dumps({"schema": "splinter.items/1", "rejected": [],
                                                 "items": [{"id": i, "path": i} for i in sorted(answers)]}))
    return root


def trials_of(product: Path) -> list[tuple[Path, dict]]:
    """The trials of an attempt product with the directory their trace paths are under, as the operator reads them."""
    return [(product, json.loads(line)) for line in (product / "trials.jsonl").read_text().splitlines()]


def describe_items(tmp_path: Path) -> tuple[Path, str]:
    """The describe fan-out of the reproduce task, written as the operator writes it (``items.json``, ``describe.json``)."""
    ok, _ = reproduce()
    name = ok[0].name
    longer = (("args stock.csv", "g/broken/d", "write"), ("args stock.csv", "2,$sort", "write"), EDITS[1])
    product = attempts_product(tmp_path / "attempts", name, [(False, [EDITS[0]]), (True, list(longer)), (True, list(EDITS))])
    made, rejected = backward.describe_items(ok, trials_of(product))
    items = tmp_path / "items"
    for item, files in made:
        (items / item).mkdir(parents=True)
        (items / item / backward.ITEM).write_text(json.dumps(files[backward.ITEM]))
    (items / "items.json").write_text(json.dumps({"schema": "splinter.items/1", "items": [{"id": i, "path": i} for i, _ in made],
                                                  "rejected": [{"id": i, "reason": r} for i, r in rejected]}))
    return items, name


def final_tasks(items: Path, answers: Path):
    """The final tasks of a describe fan-out and an agent product of requests, as the operator reads them."""
    described = [(e["id"], json.loads((items / e["path"] / backward.ITEM).read_text()))
                 for e in json.loads((items / "items.json").read_text())["items"]]
    written = {e["id"]: json.loads((answers / e["path"] / "output.json").read_text())
               for e in json.loads((answers / "items.json").read_text())["items"]}
    return backward.final_tasks(described, written)


def test_a_solved_reproduce_task_is_described_with_its_shortest_passing_solution(tmp_path):
    items, name = describe_items(tmp_path)
    index = json.loads((items / "items.json").read_text())
    assert index["items"] == [{"id": name, "path": name}], "an unsolved task is not described"
    item = json.loads((items / name / "describe.json").read_text())
    assert item["before"] == START and item["after"] == TARGET
    assert item["solution"] == [list(c) for c in EDITS] and item["changes"][0] == "remove the lamp row"


def test_the_final_task_is_the_request_the_start_files_the_target_and_the_replayed_solution(tmp_path):
    items, name = describe_items(tmp_path)
    answers = agent_product(tmp_path / "answers", {name: {"title": "Retire the broken lamp", "instruction": REQUEST}})
    ok, refused = final_tasks(items, answers)
    assert not refused and len(ok) == 1
    (task_name,) = manifests.write_tasks(ok, tmp_path / "tasks")
    task = written(tmp_path / "tasks", task_name)
    assert task_name.startswith("backward-")
    assert task["instruction"].startswith(REQUEST + "\n\n## Starting point")
    assert task["initial"]["files"] == START and task["expected"]["files"] == TARGET
    assert task["metadata"]["category"] == "manual-backward" and task["metadata"]["source"].startswith("section-1")
    assert solve(task, tmp_path) == TARGET, "the reference is the passing attempt's calls, replayed in order"


@pytest.mark.parametrize(("instruction", "reason"), [
    (REQUEST + " Use 2,$sort for the order.", "command"),
    ("Make `stock.csv` read exactly:\nname,qty\napple,7\npear,3\nand `notes.txt` read:\ncheck stock\nlamp removed\n", "quotes"),
    ("Tidy it.", "length"),
])
def test_a_request_that_gives_away_the_answer_or_says_too_little_is_refused(tmp_path, instruction, reason):
    items, name = describe_items(tmp_path)
    answers = agent_product(tmp_path / "answers", {name: {"title": "x", "instruction": instruction}})
    ok, refused = final_tasks(items, answers)
    assert not ok and reason in refused[0].reason, refused


def test_a_described_solution_vim_no_longer_reproduces_is_dropped(tmp_path):
    items, name = describe_items(tmp_path)
    item = json.loads((items / name / "describe.json").read_text())
    item["solution"] = [list(EDITS[0])]
    (items / name / "describe.json").write_text(json.dumps(item))
    answers = agent_product(tmp_path / "answers", {name: {"title": "x", "instruction": REQUEST}})
    ok, refused = final_tasks(items, answers)
    assert not ok and "does not reproduce" in refused[0].reason


def test_a_replay_keeps_the_bytes_vim_writes():
    """Carriage returns Vim keeps are part of the result: a replay that leaves them does not reproduce a target without them."""
    start = {"app.conf": "host=a\r\nport=1\r\n"}
    assert backward.replay(start, [("args app.conf", "%s/port=1/port=2/", "write")])[0] == {"app.conf": "host=a\r\nport=2\r\n"}


def test_a_replay_runs_vim_in_the_locale_of_the_task_image(monkeypatch):
    """Whatever locale the operator runs in, Vim replays as in the task image (no locale: latin1), where \\u20ac is not UTF-8."""
    monkeypatch.setenv("LC_ALL", "C.UTF-8")
    with pytest.raises(backward.Rejected, match="not text"):
        backward.replay({"a.txt": "total\n"}, [("args a.txt", r'execute "normal! A\u20ac"', "write")])


def trajectory(*calls: tuple[str, dict, str]) -> dict:
    """A trajectory of tool calls by (tool name, arguments, reply)."""
    return {"steps": [{"step_id": i, "source": "agent", "tool_calls": [{"tool_call_id": f"c{i}", "function_name": name, "arguments": args}],
                       "observation": {"results": [{"source_call_id": f"c{i}", "content": reply}]}}
                      for i, (name, args, reply) in enumerate(calls)]}


def test_diff_is_read_only_and_reset_is_read_as_a_reset():
    read = trajectory(("vim-vim", {"commands": list(EDITS[0])}, "exit status: 0\nchanges:\n--- a/stock.csv"),
                      ("vim-diff", {}, "changes from the original:\n--- a/stock.csv"),
                      ("vim-reset", {"files": ["stock.csv"]}, "changes:\n--- a/stock.csv"),
                      ("vim-reset", {}, "changes: no file changed"),
                      ("vim-reset", {"files": ["../x"]}, "'../x' is outside the working directory"))
    assert backward.tool_calls(read) == [EDITS[0], backward.Reset(("stock.csv",)), backward.Reset(())]
    assert backward.tool_calls(read, changed_only=True) == [EDITS[0], backward.Reset(("stock.csv",))]


def test_a_full_reset_returns_the_replay_to_the_start_and_drops_the_calls_before_it():
    slip = ("args stock.csv", "call setline(1, 'oops')", "write")
    made = ("edit extra.txt", "normal! ix", "write")
    calls = [slip, made, backward.Reset(()), *EDITS]
    assert backward.replay(START, [slip, made, backward.Reset(())])[0] == START, "a created file is removed too"
    assert backward.solution(START, TARGET, calls) == EDITS


def test_a_partial_reset_restores_its_files_and_a_solution_that_needs_one_is_rejected():
    slip = ("args notes.txt", "call setline(1, 'oops')", "write")
    state, _ = backward.replay(START, [EDITS[0], slip, backward.Reset(("notes.txt",))])
    assert state == {**START, "stock.csv": TARGET["stock.csv"]}
    with pytest.raises(backward.Rejected, match="partial reset"):
        backward.solution(START, TARGET, [EDITS[0], slip, backward.Reset(("notes.txt",)), EDITS[1]])
    unneeded = backward.solution(START, TARGET, [EDITS[0], backward.Reset(("notes.txt",)), EDITS[1]])
    assert unneeded == EDITS, "a partial reset that changes nothing is not part of the solution"
